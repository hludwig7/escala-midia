
import re
from dataclasses import dataclass
from datetime import date, timedelta


ANO_MINIMO = 2000
ANO_MAXIMO = 2100

NOMES_MESES = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)

DOMINGO = 6

_PADRAO_MES = re.compile(r"(\d{4})-(\d{2})")


@dataclass(frozen=True, order=True, slots=True)
class Mes:
    ano: int
    mes: int

    def __post_init__(self) -> None:
        for valor in (self.ano, self.mes):
            if type(valor) is not int:
                raise TypeError("Ano e mês devem ser inteiros.")

        if not ANO_MINIMO <= self.ano <= ANO_MAXIMO:
            raise ValueError(
                f"O ano deve estar entre {ANO_MINIMO} e {ANO_MAXIMO}."
            )

        if not 1 <= self.mes <= 12:
            raise ValueError("O mês deve estar entre 1 e 12.")

    @classmethod
    def de_texto(cls, texto: str) -> "Mes":
        """Interpreta 'AAAA-MM'."""

        correspondencia = (
            _PADRAO_MES.fullmatch(texto) if isinstance(texto, str) else None
        )

        if correspondencia is None:
            raise ValueError(f"Mês inválido: {texto!r}. Use o formato AAAA-MM.")

        ano, mes = correspondencia.groups()
        return cls(int(ano), int(mes))

    @classmethod
    def da_data(cls, data: date) -> "Mes":
        return cls(data.year, data.month)

    def __str__(self) -> str:
        return f"{self.ano:04d}-{self.mes:02d}"

    @property
    def titulo(self) -> str:
        return f"{NOMES_MESES[self.mes - 1]} de {self.ano}"

    def anterior(self) -> "Mes":
        if self.mes == 1:
            return Mes(self.ano - 1, 12)
        return Mes(self.ano, self.mes - 1)

    def anteriores(self, quantidade: int) -> list["Mes"]:
        """Os `quantidade` meses anteriores, do mais recente ao mais antigo."""

        meses = []
        atual = self

        for _ in range(quantidade):
            # Para no limite do calendário suportado em vez de falhar.
            if atual == Mes(ANO_MINIMO, 1):
                break
            atual = atual.anterior()
            meses.append(atual)

        return meses

    def domingos(self) -> list[date]:
        primeiro = date(self.ano, self.mes, 1)
        dia = primeiro + timedelta(days=(DOMINGO - primeiro.weekday()) % 7)

        domingos = []

        while dia.month == self.mes:
            domingos.append(dia)
            dia += timedelta(days=7)

        return domingos

    def contem(self, data: date) -> bool:
        return (data.year, data.month) == (self.ano, self.mes)
