import tempfile
import unittest
from datetime import date
from pathlib import Path
from random import Random
from unittest import mock

from escala_midia import servico
from escala_midia.persistencia.armazenamento import Armazenamento
from escala_midia.dominio.calendario import Mes
from escala_midia.dominio.escalador import EscalaImpossivelError
from escala_midia.dominio.modelos import FUNCOES, MANHA, EscalaDia, Pessoa
from escala_midia.servico import NaoEncontradoError


DEZEMBRO = Mes(2026, 12)
JANEIRO = Mes(2027, 1)


def equipe(quantidade: int = 12) -> list[Pessoa]:
    return [
        Pessoa(
            id=f"p{indice}",
            nome=f"Pessoa {indice}",
            funcoes=set(FUNCOES),
            disponivel_manha=True,
        )
        for indice in range(1, quantidade + 1)
    ]


class BaseServico(unittest.TestCase):

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.arm = Armazenamento(Path(self._temp.name))
        self.arm.salvar_pessoas(equipe())

    def tearDown(self):
        self._temp.cleanup()

    def salvar_mes_fixo(self, mes: Mes, manha: str = "p1") -> None:
        """Escala em que as mesmas 7 pessoas servem todos os domingos."""

        outros = [f"p{i}" for i in range(2, 8)]
        self.arm.salvar_escala(mes, [
            EscalaDia(domingo, manha, dict(zip(FUNCOES, outros)))
            for domingo in mes.domingos()
        ])


class TestPessoas(BaseServico):

    def test_criar_valida_os_campos(self):
        nova = servico.criar_pessoa(self.arm, {
            "nome": "  Nova  ", "funcoes": ["live"], "disponivel_manha": False,
        })

        self.assertEqual(nova.nome, "Nova")
        self.assertTrue(nova.ativo)
        self.assertIn(nova.id, {p.id for p in self.arm.carregar_pessoas()})

        invalidos = [
            {"nome": "", "funcoes": ["live"], "disponivel_manha": False},
            {"nome": "X", "funcoes": "live", "disponivel_manha": False},
            {"nome": "X", "funcoes": ["bateria"], "disponivel_manha": False},
            {"nome": "X", "funcoes": ["live"], "disponivel_manha": "sim"},
            {"nome": "X", "funcoes": [], "disponivel_manha": False},
            {"nome": "x" * 61, "funcoes": ["live"], "disponivel_manha": False},
            {"nome": "pessoa 1", "funcoes": ["live"], "disponivel_manha": False},
            ["não", "é", "objeto"],
        ]
        for dados in invalidos:
            with self.subTest(dados=dados):
                with self.assertRaises(ValueError):
                    servico.criar_pessoa(self.arm, dados)

    def test_atualizar_preserva_ausencias_e_id(self):
        servico.definir_ausencia(self.arm, "p1", "2026-12-06", True)

        atualizada = servico.atualizar_pessoa(self.arm, "p1", {
            "nome": "Renomeada", "funcoes": ["live"],
            "disponivel_manha": False, "ativo": True,
        })

        self.assertEqual(atualizada.id, "p1")
        self.assertEqual(atualizada.indisponibilidade, {date(2026, 12, 6)})

    def test_pessoa_inexistente(self):
        with self.assertRaises(NaoEncontradoError):
            servico.remover_pessoa(self.arm, "nao-existe")

    def test_remover_apaga_quem_nunca_serviu(self):
        self.assertEqual(servico.remover_pessoa(self.arm, "p12"), "removida")
        self.assertNotIn("p12", {p.id for p in self.arm.carregar_pessoas()})

    def test_remover_desativa_quem_tem_historico(self):
        self.salvar_mes_fixo(DEZEMBRO)

        self.assertEqual(servico.remover_pessoa(self.arm, "p1"), "desativada")

        pessoa = next(p for p in self.arm.carregar_pessoas() if p.id == "p1")
        self.assertFalse(pessoa.ativo)

    def test_ausencia_so_em_domingo(self):
        servico.definir_ausencia(self.arm, "p1", "2026-12-13", True)
        servico.definir_ausencia(self.arm, "p1", "2026-12-13", True)  # idempotente
        pessoa = servico.definir_ausencia(self.arm, "p1", "2026-12-20", True)
        self.assertEqual(pessoa.indisponibilidade, {date(2026, 12, 13), date(2026, 12, 20)})

        pessoa = servico.definir_ausencia(self.arm, "p1", "2026-12-13", False)
        self.assertEqual(pessoa.indisponibilidade, {date(2026, 12, 20)})

        with self.assertRaisesRegex(ValueError, "domingo"):
            servico.definir_ausencia(self.arm, "p1", "2026-12-14", True)

        with self.assertRaises(ValueError):
            servico.definir_ausencia(self.arm, "p1", "2026-12-13", "sim")


class TestGerarMes(BaseServico):

    def test_gera_um_dia_por_domingo_e_salva_ids(self):
        salva = servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))

        self.assertEqual([d.data for d in salva.dias], DEZEMBRO.domingos())
        ids = {p.id for p in self.arm.carregar_pessoas()}
        for dia in self.arm.carregar_escala(DEZEMBRO).dias:
            self.assertTrue(set(dia.pessoas()) <= ids)

    def test_gerar_de_novo_substitui_o_mes(self):
        servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))
        servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(2))

        self.assertEqual(self.arm.meses_salvos(), [DEZEMBRO])
        # O próprio mês nunca conta no histórico dele mesmo.
        self.assertEqual(
            servico.equilibrio(self.arm, DEZEMBRO)["meses_historico"], []
        )

    def test_respeita_ausencias(self):
        for indice in range(1, 6):
            servico.definir_ausencia(self.arm, f"p{indice}", "2026-12-13", True)

        for semente in range(10):
            salva = servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(semente))
            dia = next(d for d in salva.dias if d.data == date(2026, 12, 13))
            self.assertFalse({"p1", "p2", "p3", "p4", "p5"} & set(dia.pessoas()))

    def test_impossivel_nao_altera_a_escala_salva(self):
        servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))
        antes = self.arm.carregar_escala(DEZEMBRO)

        for indice in range(1, 7):
            servico.definir_ausencia(self.arm, f"p{indice}", "2026-12-06", True)

        with self.assertRaises(EscalaImpossivelError):
            servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))

        self.assertEqual(self.arm.carregar_escala(DEZEMBRO), antes)

    def test_sem_equipe(self):
        self.arm.salvar_pessoas([])
        with self.assertRaisesRegex(ValueError, "Cadastre"):
            servico.gerar_mes(self.arm, DEZEMBRO)

    def test_historico_usa_so_os_meses_anteriores_da_janela(self):
        for mes in (Mes(2026, 7), Mes(2026, 8), Mes(2026, 9), Mes(2026, 10), JANEIRO):
            self.salvar_mes_fixo(mes)

        with mock.patch("escala_midia.servico.montar_escala", wraps=servico.montar_escala) as espiao:
            servico.gerar_mes(self.arm, Mes(2026, 11), rng=Random(1))

        historico = espiao.call_args.args[2]
        # Janela de 4 meses antes de novembro: jul, ago, set, out.
        # Janeiro (futuro) não conta.
        domingos = sum(len(m.domingos()) for m in
                       (Mes(2026, 7), Mes(2026, 8), Mes(2026, 9), Mes(2026, 10)))
        self.assertEqual(historico["Pessoa 1"], domingos)

        with mock.patch("escala_midia.servico.montar_escala", wraps=servico.montar_escala) as espiao:
            servico.gerar_mes(self.arm, Mes(2026, 11), rng=Random(1), historico_meses=1)

        self.assertEqual(
            espiao.call_args.args[2]["Pessoa 1"], len(Mes(2026, 10).domingos())
        )

    def test_renomear_nao_perde_historico(self):
        self.salvar_mes_fixo(DEZEMBRO)
        servico.atualizar_pessoa(self.arm, "p1", {
            "nome": "Novo Nome", "funcoes": list(FUNCOES),
            "disponivel_manha": True, "ativo": True,
        })

        with mock.patch("escala_midia.servico.montar_escala", wraps=servico.montar_escala) as espiao:
            servico.gerar_mes(self.arm, JANEIRO, rng=Random(1))

        historico = espiao.call_args.args[2]
        self.assertEqual(historico["Novo Nome"], len(DEZEMBRO.domingos()))
        self.assertNotIn("Pessoa 1", historico)

    def test_ultimo_domingo_do_mes_anterior_entra_como_trabalharam_antes(self):
        self.salvar_mes_fixo(DEZEMBRO, manha="p9")

        with mock.patch("escala_midia.servico.montar_escala", wraps=servico.montar_escala) as espiao:
            servico.gerar_mes(self.arm, JANEIRO, rng=Random(1))

        self.assertEqual(
            espiao.call_args.kwargs["trabalharam_antes"],
            {"Pessoa 9", *(f"Pessoa {i}" for i in range(2, 8))},
        )

    def test_sem_mes_anterior_salvo_nao_ha_penalidade(self):
        with mock.patch("escala_midia.servico.montar_escala", wraps=servico.montar_escala) as espiao:
            servico.gerar_mes(self.arm, JANEIRO, rng=Random(1))

        self.assertEqual(espiao.call_args.kwargs["trabalharam_antes"], set())


class TestTrocaManual(BaseServico):

    def setUp(self):
        super().setUp()
        self.salvar_mes_fixo(DEZEMBRO)   # p1 manhã, p2..p7 noite

    def test_troca_valida(self):
        salva = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "projecao", "p10")

        self.assertEqual(salva.dias[0].noite["projecao"], "p10")
        self.assertEqual(self.arm.carregar_escala(DEZEMBRO).dias[0].noite["projecao"], "p10")
        # Os outros domingos não mudam.
        self.assertEqual(salva.dias[1].noite["projecao"], "p2")

    def test_troca_da_manha(self):
        salva = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", MANHA, "p11")
        self.assertEqual(salva.dias[0].manha, "p11")

    def test_troca_mantem_data_de_geracao(self):
        antes = self.arm.carregar_escala(DEZEMBRO)
        depois = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "live", "p10")
        self.assertEqual(depois.gerada_em, antes.gerada_em)

    def test_trocas_recusadas(self):
        servico.definir_ausencia(self.arm, "p10", "2026-12-06", True)
        servico.atualizar_pessoa(self.arm, "p11", {
            "nome": "Pessoa 11", "funcoes": ["live"],
            "disponivel_manha": False, "ativo": True,
        })
        servico.atualizar_pessoa(self.arm, "p12", {
            "nome": "Pessoa 12", "funcoes": list(FUNCOES),
            "disponivel_manha": True, "ativo": False,
        })

        casos = {
            "p10": "ausência",
            "p11": "habilitado",
            "p12": "inativo",
        }
        for pessoa_id, motivo in casos.items():
            with self.subTest(pessoa=pessoa_id):
                with self.assertRaisesRegex(ValueError, motivo):
                    servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "projecao", pessoa_id)

        self.assertEqual(self.arm.carregar_escala(DEZEMBRO).dias[0].noite["projecao"], "p2")

    def test_erros_de_endereco(self):
        with self.assertRaises(NaoEncontradoError):
            servico.trocar(self.arm, JANEIRO, "2027-01-03", "live", "p10")
        with self.assertRaises(NaoEncontradoError):
            servico.trocar(self.arm, DEZEMBRO, "2026-12-07", "live", "p10")
        with self.assertRaises(NaoEncontradoError):
            servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "live", "nao-existe")
        with self.assertRaises(ValueError):
            servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "bateria", "p10")
        with self.assertRaises(ValueError):
            servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "live", None)

    def test_candidatos(self):
        livres, permutas = servico.candidatos(self.arm, DEZEMBRO, "2026-12-06", "live")

        # p3 ocupa live; p1, p2, p4..p7 estão em outras posições.
        self.assertEqual(
            sorted(p.id for p in livres), sorted(["p3", "p8", "p9", "p10", "p11", "p12"])
        )
        self.assertEqual(
            sorted((p.id, posicao) for p, posicao in permutas),
            sorted([("p1", MANHA), ("p2", "projecao"), ("p4", "mesaDeSom"),
                    ("p5", "mesaDeSomLive"), ("p6", "fotografia"), ("p7", "auxiliar")]),
        )

    def test_candidatos_so_permutas_em_que_os_dois_podem_trocar(self):
        # p2 só faz projeção: não pode vir para live.
        servico.atualizar_pessoa(self.arm, "p2", {
            "nome": "Pessoa 2", "funcoes": ["projecao"],
            "disponivel_manha": False, "ativo": True,
        })
        # p3 (em live) não pode ir para a fotografia.
        servico.atualizar_pessoa(self.arm, "p3", {
            "nome": "Pessoa 3", "funcoes": [f for f in FUNCOES if f != "fotografia"],
            "disponivel_manha": True, "ativo": True,
        })

        _, permutas = servico.candidatos(self.arm, DEZEMBRO, "2026-12-06", "live")
        posicoes = {posicao for _, posicao in permutas}

        self.assertNotIn("projecao", posicoes)
        self.assertNotIn("fotografia", posicoes)
        self.assertIn("mesaDeSom", posicoes)

    def test_troca_de_lugar(self):
        salva = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "projecao", "p3")
        dia = salva.dias[0]

        self.assertEqual((dia.noite["projecao"], dia.noite["live"]), ("p3", "p2"))
        self.assertEqual(len(set(dia.pessoas())), 7)
        self.assertEqual(dia.manha, "p1")
        self.assertEqual(self.arm.carregar_escala(DEZEMBRO).dias[0], dia)

    def test_troca_de_lugar_com_a_manha(self):
        dia = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", MANHA, "p4").dias[0]
        self.assertEqual((dia.manha, dia.noite["mesaDeSom"]), ("p4", "p1"))

    def test_troca_de_lugar_recusada_se_o_ocupante_nao_pode_ir(self):
        servico.atualizar_pessoa(self.arm, "p2", {
            "nome": "Pessoa 2", "funcoes": ["projecao"],
            "disponivel_manha": False, "ativo": True,
        })

        with self.assertRaisesRegex(
            ValueError, "Não dá para trocar de lugar: Pessoa 2 não está habilitado"
        ):
            servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "projecao", "p3")

        dia = self.arm.carregar_escala(DEZEMBRO).dias[0]
        self.assertEqual((dia.noite["projecao"], dia.noite["live"]), ("p2", "p3"))

    def test_escolher_o_proprio_ocupante_nao_altera_nada(self):
        antes = self.arm.carregar_escala(DEZEMBRO)
        depois = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "projecao", "p2")
        self.assertEqual(depois, antes)

    def test_escala_em_nomes(self):
        dias = servico.escala_em_nomes(self.arm, DEZEMBRO)
        self.assertEqual(dias[0].manha, "Pessoa 1")

        with self.assertRaises(NaoEncontradoError):
            servico.escala_em_nomes(self.arm, JANEIRO)


class TestTravas(BaseServico):

    def test_travar_e_destravar(self):
        self.salvar_mes_fixo(DEZEMBRO)

        salva = servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", True)
        self.assertEqual(salva.dias[0].travadas, {"live"})
        servico.travar(self.arm, DEZEMBRO, "2026-12-06", MANHA, True)
        self.assertEqual(
            self.arm.carregar_escala(DEZEMBRO).dias[0].travadas, {"live", MANHA}
        )

        salva = servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", False)
        self.assertEqual(salva.dias[0].travadas, {MANHA})
        self.assertEqual(salva.dias[1].travadas, frozenset())

        with self.assertRaises(ValueError):
            servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", "sim")
        with self.assertRaises(ValueError):
            servico.travar(self.arm, DEZEMBRO, "2026-12-06", "bateria", True)
        with self.assertRaises(NaoEncontradoError):
            servico.travar(self.arm, JANEIRO, "2027-01-03", "live", True)

    def test_trava_fica_na_posicao_apos_troca(self):
        self.salvar_mes_fixo(DEZEMBRO)
        servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", True)

        dia = servico.trocar(self.arm, DEZEMBRO, "2026-12-06", "live", "p10").dias[0]

        self.assertEqual(dia.noite["live"], "p10")
        self.assertEqual(dia.travadas, {"live"})

    def test_gerar_novamente_mantem_posicoes_travadas(self):
        primeira = servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))
        servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", True)
        servico.travar(self.arm, DEZEMBRO, "2026-12-20", MANHA, True)
        live_06 = primeira.dias[0].noite["live"]
        manha_20 = primeira.dias[2].manha

        outras_variaram = False

        for semente in range(2, 22):
            dias = servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(semente)).dias

            self.assertEqual(dias[0].noite["live"], live_06)
            self.assertEqual(dias[2].manha, manha_20)
            self.assertEqual(dias[0].travadas, {"live"})
            self.assertEqual(dias[2].travadas, {MANHA})
            self.assertEqual(dias[1].travadas, frozenset())
            for dia in dias:
                self.assertEqual(len(set(dia.pessoas())), 7)
            if dias[0].manha != primeira.dias[0].manha:
                outras_variaram = True

        self.assertTrue(outras_variaram, "as posições livres deveriam variar")

    def test_domingo_todo_travado_continua_igual(self):
        servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))
        for posicao in (MANHA, *FUNCOES):
            servico.travar(self.arm, DEZEMBRO, "2026-12-13", posicao, True)
        antes = self.arm.carregar_escala(DEZEMBRO).dias[1]

        depois = servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(5)).dias[1]

        self.assertEqual(depois, antes)

    def test_travada_com_ausencia_impede_gerar_sem_alterar_nada(self):
        self.salvar_mes_fixo(DEZEMBRO)
        servico.travar(self.arm, DEZEMBRO, "2026-12-06", "live", True)
        servico.definir_ausencia(self.arm, "p3", "2026-12-06", True)
        antes = self.arm.carregar_escala(DEZEMBRO)

        with self.assertRaisesRegex(EscalaImpossivelError, "Pessoa 3 está travado"):
            servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))

        self.assertEqual(self.arm.carregar_escala(DEZEMBRO), antes)

    def test_travada_com_pessoa_removida_do_cadastro(self):
        self.salvar_mes_fixo(DEZEMBRO)
        dias = self.arm.carregar_escala(DEZEMBRO).dias
        dias[0] = EscalaDia(dias[0].data, dias[0].manha,
                            {**dias[0].noite, "live": "sumiu"}, {"live"})
        self.arm.salvar_escala(DEZEMBRO, dias)

        with self.assertRaisesRegex(EscalaImpossivelError, "não está mais"):
            servico.gerar_mes(self.arm, DEZEMBRO, rng=Random(1))


class TestAlertasEEquilibrio(BaseServico):

    def test_alerta_de_poucas_pessoas_por_posicao(self):
        pessoas = equipe(10)
        for pessoa in pessoas[2:]:
            pessoa.funcoes.discard("mesaDeSom")
        for pessoa in pessoas:
            pessoa.funcoes.discard("auxiliar")

        avisos = servico.alertas(DEZEMBRO, pessoas, None)

        self.assertIn(
            "Mesa de Som: só 2 pessoa(s) habilitada(s); "
            "elas devem repetir em domingos seguidos.",
            avisos,
        )
        self.assertIn("Ninguém ativo está habilitado para Auxiliar.", avisos)

    def test_alertas_de_domingo(self):
        pessoas = equipe(8)
        for pessoa in pessoas[:2]:
            pessoa.indisponibilidade = {date(2026, 12, 20)}

        avisos = servico.alertas(DEZEMBRO, pessoas, None)

        self.assertIn(
            "20/12/2026: só 6 pessoa(s) disponível(is); são necessárias 7.",
            avisos,
        )

    def test_alertas_de_conflito_na_escala_salva(self):
        self.salvar_mes_fixo(DEZEMBRO)
        servico.definir_ausencia(self.arm, "p1", "2026-12-06", True)

        avisos = servico.alertas(
            DEZEMBRO, self.arm.carregar_pessoas(), self.arm.carregar_escala(DEZEMBRO)
        )

        self.assertIn("06/12/2026: Pessoa 1 (Manhã) marcou ausência.", avisos)

    def test_equipe_grande_sem_alertas(self):
        self.assertEqual(servico.alertas(DEZEMBRO, equipe(12), None), [])

    def test_equilibrio(self):
        self.salvar_mes_fixo(Mes(2026, 11))   # 5 domingos
        self.salvar_mes_fixo(DEZEMBRO)        # 4 domingos
        servico.remover_pessoa(self.arm, "p12")

        resultado = servico.equilibrio(self.arm, DEZEMBRO)

        self.assertEqual(resultado["meses_historico"], ["2026-11"])
        por_id = {linha["id"]: linha for linha in resultado["pessoas"]}
        self.assertEqual(
            (por_id["p1"]["historico"], por_id["p1"]["mes"], por_id["p1"]["total"]),
            (5, 4, 9),
        )
        self.assertEqual(por_id["p8"]["total"], 0)
        self.assertNotIn("p12", por_id)        # removida, sem histórico
        self.assertEqual(resultado["pessoas"][0]["total"], 9)


if __name__ == "__main__":
    unittest.main()
