import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from escala_midia.persistencia.armazenamento import (
    Armazenamento,
    DadosInvalidosError,
    interpretar_data,
    pessoa_de_dict,
    pessoa_para_dict,
    traduzir_escala,
)
from escala_midia.dominio.calendario import Mes
from escala_midia.persistencia.equipe_inicial import EQUIPE_INICIAL
from escala_midia.dominio.modelos import FUNCOES, EscalaDia, Pessoa


DEZEMBRO = Mes(2026, 12)


def escala_de_ids(mes: Mes, prefixo: str = "p") -> list[EscalaDia]:
    return [
        EscalaDia(
            data=domingo,
            manha=f"{prefixo}0",
            noite={funcao: f"{prefixo}{i}" for i, funcao in enumerate(FUNCOES, 1)},
        )
        for domingo in mes.domingos()
    ]


class BaseArmazenamento(unittest.TestCase):

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._temp.name)
        self.arm = Armazenamento(self.pasta)

    def tearDown(self):
        self._temp.cleanup()

    def arquivos_temporarios(self) -> list[Path]:
        return [p for p in self.pasta.rglob("*") if p.name.endswith(".tmp")]


class TestPessoas(BaseArmazenamento):

    def test_inicializar_cria_equipe_inicial_uma_vez(self):
        self.assertTrue(self.arm.inicializar())
        pessoas = self.arm.carregar_pessoas()

        self.assertEqual(len(pessoas), len(EQUIPE_INICIAL))
        self.assertEqual(len({p.id for p in pessoas}), len(pessoas))
        self.assertTrue(all(p.ativo for p in pessoas))

        # Uma segunda chamada não sobrescreve as alterações.
        self.arm.salvar_pessoas(pessoas[:3])
        self.assertFalse(self.arm.inicializar())
        self.assertEqual(len(self.arm.carregar_pessoas()), 3)

    def test_ida_e_volta_preserva_todos_os_campos(self):
        original = Pessoa(
            id="abc",
            nome="Letícia",
            funcoes={"fotografia", "live"},
            disponivel_manha=True,
            ativo=False,
            indisponibilidade={date(2026, 12, 6), date(2026, 12, 20)},
        )

        self.arm.salvar_pessoas([original])

        self.assertEqual(self.arm.carregar_pessoas(), [original])
        self.assertEqual(self.arquivos_temporarios(), [])

        texto = self.arm.arquivo_pessoas.read_text(encoding="utf-8")
        self.assertIn("Letícia", texto)   # UTF-8 legível, sem í

    def test_salvar_rejeita_nomes_ou_ids_repetidos(self):
        with self.assertRaisesRegex(ValueError, "nome"):
            self.arm.salvar_pessoas([
                Pessoa(id="a", nome="Ana"), Pessoa(id="b", nome="ana "),
            ])

        with self.assertRaisesRegex(ValueError, "id"):
            self.arm.salvar_pessoas([
                Pessoa(id="a", nome="Ana"), Pessoa(id="a", nome="Bia"),
            ])

        with self.assertRaisesRegex(ValueError, "id"):
            self.arm.salvar_pessoas([Pessoa(nome="Sem id")])

        self.assertFalse(self.arm.arquivo_pessoas.exists())

    def test_arquivo_corrompido(self):
        self.arm.arquivo_pessoas.parent.mkdir(parents=True, exist_ok=True)

        for conteudo in ("{ruim", "[]", '{"pessoas": [{"nome": "X"}]}'):
            with self.subTest(conteudo=conteudo):
                self.arm.arquivo_pessoas.write_text(conteudo, encoding="utf-8")
                with self.assertRaises(DadosInvalidosError):
                    self.arm.carregar_pessoas()

    def test_pessoa_de_dict_confere_tipos(self):
        valido = pessoa_para_dict(Pessoa(id="a", nome="Ana", funcoes={"live"}))

        self.assertEqual(pessoa_de_dict(valido).nome, "Ana")

        for campo, valor in (
            ("funcoes", "live"),
            ("disponivel_manha", "sim"),
            ("ativo", 1),
            ("indisponibilidade", ["06/12/2026"]),
            ("id", ""),
        ):
            with self.subTest(campo=campo):
                with self.assertRaises((ValueError, TypeError)):
                    pessoa_de_dict({**valido, campo: valor})

    def test_interpretar_data_exige_formato_iso(self):
        self.assertEqual(interpretar_data("2026-12-06"), date(2026, 12, 6))

        for texto in ("20261206", "2026-12-32", "06/12/2026", 20261206, None):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    interpretar_data(texto)


class TestEscalas(BaseArmazenamento):

    def test_salvar_e_carregar(self):
        dias = escala_de_ids(DEZEMBRO)

        salva = self.arm.salvar_escala(DEZEMBRO, dias)
        lida = self.arm.carregar_escala(DEZEMBRO)

        self.assertEqual(lida.dias, dias)
        self.assertEqual(lida.gerada_em, salva.gerada_em)
        self.assertTrue((self.pasta / "escalas" / "2026-12.json").is_file())
        self.assertEqual(self.arquivos_temporarios(), [])

    def test_travadas_ida_e_volta(self):
        dias = escala_de_ids(DEZEMBRO)
        dias[1] = EscalaDia(dias[1].data, dias[1].manha, dias[1].noite,
                            frozenset({"live", "manha"}))

        self.arm.salvar_escala(DEZEMBRO, dias)
        lida = self.arm.carregar_escala(DEZEMBRO)

        self.assertEqual(lida.dias[1].travadas, {"live", "manha"})
        self.assertEqual(lida.dias[0].travadas, frozenset())
        conteudo = json.loads((self.pasta / "escalas" / "2026-12.json").read_text(encoding="utf-8"))
        self.assertEqual(conteudo["dias"][1]["travadas"], ["manha", "live"])

    def test_arquivo_antigo_sem_travadas(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))
        caminho = self.pasta / "escalas" / "2026-12.json"
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
        for dia in conteudo["dias"]:
            del dia["travadas"]
        caminho.write_text(json.dumps(conteudo), encoding="utf-8")

        lida = self.arm.carregar_escala(DEZEMBRO)

        self.assertTrue(all(dia.travadas == frozenset() for dia in lida.dias))

    def test_travadas_invalidas_no_arquivo(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))
        caminho = self.pasta / "escalas" / "2026-12.json"
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))

        for invalido in (["bateria"], "live", [1]):
            with self.subTest(travadas=invalido):
                conteudo["dias"][0]["travadas"] = invalido
                caminho.write_text(json.dumps(conteudo), encoding="utf-8")
                with self.assertRaises(DadosInvalidosError):
                    self.arm.carregar_escala(DEZEMBRO)

    def test_traduzir_mantem_travadas(self):
        dia = EscalaDia(DEZEMBRO.domingos()[0], "p0",
                        {f: f"p{i}" for i, f in enumerate(FUNCOES, 1)}, {"live"})
        self.assertEqual(traduzir_escala([dia], {"p0": "Ana"})[0].travadas, {"live"})

    def test_mes_sem_escala(self):
        self.assertIsNone(self.arm.carregar_escala(DEZEMBRO))

    def test_salvar_de_novo_substitui_e_preserva_gerada_em(self):
        primeira = self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))
        segunda = self.arm.salvar_escala(
            DEZEMBRO,
            escala_de_ids(DEZEMBRO, "q"),
            gerada_em=primeira.gerada_em,
        )

        lida = self.arm.carregar_escala(DEZEMBRO)

        self.assertEqual(lida.dias[0].manha, "q0")
        self.assertEqual(lida.gerada_em, primeira.gerada_em)
        self.assertEqual(lida.atualizada_em, segunda.atualizada_em)
        self.assertEqual(self.arm.meses_salvos(), [DEZEMBRO])

    def test_rejeita_escala_invalida(self):
        dias = escala_de_ids(DEZEMBRO)

        casos = {
            "vazia": [],
            "outro mês": escala_de_ids(Mes(2027, 1)),
            "fora de ordem": list(reversed(dias)),
            "pessoa repetida": [
                EscalaDia(dias[0].data, "p1", dict(dias[0].noite)), *dias[1:]
            ],
            "função faltando": [
                EscalaDia(dias[0].data, "p0", {"live": "p1"}), *dias[1:]
            ],
        }

        for nome, escala in casos.items():
            with self.subTest(caso=nome):
                with self.assertRaises(ValueError):
                    self.arm.salvar_escala(DEZEMBRO, escala)

        self.assertIsNone(self.arm.carregar_escala(DEZEMBRO))

    def test_arquivo_de_escala_corrompido(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))
        caminho = self.pasta / "escalas" / "2026-12.json"
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
        conteudo["dias"][0]["noite"].pop("live")
        caminho.write_text(json.dumps(conteudo), encoding="utf-8")

        with self.assertRaisesRegex(DadosInvalidosError, "2026-12.json"):
            self.arm.carregar_escala(DEZEMBRO)

    def test_remover(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))

        self.assertTrue(self.arm.remover_escala(DEZEMBRO))
        self.assertFalse(self.arm.remover_escala(DEZEMBRO))
        self.assertIsNone(self.arm.carregar_escala(DEZEMBRO))

    def test_meses_salvos_ignora_arquivos_estranhos(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))
        self.arm.salvar_escala(Mes(2026, 11), escala_de_ids(Mes(2026, 11)))
        (self.pasta / "escalas" / "notas.json").write_text("{}", encoding="utf-8")
        (self.pasta / "escalas" / "2026-13.json").write_text("{}", encoding="utf-8")

        self.assertEqual(self.arm.meses_salvos(), [Mes(2026, 11), DEZEMBRO])

    def test_participacoes_e_ids_em_uso(self):
        self.arm.salvar_escala(DEZEMBRO, escala_de_ids(DEZEMBRO))          # 4 domingos
        self.arm.salvar_escala(Mes(2026, 11), escala_de_ids(Mes(2026, 11), "n"))

        contagem = self.arm.participacoes([DEZEMBRO, Mes(2027, 1)])

        self.assertEqual(contagem["p0"], 4)
        self.assertEqual(contagem.total(), 4 * 7)
        self.assertIn("n3", self.arm.ids_em_uso())
        self.assertIn("p6", self.arm.ids_em_uso())

    def test_traduzir_escala(self):
        dias = escala_de_ids(DEZEMBRO)[:1]

        traduzida = traduzir_escala(dias, {"p0": "Ana", "p1": "Bia"})

        self.assertEqual(traduzida[0].manha, "Ana")
        self.assertEqual(traduzida[0].noite[FUNCOES[0]], "Bia")
        self.assertEqual(traduzida[0].noite[FUNCOES[1]], "p2")


if __name__ == "__main__":
    unittest.main()
