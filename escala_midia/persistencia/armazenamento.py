"""
Persistência do hub em arquivos JSON.

    dados/pessoas.json          equipe (com ids estáveis)
    dados/escalas/AAAA-MM.json  uma escala por mês

As escalas guardam ids, não nomes: renomear uma pessoa não perde o
histórico dela. Toda escrita é atômica (arquivo temporário + os.replace).
"""

import json
import os
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Iterable, Sequence

from escala_midia.dominio.calendario import Mes
from escala_midia.persistencia.equipe_inicial import EQUIPE_INICIAL
from escala_midia.dominio.modelos import FUNCOES, POSICOES, EscalaDia, Pessoa


VERSAO_FORMATO = 1

_PADRAO_ARQUIVO_ESCALA = re.compile(r"(\d{4}-\d{2})\.json")


class DadosInvalidosError(ValueError):
    """Um arquivo de dados existe, mas não pode ser lido."""


@dataclass(slots=True)
class EscalaSalva:
    mes: Mes
    dias: list[EscalaDia]
    gerada_em: str
    atualizada_em: str


def agora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Conversões
# ---------------------------------------------------------------------------

def pessoa_para_dict(pessoa: Pessoa) -> dict[str, Any]:
    return {
        "id": pessoa.id,
        "nome": pessoa.nome,
        "funcoes": [funcao for funcao in FUNCOES if funcao in pessoa.funcoes],
        "disponivel_manha": pessoa.disponivel_manha,
        "ativo": pessoa.ativo,
        "indisponibilidade": sorted(
            data.isoformat() for data in pessoa.indisponibilidade
        ),
    }


def interpretar_data(texto: Any) -> date:
    if not isinstance(texto, str):
        raise ValueError(f"Data inválida: {texto!r}. Use AAAA-MM-DD.")

    try:
        data = date.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"Data inválida: {texto!r}. Use AAAA-MM-DD.") from None

    # fromisoformat também aceita AAAAMMDD; exigimos um único formato.
    if data.isoformat() != texto:
        raise ValueError(f"Data inválida: {texto!r}. Use AAAA-MM-DD.")

    return data


def pessoa_de_dict(dados: Any) -> Pessoa:
    """Lê uma pessoa de pessoas.json, conferindo cada tipo."""

    if not isinstance(dados, dict):
        raise ValueError("Cada pessoa deve ser um objeto.")

    identificador = dados.get("id")
    funcoes = dados.get("funcoes")
    indisponibilidade = dados.get("indisponibilidade")

    if not isinstance(identificador, str) or not identificador:
        raise ValueError("Pessoa sem id.")

    if not isinstance(funcoes, list) or not all(
        isinstance(funcao, str) for funcao in funcoes
    ):
        raise ValueError(f"Funções inválidas para a pessoa {identificador}.")

    if not isinstance(indisponibilidade, list):
        raise ValueError(
            f"Indisponibilidade inválida para a pessoa {identificador}."
        )

    return Pessoa(
        id=identificador,
        nome=dados.get("nome"),
        funcoes=set(funcoes),
        disponivel_manha=dados.get("disponivel_manha"),
        ativo=dados.get("ativo"),
        indisponibilidade={interpretar_data(d) for d in indisponibilidade},
    )


def traduzir_escala(
    dias: Sequence[EscalaDia],
    mapa: dict[str, str],
) -> list[EscalaDia]:
    """
    Troca os identificadores de pessoa (nome ↔ id) usando `mapa`.

    Identificadores ausentes do mapa são mantidos como estão.
    """

    return [
        EscalaDia(
            data=dia.data,
            manha=mapa.get(dia.manha, dia.manha),
            noite={
                funcao: mapa.get(pessoa, pessoa)
                for funcao, pessoa in dia.noite.items()
            },
            travadas=dia.travadas,
        )
        for dia in dias
    ]


def _dia_para_dict(dia: EscalaDia) -> dict[str, Any]:
    return {
        "data": dia.data.isoformat(),
        "manha": dia.manha,
        "noite": {funcao: dia.noite[funcao] for funcao in FUNCOES},
        "travadas": [p for p in POSICOES if p in dia.travadas],
    }


def _dia_de_dict(dados: Any) -> EscalaDia:
    if not isinstance(dados, dict):
        raise ValueError("Cada domingo deve ser um objeto.")

    noite = dados.get("noite")

    if not isinstance(noite, dict) or set(noite) != set(FUNCOES):
        raise ValueError("Domingo sem todas as funções da noite.")

    ids = [dados.get("manha"), *noite.values()]

    if not all(isinstance(valor, str) and valor for valor in ids):
        raise ValueError("Domingo com posição vazia.")

    # Arquivos anteriores às travas não têm este campo.
    travadas = dados.get("travadas", [])

    if not isinstance(travadas, list) or not all(
        isinstance(posicao, str) for posicao in travadas
    ):
        raise ValueError("Lista de posições travadas inválida.")

    return EscalaDia(
        data=interpretar_data(dados.get("data")),
        manha=dados["manha"],
        noite={funcao: noite[funcao] for funcao in FUNCOES},
        travadas=frozenset(travadas),
    )


def validar_estrutura_escala(mes: Mes, dias: Sequence[EscalaDia]) -> None:
    if not dias:
        raise ValueError("A escala está vazia.")

    datas = [dia.data for dia in dias]

    if any(not mes.contem(data) for data in datas):
        raise ValueError(f"A escala de {mes} tem datas de outro mês.")

    if any(anterior >= atual for anterior, atual in zip(datas, datas[1:])):
        raise ValueError("As datas da escala devem estar em ordem e sem repetição.")

    for dia in dias:
        if set(dia.noite) != set(FUNCOES):
            raise ValueError(
                f"{dia.data.isoformat()}: existem funções ausentes ou inválidas."
            )

        pessoas = dia.pessoas()

        if len(set(pessoas)) != len(pessoas):
            raise ValueError(
                f"{dia.data.isoformat()}: existem pessoas repetidas no dia."
            )


# ---------------------------------------------------------------------------
# Arquivos
# ---------------------------------------------------------------------------

def _gravar_json(caminho: Path, conteudo: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho_temporario = None

    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            prefix=f".{caminho.stem}_",
            suffix=".tmp",
            dir=caminho.parent,
            delete=False,
        ) as temporario:
            caminho_temporario = Path(temporario.name)
            json.dump(conteudo, temporario, ensure_ascii=False, indent=2)
            temporario.write("\n")
            temporario.flush()
            os.fsync(temporario.fileno())

        os.replace(caminho_temporario, caminho)
        caminho_temporario = None

    finally:
        if caminho_temporario is not None:
            caminho_temporario.unlink(missing_ok=True)


def _ler_json(caminho: Path) -> Any:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise DadosInvalidosError(
            f"O arquivo {caminho.name} está corrompido: {erro}"
        ) from erro


class Armazenamento:

    def __init__(self, pasta: Path) -> None:
        self.pasta = Path(pasta)
        self.arquivo_pessoas = self.pasta / "pessoas.json"
        self.pasta_escalas = self.pasta / "escalas"

    # -- pessoas -------------------------------------------------------------

    def inicializar(self) -> bool:
        """Cria pessoas.json com a equipe inicial, se ainda não existir."""

        if self.arquivo_pessoas.exists():
            return False

        pessoas: list[Pessoa] = []

        for nome, funcoes, disponivel_manha in EQUIPE_INICIAL:
            pessoas.append(Pessoa(
                id=self.novo_id(pessoas),
                nome=nome,
                funcoes=funcoes,
                disponivel_manha=disponivel_manha,
            ))

        self.salvar_pessoas(pessoas)
        return True

    def carregar_pessoas(self) -> list[Pessoa]:
        if not self.arquivo_pessoas.exists():
            return []

        conteudo = _ler_json(self.arquivo_pessoas)

        try:
            if not isinstance(conteudo, dict) or not isinstance(
                conteudo.get("pessoas"), list
            ):
                raise ValueError("estrutura inesperada")

            pessoas = [pessoa_de_dict(item) for item in conteudo["pessoas"]]
            self._validar_unicidade(pessoas)

        except (ValueError, TypeError) as erro:
            raise DadosInvalidosError(
                f"O arquivo {self.arquivo_pessoas.name} é inválido: {erro}"
            ) from erro

        return pessoas

    def salvar_pessoas(self, pessoas: Sequence[Pessoa]) -> None:
        self._validar_unicidade(pessoas)

        _gravar_json(self.arquivo_pessoas, {
            "versao": VERSAO_FORMATO,
            "pessoas": [
                pessoa_para_dict(pessoa)
                for pessoa in sorted(pessoas, key=lambda p: p.nome.casefold())
            ],
        })

    @staticmethod
    def _validar_unicidade(pessoas: Sequence[Pessoa]) -> None:
        ids = [pessoa.id for pessoa in pessoas]

        if not all(ids) or len(set(ids)) != len(ids):
            raise ValueError("Toda pessoa precisa de um id único.")

        nomes = [pessoa.nome.casefold() for pessoa in pessoas]

        if len(set(nomes)) != len(nomes):
            raise ValueError("Já existe uma pessoa com esse nome.")

    @staticmethod
    def novo_id(pessoas: Iterable[Pessoa]) -> str:
        existentes = {pessoa.id for pessoa in pessoas}

        while True:
            identificador = uuid.uuid4().hex[:8]
            if identificador not in existentes:
                return identificador

    # -- escalas -------------------------------------------------------------

    def _arquivo_escala(self, mes: Mes) -> Path:
        return self.pasta_escalas / f"{mes}.json"

    def carregar_escala(self, mes: Mes) -> EscalaSalva | None:
        """Escala salva do mês (pessoas identificadas por id), ou None."""

        caminho = self._arquivo_escala(mes)

        if not caminho.exists():
            return None

        conteudo = _ler_json(caminho)

        try:
            if not isinstance(conteudo, dict) or not isinstance(
                conteudo.get("dias"), list
            ):
                raise ValueError("estrutura inesperada")

            dias = [_dia_de_dict(item) for item in conteudo["dias"]]
            validar_estrutura_escala(mes, dias)

        except (ValueError, TypeError) as erro:
            raise DadosInvalidosError(
                f"O arquivo {caminho.name} é inválido: {erro}"
            ) from erro

        return EscalaSalva(
            mes=mes,
            dias=dias,
            gerada_em=str(conteudo.get("gerada_em", "")),
            atualizada_em=str(conteudo.get("atualizada_em", "")),
        )

    def salvar_escala(
        self,
        mes: Mes,
        dias: Sequence[EscalaDia],
        *,
        gerada_em: str | None = None,
    ) -> EscalaSalva:
        """Grava (substituindo) a escala do mês. `dias` usa ids."""

        validar_estrutura_escala(mes, dias)

        momento = agora_iso()
        salva = EscalaSalva(
            mes=mes,
            dias=list(dias),
            gerada_em=gerada_em or momento,
            atualizada_em=momento,
        )

        _gravar_json(self._arquivo_escala(mes), {
            "versao": VERSAO_FORMATO,
            "mes": str(mes),
            "gerada_em": salva.gerada_em,
            "atualizada_em": salva.atualizada_em,
            "dias": [_dia_para_dict(dia) for dia in salva.dias],
        })

        return salva

    def remover_escala(self, mes: Mes) -> bool:
        caminho = self._arquivo_escala(mes)

        if not caminho.exists():
            return False

        caminho.unlink()
        return True

    def meses_salvos(self) -> list[Mes]:
        if not self.pasta_escalas.is_dir():
            return []

        meses = []

        for caminho in self.pasta_escalas.glob("*.json"):
            correspondencia = _PADRAO_ARQUIVO_ESCALA.fullmatch(caminho.name)

            if correspondencia is None:
                continue

            try:
                meses.append(Mes.de_texto(correspondencia.group(1)))
            except ValueError:
                continue

        return sorted(meses)

    def ids_em_uso(self) -> set[str]:
        """Ids que aparecem em alguma escala salva."""

        ids: set[str] = set()

        for mes in self.meses_salvos():
            salva = self.carregar_escala(mes)

            if salva is not None:
                for dia in salva.dias:
                    ids.update(dia.pessoas())

        return ids

    def participacoes(self, meses: Iterable[Mes]) -> Counter[str]:
        """Participações por id nos meses informados que tiverem escala."""

        contagem: Counter[str] = Counter()

        for mes in meses:
            salva = self.carregar_escala(mes)

            if salva is not None:
                for dia in salva.dias:
                    contagem.update(dia.pessoas())

        return contagem
