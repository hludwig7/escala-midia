"""
Operações do hub, independentes da camada web.

Recebem e devolvem objetos do domínio; hub.py só converte para JSON.
Escalas salvas identificam pessoas por id; o escalador trabalha com
nomes. As conversões entre os dois acontecem aqui.
"""

from datetime import date
from random import Random
from typing import Any, Sequence

from escala_midia.persistencia.armazenamento import (
    Armazenamento,
    EscalaSalva,
    interpretar_data,
    traduzir_escala,
)
from escala_midia.dominio.calendario import Mes
from escala_midia.config import HISTORICO_MESES
from escala_midia.dominio.escalador import (
    EscalaImpossivelError,
    candidatos_para,
    formatar_data,
    montar_escala,
    permutas_para,
    problemas_do_dia,
)
from escala_midia.dominio.modelos import (
    FUNCOES_VALIDAS,
    MANHA,
    NOMES_POSICOES,
    POSICOES,
    EscalaDia,
    Pessoa,
)


# Com até esta quantidade de pessoas habilitadas, uma posição tende a
# repetir as mesmas pessoas em domingos seguidos.
LIMITE_POUCAS_PESSOAS = 3


class NaoEncontradoError(LookupError):
    """Pessoa, mês ou domingo inexistente."""


# ---------------------------------------------------------------------------
# Pessoas
# ---------------------------------------------------------------------------

def ler_dados_pessoa(dados: Any) -> dict[str, Any]:
    """Valida os campos editáveis de uma pessoa vindos da interface."""

    if not isinstance(dados, dict):
        raise ValueError("Envie os dados da pessoa em JSON.")

    nome = dados.get("nome")
    funcoes = dados.get("funcoes")
    disponivel_manha = dados.get("disponivel_manha")
    ativo = dados.get("ativo", True)

    if not isinstance(nome, str) or not nome.strip():
        raise ValueError("Informe o nome da pessoa.")

    if len(nome.strip()) > 60:
        raise ValueError("O nome pode ter no máximo 60 caracteres.")

    if not isinstance(funcoes, list) or not all(
        isinstance(funcao, str) for funcao in funcoes
    ):
        raise ValueError("As funções devem ser uma lista.")

    invalidas = set(funcoes) - FUNCOES_VALIDAS

    if invalidas:
        raise ValueError(f"Funções inválidas: {', '.join(sorted(invalidas))}.")

    if not isinstance(disponivel_manha, bool):
        raise ValueError("Informe se a pessoa pode servir de manhã.")

    if not isinstance(ativo, bool):
        raise ValueError("O campo 'ativo' deve ser verdadeiro ou falso.")

    if not funcoes and not disponivel_manha:
        raise ValueError("Marque ao menos uma função ou a manhã.")

    return {
        "nome": nome.strip(),
        "funcoes": set(funcoes),
        "disponivel_manha": disponivel_manha,
        "ativo": ativo,
    }


def listar_pessoas(arm: Armazenamento) -> list[Pessoa]:
    return sorted(arm.carregar_pessoas(), key=lambda p: p.nome.casefold())


def _buscar_pessoa(pessoas: Sequence[Pessoa], pessoa_id: str) -> Pessoa:
    for pessoa in pessoas:
        if pessoa.id == pessoa_id:
            return pessoa

    raise NaoEncontradoError("Pessoa não encontrada.")


def criar_pessoa(arm: Armazenamento, dados: Any) -> Pessoa:
    campos = ler_dados_pessoa(dados)
    pessoas = arm.carregar_pessoas()

    nova = Pessoa(id=arm.novo_id(pessoas), **campos)
    arm.salvar_pessoas([*pessoas, nova])

    return nova


def atualizar_pessoa(arm: Armazenamento, pessoa_id: str, dados: Any) -> Pessoa:
    """Altera nome, funções, manhã e ativo; as ausências são mantidas."""

    campos = ler_dados_pessoa(dados)
    pessoas = arm.carregar_pessoas()
    atual = _buscar_pessoa(pessoas, pessoa_id)

    atualizada = Pessoa(
        id=atual.id,
        indisponibilidade=atual.indisponibilidade,
        **campos,
    )

    arm.salvar_pessoas([
        atualizada if pessoa.id == pessoa_id else pessoa
        for pessoa in pessoas
    ])

    return atualizada


def remover_pessoa(arm: Armazenamento, pessoa_id: str) -> str:
    """
    Apaga a pessoa, ou só a desativa se ela aparece em alguma escala
    (para não perder o histórico). Retorna 'removida' ou 'desativada'.
    """

    pessoas = arm.carregar_pessoas()
    pessoa = _buscar_pessoa(pessoas, pessoa_id)

    if pessoa_id in arm.ids_em_uso():
        pessoa.ativo = False
        arm.salvar_pessoas(pessoas)
        return "desativada"

    arm.salvar_pessoas([p for p in pessoas if p.id != pessoa_id])
    return "removida"


def definir_ausencia(
    arm: Armazenamento,
    pessoa_id: str,
    texto_data: str,
    ausente: Any,
) -> Pessoa:

    if not isinstance(ausente, bool):
        raise ValueError("Informe 'ausente' como verdadeiro ou falso.")

    data = interpretar_data(texto_data)

    if data.weekday() != 6:
        raise ValueError(f"{formatar_data(data)} não é um domingo.")

    pessoas = arm.carregar_pessoas()
    pessoa = _buscar_pessoa(pessoas, pessoa_id)

    if ausente:
        pessoa.indisponibilidade.add(data)
    else:
        pessoa.indisponibilidade.discard(data)

    arm.salvar_pessoas(pessoas)
    return pessoa


# ---------------------------------------------------------------------------
# Escalas
# ---------------------------------------------------------------------------

def gerar_mes(
    arm: Armazenamento,
    mes: Mes,
    *,
    rng: Random | None = None,
    historico_meses: int = HISTORICO_MESES,
) -> EscalaSalva:
    """
    Gera a escala dos domingos do mês e a salva (substituindo).

    Posições travadas na escala atual do mês são mantidas.
    """

    pessoas = arm.carregar_pessoas()

    if not pessoas:
        raise ValueError("Cadastre a equipe antes de gerar a escala.")

    nome_por_id = {pessoa.id: pessoa.nome for pessoa in pessoas}

    historico = {
        nome_por_id[pessoa_id]: quantidade
        for pessoa_id, quantidade in arm.participacoes(
            mes.anteriores(historico_meses)
        ).items()
        if pessoa_id in nome_por_id
    }

    # Quem serviu no último domingo do mês anterior recebe peso menor
    # no primeiro domingo deste mês.
    trabalharam_antes: set[str] = set()

    for anterior in mes.anteriores(1):
        salva_anterior = arm.carregar_escala(anterior)

        if salva_anterior is not None:
            trabalharam_antes = {
                nome_por_id[pessoa_id]
                for pessoa_id in salva_anterior.dias[-1].pessoas()
                if pessoa_id in nome_por_id
            }

    escala = montar_escala(
        pessoas,
        mes.domingos(),
        historico,
        trabalharam_antes=trabalharam_antes,
        fixas=_posicoes_travadas(arm.carregar_escala(mes), nome_por_id),
        rng=rng,
    )

    id_por_nome = {pessoa.nome: pessoa.id for pessoa in pessoas}

    return arm.salvar_escala(mes, traduzir_escala(escala, id_por_nome))


def _posicoes_travadas(
    salva: EscalaSalva | None,
    nome_por_id: dict[str, str],
) -> dict[date, dict[str, str]]:
    """{data: {posicao: nome}} das posições travadas na escala salva."""

    if salva is None:
        return {}

    fixas: dict[date, dict[str, str]] = {}

    for dia in salva.dias:
        for posicao in dia.travadas:
            pessoa_id = dia.ocupante(posicao)

            if pessoa_id not in nome_por_id:
                raise EscalaImpossivelError(
                    f"{formatar_data(dia.data)}: {NOMES_POSICOES[posicao]} "
                    "está travada com uma pessoa que não está mais "
                    "cadastrada. Destrave ou troque antes de gerar."
                )

            fixas.setdefault(dia.data, {})[posicao] = nome_por_id[pessoa_id]

    return fixas


def _carregar_dia(
    arm: Armazenamento,
    mes: Mes,
    texto_data: str,
) -> tuple[EscalaSalva, int]:

    salva = arm.carregar_escala(mes)

    if salva is None:
        raise NaoEncontradoError(f"Ainda não há escala para {mes.titulo}.")

    data = interpretar_data(texto_data)

    for indice, dia in enumerate(salva.dias):
        if dia.data == data:
            return salva, indice

    raise NaoEncontradoError(
        f"{formatar_data(data)} não faz parte da escala de {mes.titulo}."
    )


def _validar_posicao(posicao: str) -> None:
    if posicao not in POSICOES:
        raise ValueError(f"Posição inválida: {posicao!r}.")


def motivo_impedimento(
    pessoa: Pessoa,
    posicao: str,
    data: date,
) -> str | None:
    """Por que a pessoa não pode ocupar a posição na data (ou None)."""

    if not pessoa.ativo:
        return f"{pessoa.nome} está inativo(a)."

    if data in pessoa.indisponibilidade:
        return f"{pessoa.nome} marcou ausência em {formatar_data(data)}."

    if not pessoa.pode_ocupar(posicao, data):
        return (
            f"{pessoa.nome} não está habilitado(a) para "
            f"{NOMES_POSICOES[posicao]}."
        )

    return None


def candidatos(
    arm: Armazenamento,
    mes: Mes,
    texto_data: str,
    posicao: str,
) -> tuple[list[Pessoa], list[tuple[Pessoa, str]]]:
    """
    Opções para a posição num domingo: (livres, permutas).

    livres: pessoas fora da escala deste domingo que podem ocupá-la
    (inclui o ocupante atual). permutas: pessoas já escaladas em outra
    posição que podem trocar de lugar com o ocupante atual.
    """

    _validar_posicao(posicao)
    salva, indice = _carregar_dia(arm, mes, texto_data)
    dia = salva.dias[indice]
    pessoas = arm.carregar_pessoas()

    livres = sorted(
        candidatos_para(posicao, dia, pessoas),
        key=lambda p: p.nome.casefold(),
    )
    permutas = sorted(
        permutas_para(posicao, dia, pessoas),
        key=lambda item: item[0].nome.casefold(),
    )

    return livres, permutas


def trocar(
    arm: Armazenamento,
    mes: Mes,
    texto_data: str,
    posicao: str,
    pessoa_id: Any,
) -> EscalaSalva:
    """
    Coloca outra pessoa numa posição de um domingo já gerado.

    Se a pessoa já estiver em outra posição no mesmo domingo, as duas
    trocam de lugar (desde que cada uma possa ocupar a nova posição).
    As travas continuam presas às posições.
    """

    _validar_posicao(posicao)

    if not isinstance(pessoa_id, str):
        raise ValueError("Informe a pessoa.")

    salva, indice = _carregar_dia(arm, mes, texto_data)
    dia = salva.dias[indice]
    pessoas = arm.carregar_pessoas()
    pessoa = _buscar_pessoa(pessoas, pessoa_id)
    atual_id = dia.ocupante(posicao)

    if pessoa_id == atual_id:
        return salva

    motivo = motivo_impedimento(pessoa, posicao, dia.data)

    if motivo is not None:
        raise ValueError(motivo)

    posicao_anterior = dia.posicao_de(pessoa_id)
    novo_dia = dia.com_ocupante(posicao, pessoa_id)

    if posicao_anterior is not None:
        ocupante = next((p for p in pessoas if p.id == atual_id), None)

        if ocupante is None:
            raise ValueError(
                "Não dá para trocar de lugar: a pessoa atual não está "
                "mais cadastrada."
            )

        motivo = motivo_impedimento(ocupante, posicao_anterior, dia.data)

        if motivo is not None:
            raise ValueError(f"Não dá para trocar de lugar: {motivo}")

        novo_dia = novo_dia.com_ocupante(posicao_anterior, atual_id)

    dias = list(salva.dias)
    dias[indice] = novo_dia

    return arm.salvar_escala(mes, dias, gerada_em=salva.gerada_em)


def travar(
    arm: Armazenamento,
    mes: Mes,
    texto_data: str,
    posicao: str,
    travada: Any,
) -> EscalaSalva:
    """Trava ou destrava uma posição (mantida ao gerar novamente)."""

    _validar_posicao(posicao)

    if not isinstance(travada, bool):
        raise ValueError("Informe 'travada' como verdadeiro ou falso.")

    salva, indice = _carregar_dia(arm, mes, texto_data)
    dia = salva.dias[indice]

    travadas = dia.travadas | {posicao} if travada else dia.travadas - {posicao}

    dias = list(salva.dias)
    dias[indice] = EscalaDia(dia.data, dia.manha, dict(dia.noite), travadas)

    return arm.salvar_escala(mes, dias, gerada_em=salva.gerada_em)


def escala_em_nomes(arm: Armazenamento, mes: Mes) -> list[EscalaDia]:
    salva = arm.carregar_escala(mes)

    if salva is None:
        raise NaoEncontradoError(f"Ainda não há escala para {mes.titulo}.")

    nome_por_id = {pessoa.id: pessoa.nome for pessoa in arm.carregar_pessoas()}

    return traduzir_escala(salva.dias, nome_por_id)


# ---------------------------------------------------------------------------
# Alertas e equilíbrio
# ---------------------------------------------------------------------------

def _habilitada(pessoa: Pessoa, posicao: str) -> bool:
    if posicao == MANHA:
        return pessoa.disponivel_manha
    return posicao in pessoa.funcoes


def alertas(
    mes: Mes,
    pessoas: Sequence[Pessoa],
    salva: EscalaSalva | None,
) -> list[str]:
    """Avisos sobre a equipe, os domingos do mês e a escala salva."""

    avisos = []
    ativas = [pessoa for pessoa in pessoas if pessoa.ativo]

    for posicao in POSICOES:
        quantidade = sum(_habilitada(p, posicao) for p in ativas)
        nome_posicao = NOMES_POSICOES[posicao]

        if quantidade == 0:
            avisos.append(f"Ninguém ativo está habilitado para {nome_posicao}.")
        elif quantidade <= LIMITE_POUCAS_PESSOAS:
            avisos.append(
                f"{nome_posicao}: só {quantidade} pessoa(s) habilitada(s); "
                "elas devem repetir em domingos seguidos."
            )

    for domingo in mes.domingos():
        quando = formatar_data(domingo)
        disponiveis = [
            p for p in ativas if domingo not in p.indisponibilidade
        ]

        if len(disponiveis) < len(POSICOES):
            avisos.append(
                f"{quando}: só {len(disponiveis)} pessoa(s) disponível(is); "
                f"são necessárias {len(POSICOES)}."
            )

        for posicao in POSICOES:
            if not any(p.pode_ocupar(posicao, domingo) for p in disponiveis):
                avisos.append(
                    f"{quando}: ninguém disponível para "
                    f"{NOMES_POSICOES[posicao]}."
                )

    if salva is not None:
        pessoas_por_id = {pessoa.id: pessoa for pessoa in pessoas}

        for dia in salva.dias:
            avisos.extend(problemas_do_dia(dia, pessoas_por_id))

        domingos_salvos = [dia.data for dia in salva.dias]

        if domingos_salvos != mes.domingos():
            avisos.append(
                "A escala salva não cobre exatamente os domingos do mês; "
                "gere novamente."
            )

    return avisos


def equilibrio(
    arm: Armazenamento,
    mes: Mes,
    *,
    historico_meses: int = HISTORICO_MESES,
) -> dict[str, Any]:
    """Participações por pessoa: meses anteriores (pesos) e o mês atual."""

    meses_historico = mes.anteriores(historico_meses)
    anteriores = arm.participacoes(meses_historico)
    atual = arm.participacoes([mes])
    salvos = set(arm.meses_salvos())

    linhas = []

    for pessoa in arm.carregar_pessoas():
        historico = anteriores[pessoa.id]
        no_mes = atual[pessoa.id]

        if not pessoa.ativo and not historico and not no_mes:
            continue

        linhas.append({
            "id": pessoa.id,
            "nome": pessoa.nome,
            "ativo": pessoa.ativo,
            "historico": historico,
            "mes": no_mes,
            "total": historico + no_mes,
        })

    linhas.sort(key=lambda linha: (-linha["total"], linha["nome"].casefold()))

    return {
        "meses_historico": [
            str(m) for m in sorted(meses_historico) if m in salvos
        ],
        "pessoas": linhas,
    }
