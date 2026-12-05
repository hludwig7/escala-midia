import unittest
from datetime import date

from escala_midia.dominio.calendario import Mes


class TestMes(unittest.TestCase):

    def test_domingos_de_mes_com_quatro_domingos(self):
        self.assertEqual(
            Mes(2026, 12).domingos(),
            [date(2026, 12, 6), date(2026, 12, 13),
             date(2026, 12, 20), date(2026, 12, 27)],
        )

    def test_domingos_de_mes_com_cinco_domingos(self):
        # Novembro de 2026 começa num domingo.
        self.assertEqual(
            Mes(2026, 11).domingos(),
            [date(2026, 11, 1), date(2026, 11, 8), date(2026, 11, 15),
             date(2026, 11, 22), date(2026, 11, 29)],
        )

    def test_todos_os_domingos_de_um_ano(self):
        todos = [d for m in range(1, 13) for d in Mes(2027, m).domingos()]

        self.assertEqual(len(todos), 52)
        self.assertTrue(all(d.weekday() == 6 for d in todos))
        self.assertTrue(all(b - a == todos[1] - todos[0] for a, b in zip(todos, todos[1:])))

    def test_fevereiro_bissexto(self):
        # 2032: fevereiro com 29 dias começando num domingo -> 5 domingos.
        self.assertEqual(len(Mes(2032, 2).domingos()), 5)
        self.assertEqual(Mes(2032, 2).domingos()[-1], date(2032, 2, 29))

    def test_texto(self):
        self.assertEqual(str(Mes(2026, 1)), "2026-01")
        self.assertEqual(Mes.de_texto("2026-01"), Mes(2026, 1))
        self.assertEqual(Mes(2026, 3).titulo, "Março de 2026")

    def test_texto_invalido(self):
        for texto in ("2026-1", "2026-13", "2026-00", "26-01", "1999-12",
                      "2101-01", "2026/01", "", None, "2026-01x"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    Mes.de_texto(texto)

    def test_anterior_atravessa_o_ano(self):
        self.assertEqual(Mes(2027, 1).anterior(), Mes(2026, 12))
        self.assertEqual(Mes(2026, 5).anterior(), Mes(2026, 4))

    def test_anteriores(self):
        self.assertEqual(
            Mes(2027, 2).anteriores(4),
            [Mes(2027, 1), Mes(2026, 12), Mes(2026, 11), Mes(2026, 10)],
        )

    def test_anteriores_param_no_limite_do_calendario(self):
        self.assertEqual(Mes(2000, 2).anteriores(4), [Mes(2000, 1)])
        self.assertEqual(Mes(2000, 1).anteriores(1), [])

    def test_ordem_e_contem(self):
        self.assertLess(Mes(2026, 12), Mes(2027, 1))
        self.assertTrue(Mes(2026, 12).contem(date(2026, 12, 31)))
        self.assertFalse(Mes(2026, 12).contem(date(2027, 12, 1)))

    def test_tipos_invalidos(self):
        for ano, mes in ((2026.0, 1), (2026, True), ("2026", 1)):
            with self.subTest(ano=ano, mes=mes):
                with self.assertRaises(TypeError):
                    Mes(ano, mes)


if __name__ == "__main__":
    unittest.main()
