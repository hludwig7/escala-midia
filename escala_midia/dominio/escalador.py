from collections import Counter
from datetime import date
from random import Random
from typing import Collection, Mapping, Sequence

from escala_midia.dominio.modelos import FUNCOES, MANHA, NOMES_POSICOES, POSICOES, EscalaDia, Pessoa


FATOR_PESO_DIA_SEGUINTE = 0.5


class EscalaImpossivelError(Exception):
    """Indica que não foi possível preencher um domingo da escala."""


def formatar_data(data: date) -> str:
    return data.strftime("%d/%m/%Y")


def _ordem_ponderada(
    candidatos: list[Pessoa],
    historico: Mapping[str, int],
    usos_atuais: Counter[str],
    trabalharam_dia_anterior: Collection[str],
    rng: Random,
) -> list[Pessoa]:
    """
    Sorteia uma ordem completa dos candidatos, sem reposição.

    Quem tem menos participações tem mais chance de vir antes; essa
    ordem é a sequência de tentativas do backtracking.
    """

    restantes = list(candidatos)
    ordem = []

    while restantes:

        pesos = []

        for pessoa in restantes:

            # Peso baseado no histórico e na escala atual.
            peso = 1 / (
                1
                + historico.get(pessoa.nome, 0)
                + usos_atuais.get(pessoa.nome, 0)
            )

            # Penaliza quem trabalhou no domingo anterior.
            if pessoa.nome in trabalharam_dia_anterior:
                peso *= FATOR_PESO_DIA_SEGUINTE

            pesos.append(peso)

        escolhida = rng.choices(
            restantes,
            weights=pesos,
            k=1
        )[0]

        ordem.append(escolhida)
        restantes.remove(escolhida)

    return ordem


def _buscar_atribuicoes_noturnas(
    pessoas: Sequence[Pessoa],
    data: date,
    funcoes_restantes: tuple[str, ...],
    nomes_usados: set[str],
    historico: Mapping[str, int],
    usos_atuais: Counter[str],
    trabalharam_dia_anterior: Collection[str],
    rng: Random,
) -> dict[str, str] | None:
    """
    Encontra uma combinação válida para as funções da noite.

    Utiliza backtracking para tentar outras combinações
    quando uma escolha impossibilita completar a escala.
    """

    if not funcoes_restantes:
        return {}

    # Primeiro, verifica quantos candidatos existem para cada função.
    candidatos_por_funcao = {
        funcao: [
            pessoa
            for pessoa in pessoas
            if (
                pessoa.nome not in nomes_usados
                and pessoa.pode_ocupar(funcao, data)
            )
        ]
        for funcao in funcoes_restantes
    }

    # Escolhe primeiro a função com menos candidatos.
    menor_quantidade = min(
        len(candidatos)
        for candidatos in candidatos_por_funcao.values()
    )

    funcoes_mais_restritas = [
        funcao
        for funcao, candidatos in candidatos_por_funcao.items()
        if len(candidatos) == menor_quantidade
    ]

    funcao_escolhida = rng.choice(funcoes_mais_restritas)

    candidatos = candidatos_por_funcao[funcao_escolhida]

    if not candidatos:
        return None

    # Tenta os candidatos em ordem aleatória ponderada.
    ordem = _ordem_ponderada(
        candidatos=candidatos,
        historico=historico,
        usos_atuais=usos_atuais,
        trabalharam_dia_anterior=trabalharam_dia_anterior,
        rng=rng,
    )

    for pessoa in ordem:
        novos_usos = usos_atuais.copy()
        novos_usos[pessoa.nome] += 1

        novas_funcoes = tuple(
            funcao
            for funcao in funcoes_restantes
            if funcao != funcao_escolhida
        )

        resultado = _buscar_atribuicoes_noturnas(
            pessoas=pessoas,
            data=data,
            funcoes_restantes=novas_funcoes,
            nomes_usados=nomes_usados | {pessoa.nome},
            historico=historico,
            usos_atuais=novos_usos,
            trabalharam_dia_anterior=trabalharam_dia_anterior,
            rng=rng,
        )

        if resultado is not None:
            resultado[funcao_escolhida] = pessoa.nome
            return resultado

    return None


def _validar_entrada(
    pessoas: Sequence[Pessoa],
    datas: Sequence[date],
    historico: Mapping[str, int],
    trabalharam_antes: Collection[str],
) -> None:

    if isinstance(datas, (str, bytes)) or not datas:
        raise ValueError("Informe ao menos uma data para a escala.")

    if any(type(data) is not date for data in datas):
        raise ValueError("As datas da escala devem ser datas (sem horário).")

    if any(anterior >= atual for anterior, atual in zip(datas, datas[1:])):
        raise ValueError(
            "As datas da escala devem estar em ordem e sem repetição."
        )

    if not pessoas:
        raise ValueError("A lista de pessoas não pode estar vazia.")

    if not all(isinstance(pessoa, Pessoa) for pessoa in pessoas):
        raise TypeError("Todos os elementos devem ser objetos Pessoa.")

    nomes_normalizados = [pessoa.nome.casefold() for pessoa in pessoas]

    if len(nomes_normalizados) != len(set(nomes_normalizados)):
        raise ValueError("Não pode haver pessoas com nomes duplicados.")

    if not any(pessoa.ativo for pessoa in pessoas):
        raise ValueError("Não há pessoas ativas para montar a escala.")

    if any(
        not isinstance(nome, str)
        or not isinstance(quantidade, int)
        or isinstance(quantidade, bool)
        or quantidade < 0
        for nome, quantidade in historico.items()
    ):
        raise ValueError("O histórico deve conter nomes e contagens válidas.")

    if isinstance(trabalharam_antes, str) or any(
        not isinstance(nome, str) for nome in trabalharam_antes
    ):
        raise ValueError("trabalharam_antes deve ser um conjunto de nomes.")


def _validar_fixas(
    fixas: Mapping[date, Mapping[str, str]],
    datas: Sequence[date],
    ativas_por_nome: Mapping[str, Pessoa],
) -> None:
    """Confere as posições travadas antes de montar a escala."""

    for data, posicoes in fixas.items():
        quando = formatar_data(data)

        if data not in datas:
            raise ValueError(f"{quando} não faz parte da escala.")

        nomes = list(posicoes.values())

        if len(set(nomes)) != len(nomes):
            raise EscalaImpossivelError(
                f"{quando}: a mesma pessoa está travada em duas posições."
            )

        for posicao, nome in posicoes.items():
            if posicao not in POSICOES:
                raise ValueError(f"Posição inválida: {posicao!r}.")

            pessoa = ativas_por_nome.get(nome)
            nome_posicao = NOMES_POSICOES[posicao]

            if pessoa is None or not pessoa.pode_ocupar(posicao, data):
                raise EscalaImpossivelError(
                    f"{quando}: {nome} está travado(a) em {nome_posicao}, "
                    "mas não pode mais ocupar essa posição (ausência, função "
                    "ou pessoa inativa). Destrave ou troque antes de gerar."
                )


def montar_escala(
    pessoas: Sequence[Pessoa],
    datas: Sequence[date],
    historico: Mapping[str, int] | None = None,
    *,
    trabalharam_antes: Collection[str] = frozenset(),
    fixas: Mapping[date, Mapping[str, str]] | None = None,
    rng: Random | None = None,
) -> list[EscalaDia]:
    """
    Monta a escala para as datas informadas (os domingos do mês).

    Args:
        pessoas: equipe; pessoas inativas são ignoradas.
        datas: datas da escala, em ordem crescente.
        historico: participações anteriores por nome.
        trabalharam_antes: nomes de quem serviu no domingo anterior
            à primeira data (ex.: último domingo do mês anterior).
        fixas: posições já decididas (travadas), por data:
            {data: {posicao: nome}}. São mantidas e marcadas como
            travadas no resultado.
        rng: gerador aleatório opcional, útil para testes reproduzíveis.

    Returns:
        Um EscalaDia por data, identificando as pessoas pelo nome.
    """

    historico = Counter(historico or {})
    fixas = fixas or {}
    _validar_entrada(pessoas, datas, historico, trabalharam_antes)

    ativas = [pessoa for pessoa in pessoas if pessoa.ativo]
    ativas_por_nome = {pessoa.nome: pessoa for pessoa in ativas}
    _validar_fixas(fixas, datas, ativas_por_nome)

    gerador = rng if rng is not None else Random()

    # Quantidade de vezes que cada pessoa já foi escolhida
    # na escala que estamos construindo.
    usos_atuais: Counter[str] = Counter()

    escala: list[EscalaDia] = []

    # Pessoas que trabalharam no domingo imediatamente anterior.
    trabalharam_dia_anterior: set[str] = set(trabalharam_antes)

    for data in datas:

        fixas_dia = dict(fixas.get(data, {}))
        noite_fixa = {
            posicao: nome
            for posicao, nome in fixas_dia.items()
            if posicao != MANHA
        }
        nomes_fixos = set(fixas_dia.values())
        funcoes_livres = tuple(f for f in FUNCOES if f not in noite_fixa)

        # Quem está travado conta como já escolhido neste domingo.
        usos_com_fixas = usos_atuais.copy()
        usos_com_fixas.update(nomes_fixos)

        if MANHA in fixas_dia:
            ordem_manha = [ativas_por_nome[fixas_dia[MANHA]]]
        else:
            candidatos_manha = [
                pessoa
                for pessoa in ativas
                if pessoa.pode_ocupar(MANHA, data)
                and pessoa.nome not in nomes_fixos
            ]

            if not candidatos_manha:
                raise EscalaImpossivelError(
                    f"{formatar_data(data)}: não existe pessoa disponível "
                    "para a manhã."
                )

            ordem_manha = _ordem_ponderada(
                candidatos=candidatos_manha,
                historico=historico,
                usos_atuais=usos_com_fixas,
                trabalharam_dia_anterior=trabalharam_dia_anterior,
                rng=gerador,
            )

        resultado_noite = None
        pessoa_manha_escolhida = None

        # Tenta cada candidato da manhã até encontrar uma
        # combinação possível para as funções noturnas livres.
        for pessoa_manha in ordem_manha:

            usos_com_manha = usos_com_fixas.copy()
            if MANHA not in fixas_dia:
                usos_com_manha[pessoa_manha.nome] += 1

            atribuicoes_noturnas = _buscar_atribuicoes_noturnas(
                pessoas=ativas,
                data=data,
                funcoes_restantes=funcoes_livres,
                nomes_usados={pessoa_manha.nome, *nomes_fixos},
                historico=historico,
                usos_atuais=usos_com_manha,
                trabalharam_dia_anterior=trabalharam_dia_anterior,
                rng=gerador,
            )

            if atribuicoes_noturnas is not None:
                pessoa_manha_escolhida = pessoa_manha
                resultado_noite = {**atribuicoes_noturnas, **noite_fixa}
                break

        if resultado_noite is None or pessoa_manha_escolhida is None:
            raise EscalaImpossivelError(
                f"{formatar_data(data)}: não foi possível encontrar uma "
                "combinação válida para a manhã e as seis funções da noite. "
                "Verifique a disponibilidade e as funções das pessoas."
            )

        usos_atuais[pessoa_manha_escolhida.nome] += 1
        usos_atuais.update(resultado_noite.values())

        escala.append(
            EscalaDia(
                data=data,
                manha=pessoa_manha_escolhida.nome,
                noite={funcao: resultado_noite[funcao] for funcao in FUNCOES},
                travadas=frozenset(fixas_dia),
            )
        )

        # Elas terão peso reduzido no próximo domingo.
        trabalharam_dia_anterior = {
            pessoa_manha_escolhida.nome,
            *resultado_noite.values()
        }

    return escala


def candidatos_para(
    posicao: str,
    dia: EscalaDia,
    pessoas: Sequence[Pessoa],
) -> list[Pessoa]:
    """
    Pessoas que podem ocupar a posição neste domingo numa troca manual.

    `dia` é um domingo salvo, que identifica as pessoas por id. Exclui
    quem já ocupa outra posição no mesmo dia; o ocupante atual da
    própria posição continua elegível.
    """

    if posicao not in POSICOES:
        raise ValueError(f"Posição inválida: {posicao!r}.")

    ocupadas_em_outras = {
        dia.ocupante(outra) for outra in POSICOES if outra != posicao
    }

    return [
        pessoa
        for pessoa in pessoas
        if pessoa.pode_ocupar(posicao, dia.data)
        and pessoa.id not in ocupadas_em_outras
    ]


def permutas_para(
    posicao: str,
    dia: EscalaDia,
    pessoas: Sequence[Pessoa],
) -> list[tuple[Pessoa, str]]:
    """
    Pessoas já escaladas neste domingo que podem trocar de lugar com o
    ocupante de `posicao`: ela vem para `posicao` e o ocupante atual vai
    para a posição dela. Retorna (pessoa, posição atual dela).

    `dia` é um domingo salvo, que identifica as pessoas por id.
    """

    if posicao not in POSICOES:
        raise ValueError(f"Posição inválida: {posicao!r}.")

    por_id = {pessoa.id: pessoa for pessoa in pessoas}
    ocupante = por_id.get(dia.ocupante(posicao))

    if ocupante is None:
        return []

    permutas = []

    for outra in POSICOES:
        if outra == posicao:
            continue

        pessoa = por_id.get(dia.ocupante(outra))

        if (
            pessoa is not None
            and pessoa.id != ocupante.id
            and pessoa.pode_ocupar(posicao, dia.data)
            and ocupante.pode_ocupar(outra, dia.data)
        ):
            permutas.append((pessoa, outra))

    return permutas


def problemas_do_dia(
    dia: EscalaDia,
    pessoas_por_id: Mapping[str, Pessoa],
) -> list[str]:
    """
    Lista conflitos de um domingo já salvo (identificado por ids).

    Uma escala pode ficar inconsistente depois de salva: alguém marca
    uma ausência, perde uma função ou é desativado.
    """

    problemas = []
    quando = formatar_data(dia.data)

    if set(dia.noite) != set(FUNCOES):
        return [f"{quando}: a escala salva não tem todas as funções."]

    ids = dia.pessoas()

    if len(set(ids)) != len(ids):
        problemas.append(f"{quando}: há uma pessoa em mais de uma posição.")

    for posicao in POSICOES:
        pessoa = pessoas_por_id.get(dia.ocupante(posicao))
        nome_posicao = NOMES_POSICOES[posicao]

        if pessoa is None:
            problemas.append(
                f"{quando}: {nome_posicao} está com uma pessoa não cadastrada."
            )
        elif not pessoa.ativo:
            problemas.append(
                f"{quando}: {pessoa.nome} ({nome_posicao}) está inativo(a)."
            )
        elif dia.data in pessoa.indisponibilidade:
            problemas.append(
                f"{quando}: {pessoa.nome} ({nome_posicao}) marcou ausência."
            )
        elif not pessoa.pode_ocupar(posicao, dia.data):
            problemas.append(
                f"{quando}: {pessoa.nome} não está habilitado(a) para "
                f"{nome_posicao}."
            )

    return problemas
