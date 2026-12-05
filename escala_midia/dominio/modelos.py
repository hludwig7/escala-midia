
from dataclasses import dataclass, field
from datetime import date


FUNCOES = (
    "projecao",
    "live",
    "mesaDeSom",
    "mesaDeSomLive",
    "fotografia",
    "auxiliar",
)

FUNCOES_VALIDAS = frozenset(FUNCOES)

# Posição do turno da manhã; não é uma função noturna.
MANHA = "manha"

# Todas as posições de um domingo, na ordem das colunas.
POSICOES = (MANHA, *FUNCOES)

NOMES_POSICOES = {
    MANHA: "Manhã",
    "projecao": "Projeção",
    "live": "Live",
    "mesaDeSom": "Mesa de Som",
    "mesaDeSomLive": "Mesa de Som Live",
    "fotografia": "Fotografia",
    "auxiliar": "Auxiliar",
}


@dataclass(slots=True)
class Pessoa:
    nome: str
    funcoes: set[str] = field(default_factory=set)
    disponivel_manha: bool = False
    indisponibilidade: set[date] = field(default_factory=set)
    id: str = ""
    ativo: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.nome, str) or not self.nome.strip():
            raise ValueError("O nome da pessoa não pode ser vazio.")

        self.nome = self.nome.strip()

        if not isinstance(self.disponivel_manha, bool):
            raise TypeError("disponivel_manha deve ser um booleano.")

        if not isinstance(self.ativo, bool):
            raise TypeError("ativo deve ser um booleano.")

        if not isinstance(self.id, str):
            raise TypeError("id deve ser um texto.")

        if isinstance(self.funcoes, str):
            raise TypeError("funcoes deve ser um conjunto de funções.")

        try:
            self.funcoes = set(self.funcoes)
        except TypeError as erro:
            raise TypeError("funcoes deve ser um conjunto válido.") from erro

        funcoes_invalidas = self.funcoes - FUNCOES_VALIDAS

        if funcoes_invalidas:
            raise ValueError(
                f"Funções inválidas para {self.nome}: {funcoes_invalidas}"
            )

        try:
            self.indisponibilidade = set(self.indisponibilidade)
        except TypeError as erro:
            raise TypeError(
                "indisponibilidade deve ser um conjunto de datas."
            ) from erro

        # datetime é subclasse de date; aceitar só datas puras evita
        # comparações erradas entre data e data-hora.
        if any(type(data) is not date for data in self.indisponibilidade):
            raise ValueError(
                "As datas de indisponibilidade devem ser datas (sem horário)."
            )

    def pode_ocupar(self, posicao: str, data: date) -> bool:
        """Indica se a pessoa pode ocupar a posição naquela data."""

        if not self.ativo or data in self.indisponibilidade:
            return False

        if posicao == MANHA:
            return self.disponivel_manha

        return posicao in self.funcoes


@dataclass(slots=True)
class EscalaDia:
    """
    Um domingo da escala.

    manha e os valores de noite identificam pessoas: o escalador usa
    nomes; os arquivos salvos usam ids (veja armazenamento.py).

    travadas: posições que "Gerar novamente" deve manter como estão.
    """

    data: date
    manha: str
    noite: dict[str, str]
    travadas: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        self.travadas = frozenset(self.travadas)

        invalidas = self.travadas - set(POSICOES)

        if invalidas:
            raise ValueError(f"Posições travadas inválidas: {sorted(invalidas)}")

    def posicao_de(self, pessoa: str) -> str | None:
        """Posição ocupada pela pessoa neste domingo (ou None)."""

        for posicao in POSICOES:
            if self.ocupante(posicao) == pessoa:
                return posicao

        return None

    def com_ocupante(self, posicao: str, pessoa: str) -> "EscalaDia":
        """Cópia do domingo com outra pessoa na posição."""

        if posicao == MANHA:
            return EscalaDia(self.data, pessoa, dict(self.noite), self.travadas)

        return EscalaDia(
            self.data, self.manha, {**self.noite, posicao: pessoa}, self.travadas
        )

    def ocupante(self, posicao: str) -> str:
        return self.manha if posicao == MANHA else self.noite[posicao]

    def pessoas(self) -> list[str]:
        return [self.manha, *self.noite.values()]
