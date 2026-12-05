import unittest
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from escala_midia.dominio.calendario import Mes
from escala_midia.dominio.modelos import FUNCOES, EscalaDia
from escala_midia.exportacao.planilha import COLUNAS_EXCEL, gerar_excel


DEZEMBRO = Mes(2026, 12)


def escala_com_nomes(mes: Mes) -> list[EscalaDia]:
    return [
        EscalaDia(
            data=domingo,
            manha=f"Manhã {indice}",
            noite={funcao: f"{funcao} {indice}" for funcao in FUNCOES},
        )
        for indice, domingo in enumerate(mes.domingos(), 1)
    ]


class TestGerarExcel(unittest.TestCase):

    def test_conteudo_da_planilha(self):
        conteudo = gerar_excel(DEZEMBRO, escala_com_nomes(DEZEMBRO))
        workbook = load_workbook(BytesIO(conteudo))
        planilha = workbook.active

        self.assertEqual(planilha.title, "Dezembro 2026")
        linhas = list(planilha.iter_rows(values_only=True))

        self.assertEqual(list(linhas[0]), COLUNAS_EXCEL)
        self.assertEqual(COLUNAS_EXCEL[:3], ["Data", "Manhã", "Projeção"])
        self.assertEqual(len(linhas), 1 + len(DEZEMBRO.domingos()))

        primeira = linhas[1]
        self.assertEqual(primeira[0], datetime(2026, 12, 6))
        self.assertEqual(primeira[1], "Manhã 1")
        self.assertEqual(primeira[2], "projecao 1")
        self.assertEqual(planilha["A2"].number_format, "DD/MM/YYYY")
        self.assertIn("TabelaEscala", planilha.tables)

    def test_rejeita_escala_vazia_ou_incompleta(self):
        with self.assertRaises(ValueError):
            gerar_excel(DEZEMBRO, [])

        incompleto = EscalaDia(date(2026, 12, 6), "A", {"live": "B"})
        with self.assertRaisesRegex(ValueError, "funções"):
            gerar_excel(DEZEMBRO, [incompleto])


if __name__ == "__main__":
    unittest.main()
