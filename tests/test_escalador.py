import unittest
from collections import Counter
from datetime import date, datetime, timedelta
from random import Random

from escala_midia.dominio.escalador import (
    EscalaImpossivelError,
    _ordem_ponderada,
    candidatos_para,
    montar_escala,
    permutas_para,
    problemas_do_dia,
)
from escala_midia.dominio.modelos import FUNCOES, MANHA, POSICOES, EscalaDia, Pessoa


PRIMEIRO_DOMINGO = date(2026, 1, 4)


def domingos(quantidade: int) -> list[date]:
    return [
        PRIMEIRO_DOMINGO + timedelta(weeks=indice)
        for indice in range(quantidade)
    ]


def equipe_completa(quantidade: int = 10) -> list[Pessoa]:
    """Equipe em que todos podem tudo, inclusive a manhã."""

    return [
        Pessoa(
            id=f"p{indice}",
            nome=f"Pessoa {indice}",
            funcoes=set(FUNCOES),
            disponivel_manha=True,
        )
        for indice in range(1, quantidade + 1)
    ]


def frequencia_primeiro(
    candidatos: list[Pessoa],
    historico: dict[str, int],
    trabalharam_dia_anterior: set[str],
    rodadas: int = 4000,
) -> Counter[str]:
    """Conta quantas vezes cada pessoa sai em primeiro na ordem ponderada."""

    rng = Random(42)
    primeiros: Counter[str] = Counter()

    for _ in range(rodadas):
        ordem = _ordem_ponderada(
            candidatos=candidatos,
            historico=historico,
            usos_atuais=Counter(),
            trabalharam_dia_anterior=trabalharam_dia_anterior,
            rng=rng,
        )
        primeiros[ordem[0].nome] += 1

    return primeiros


class TestRegrasDaEscala(unittest.TestCase):

    def test_cada_domingo_tem_sete_pessoas_distintas(self):
        datas = domingos(20)
        escala = montar_escala(equipe_completa(), datas, rng=Random(1))

        self.assertEqual([dia.data for dia in escala], datas)

        for dia in escala:
            self.assertEqual(set(dia.noite), set(FUNCOES))
            self.assertEqual(len(set(dia.pessoas())), len(POSICOES))

    def test_respeita_funcoes_manha_e_ausencias(self):
        datas = domingos(5)
        pessoas = equipe_completa(9)
        pessoas.append(Pessoa(
            nome="Só Projeção",
            funcoes={"projecao"},
            indisponibilidade={datas[1], datas[3]},
        ))
        por_nome = {pessoa.nome: pessoa for pessoa in pessoas}

        for semente in range(30):
            for dia in montar_escala(pessoas, datas, rng=Random(semente)):
                for posicao in POSICOES:
                    pessoa = por_nome[dia.ocupante(posicao)]
                    self.assertTrue(pessoa.pode_ocupar(posicao, dia.data))

    def test_pessoas_inativas_nao_sao_escaladas(self):
        pessoas = equipe_completa(10)
        pessoas[0].ativo = False
        pessoas[1].ativo = False

        for semente in range(20):
            for dia in montar_escala(pessoas, domingos(4), rng=Random(semente)):
                self.assertNotIn("Pessoa 1", dia.pessoas())
                self.assertNotIn("Pessoa 2", dia.pessoas())

    def test_mesma_semente_gera_mesma_escala(self):
        pessoas = equipe_completa()

        primeira = montar_escala(pessoas, domingos(10), rng=Random(7))
        segunda = montar_escala(pessoas, domingos(10), rng=Random(7))

        self.assertEqual(primeira, segunda)

    def test_backtracking_libera_unica_pessoa_de_uma_funcao(self):
        # "Única Auxiliar" é a única que faz auxiliar, mas também pode
        # servir de manhã. A escala só fecha se ela ficar na noite.
        pessoas = [
            Pessoa(
                nome="Única Auxiliar",
                funcoes={"auxiliar"},
                disponivel_manha=True,
            ),
            Pessoa(nome="Manhã", disponivel_manha=True),
            *[
                Pessoa(nome=f"Noite {funcao}", funcoes={funcao})
                for funcao in FUNCOES
                if funcao != "auxiliar"
            ],
        ]

        for semente in range(30):
            for dia in montar_escala(pessoas, domingos(3), rng=Random(semente)):
                self.assertEqual(dia.manha, "Manhã")
                self.assertEqual(dia.noite["auxiliar"], "Única Auxiliar")


class TestEscalaImpossivel(unittest.TestCase):

    def test_sem_ninguem_para_a_manha(self):
        pessoas = [
            Pessoa(nome=f"P{indice}", funcoes=set(FUNCOES))
            for indice in range(10)
        ]

        with self.assertRaisesRegex(EscalaImpossivelError, "04/01/2026"):
            montar_escala(pessoas, domingos(1), rng=Random(0))

    def test_funcao_sem_candidato_no_domingo(self):
        datas = domingos(5)
        pessoas = equipe_completa(9)
        for pessoa in pessoas:
            pessoa.funcoes.discard("fotografia")
        pessoas.append(Pessoa(
            nome="Fotógrafa",
            funcoes={"fotografia"},
            indisponibilidade={datas[2]},
        ))

        with self.assertRaisesRegex(EscalaImpossivelError, "18/01/2026"):
            montar_escala(pessoas, datas, rng=Random(0))

    def test_pessoas_insuficientes_para_sete_posicoes(self):
        with self.assertRaises(EscalaImpossivelError):
            montar_escala(equipe_completa(6), domingos(1), rng=Random(0))


class TestPesos(unittest.TestCase):

    def test_quem_tem_mais_historico_tem_menos_chance(self):
        # Pesos: A = 1/(1+0) = 1, B = 1/(1+1) = 0.5 -> A em ~2/3 das vezes.
        candidatos = [Pessoa(nome="A"), Pessoa(nome="B")]

        primeiros = frequencia_primeiro(candidatos, {"B": 1}, set())

        self.assertAlmostEqual(primeiros["A"] / primeiros.total(), 2 / 3, delta=0.04)

    def test_quem_trabalhou_no_domingo_anterior_tem_peso_reduzido(self):
        # Sem histórico: A = 1, B = 1 * 0.5 -> A em ~2/3 das vezes.
        candidatos = [Pessoa(nome="A"), Pessoa(nome="B")]

        primeiros = frequencia_primeiro(candidatos, {}, {"B"})

        self.assertAlmostEqual(primeiros["A"] / primeiros.total(), 2 / 3, delta=0.04)

    def test_trabalharam_antes_vale_para_o_primeiro_domingo(self):
        # Duas pessoas para a manhã; "Manhã B" serviu no domingo
        # anterior (outro mês) e deve sair menos no primeiro domingo.
        pessoas = [
            Pessoa(nome="Manhã A", disponivel_manha=True),
            Pessoa(nome="Manhã B", disponivel_manha=True),
            *[Pessoa(nome=f"Noite {f}", funcoes={f}) for f in FUNCOES],
        ]

        escolhas: Counter[str] = Counter()

        for semente in range(2000):
            dia = montar_escala(
                pessoas,
                domingos(1),
                trabalharam_antes={"Manhã B"},
                rng=Random(semente),
            )[0]
            escolhas[dia.manha] += 1

        self.assertAlmostEqual(
            escolhas["Manhã A"] / escolhas.total(), 2 / 3, delta=0.04
        )

    def test_ordem_ponderada_e_uma_permutacao_dos_candidatos(self):
        candidatos = equipe_completa(5)

        ordem = _ordem_ponderada(candidatos, {}, Counter(), set(), Random(3))

        self.assertCountEqual(ordem, candidatos)

    def test_historico_alto_reduz_participacoes_na_escala(self):
        pessoas = equipe_completa(10)
        historico = {"Pessoa 1": 50}

        participacoes: Counter[str] = Counter()

        for semente in range(20):
            for dia in montar_escala(
                pessoas, domingos(4), historico, rng=Random(semente)
            ):
                participacoes.update(dia.pessoas())

        media_outros = sum(participacoes[p.nome] for p in pessoas[1:]) / 9
        self.assertLess(participacoes["Pessoa 1"], media_outros / 2)


class TestValidacaoDeEntrada(unittest.TestCase):

    def test_datas_invalidas(self):
        casos = {
            "vazia": [],
            "texto": "2026-01-04",
            "fora de ordem": [date(2026, 1, 11), date(2026, 1, 4)],
            "repetida": [date(2026, 1, 4), date(2026, 1, 4)],
            "com horário": [datetime(2026, 1, 4, 10, 0)],
            "número": [1, 2],
        }
        for nome, datas in casos.items():
            with self.subTest(caso=nome):
                with self.assertRaises(ValueError):
                    montar_escala(equipe_completa(), datas)

    def test_nomes_duplicados_ignorando_maiusculas(self):
        pessoas = equipe_completa(8)
        pessoas += [Pessoa(nome="Ana"), Pessoa(nome="ANA")]

        with self.assertRaisesRegex(ValueError, "duplicados"):
            montar_escala(pessoas, domingos(1))

    def test_sem_pessoas_ativas(self):
        pessoas = equipe_completa(10)
        for pessoa in pessoas:
            pessoa.ativo = False

        with self.assertRaisesRegex(ValueError, "ativas"):
            montar_escala(pessoas, domingos(1))

    def test_historico_invalido(self):
        with self.assertRaisesRegex(ValueError, "histórico"):
            montar_escala(equipe_completa(), domingos(1), {"Pessoa 1": -1})

    def test_trabalharam_antes_invalido(self):
        with self.assertRaises(ValueError):
            montar_escala(equipe_completa(), domingos(1), trabalharam_antes="Ana")

    def test_pessoa_com_funcao_inexistente(self):
        with self.assertRaisesRegex(ValueError, "Funções inválidas"):
            Pessoa(nome="X", funcoes={"bateria"})

    def test_pessoa_com_ausencia_que_nao_e_data(self):
        for valor in (3, "2026-01-04", datetime(2026, 1, 4)):
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    Pessoa(nome="X", indisponibilidade={valor})


def dia_com_ids(data: date = PRIMEIRO_DOMINGO) -> EscalaDia:
    """Domingo salvo: p1 de manhã, p2..p7 nas funções."""

    return EscalaDia(
        data=data,
        manha="p1",
        noite={funcao: f"p{indice}" for indice, funcao in enumerate(FUNCOES, 2)},
    )


class TestCandidatosEProblemas(unittest.TestCase):

    def test_candidatos_excluem_quem_esta_em_outra_posicao(self):
        pessoas = equipe_completa(10)
        dia = dia_com_ids()

        ids = {p.id for p in candidatos_para("projecao", dia, pessoas)}

        # p2 é o ocupante atual de projeção; p8..p10 estão livres.
        self.assertEqual(ids, {"p2", "p8", "p9", "p10"})

    def test_candidatos_respeitam_ausencia_funcao_e_inativos(self):
        pessoas = equipe_completa(10)
        pessoas[7].indisponibilidade = {PRIMEIRO_DOMINGO}   # p8
        pessoas[8].funcoes = {"live"}                        # p9
        pessoas[9].ativo = False                             # p10

        ids = {p.id for p in candidatos_para("projecao", dia_com_ids(), pessoas)}

        self.assertEqual(ids, {"p2"})

    def test_candidatos_posicao_invalida(self):
        with self.assertRaises(ValueError):
            candidatos_para("bateria", dia_com_ids(), equipe_completa())

    def test_dia_sem_problemas(self):
        pessoas = {p.id: p for p in equipe_completa(10)}

        self.assertEqual(problemas_do_dia(dia_com_ids(), pessoas), [])

    def test_problemas_apos_mudancas_na_equipe(self):
        pessoas = {p.id: p for p in equipe_completa(10)}
        pessoas["p1"].indisponibilidade = {PRIMEIRO_DOMINGO}
        pessoas["p2"].ativo = False
        pessoas["p3"].funcoes = set()
        del pessoas["p4"]

        problemas = " | ".join(problemas_do_dia(dia_com_ids(), pessoas))

        self.assertIn("Pessoa 1 (Manhã) marcou ausência", problemas)
        self.assertIn("Pessoa 2 (Projeção) está inativo(a)", problemas)
        self.assertIn("Pessoa 3 não está habilitado(a) para Live", problemas)
        self.assertIn("Mesa de Som está com uma pessoa não cadastrada", problemas)

    def test_pessoa_repetida_no_dia(self):
        pessoas = {p.id: p for p in equipe_completa(10)}
        dia = dia_com_ids()
        dia.noite["live"] = dia.manha

        self.assertTrue(any(
            "mais de uma posição" in problema
            for problema in problemas_do_dia(dia, pessoas)
        ))

    def test_ocupante(self):
        dia = dia_com_ids()
        self.assertEqual(dia.ocupante(MANHA), "p1")
        self.assertEqual(dia.ocupante("projecao"), "p2")


class TestPosicoesFixas(unittest.TestCase):

    def test_fixas_sao_mantidas_e_marcadas_como_travadas(self):
        datas = domingos(3)
        fixas = {
            datas[0]: {MANHA: "Pessoa 1", "live": "Pessoa 2"},
            datas[2]: {"auxiliar": "Pessoa 3"},
        }

        for semente in range(30):
            escala = montar_escala(
                equipe_completa(), datas, fixas=fixas, rng=Random(semente)
            )

            self.assertEqual(escala[0].manha, "Pessoa 1")
            self.assertEqual(escala[0].noite["live"], "Pessoa 2")
            self.assertEqual(escala[2].noite["auxiliar"], "Pessoa 3")
            self.assertEqual(escala[0].travadas, {MANHA, "live"})
            self.assertEqual(escala[1].travadas, frozenset())
            self.assertEqual(escala[2].travadas, {"auxiliar"})
            for dia in escala:
                self.assertEqual(len(set(dia.pessoas())), 7)
                self.assertEqual(list(dia.noite), list(FUNCOES))

    def test_domingo_todo_fixo(self):
        datas = domingos(1)
        nomes = [f"Pessoa {i}" for i in range(1, 8)]
        fixas = {datas[0]: dict(zip(POSICOES, nomes))}

        dia = montar_escala(equipe_completa(), datas, fixas=fixas, rng=Random(0))[0]

        self.assertEqual(dia.pessoas(), nomes)
        self.assertEqual(dia.travadas, set(POSICOES))

    def test_fixas_contam_para_o_peso_dos_proximos_domingos(self):
        # Só 2 pessoas fazem manhã; A está fixa no 1º domingo. No 2º,
        # B deve ser preferida (A tem mais usos e trabalhou no anterior).
        pessoas = [
            Pessoa(nome="A", disponivel_manha=True),
            Pessoa(nome="B", disponivel_manha=True),
            *[Pessoa(nome=f"N{f}", funcoes={f}) for f in FUNCOES],
        ]
        datas = domingos(2)
        segundo: Counter[str] = Counter()

        for semente in range(1000):
            escala = montar_escala(
                pessoas, datas, fixas={datas[0]: {MANHA: "A"}}, rng=Random(semente)
            )
            segundo[escala[1].manha] += 1

        # Pesos no 2º domingo: A = 1/2 * 0.5 = 0.25; B = 1 -> B em ~80%.
        self.assertAlmostEqual(segundo["B"] / segundo.total(), 0.8, delta=0.05)

    def test_fixa_invalida(self):
        datas = domingos(2)
        pessoas = equipe_completa()
        pessoas[0].indisponibilidade = {datas[0]}
        pessoas[1].ativo = False
        pessoas[2].funcoes = {"live"}

        casos = {
            "ausente": ({datas[0]: {"live": "Pessoa 1"}}, EscalaImpossivelError),
            "inativa": ({datas[0]: {"live": "Pessoa 2"}}, EscalaImpossivelError),
            "sem função": ({datas[0]: {"projecao": "Pessoa 3"}}, EscalaImpossivelError),
            "inexistente": ({datas[0]: {"live": "Ninguém"}}, EscalaImpossivelError),
            "duas posições": ({datas[0]: {"live": "Pessoa 4", MANHA: "Pessoa 4"}},
                              EscalaImpossivelError),
            "data fora": ({date(2030, 1, 6): {"live": "Pessoa 4"}}, ValueError),
            "posição inválida": ({datas[0]: {"bateria": "Pessoa 4"}}, ValueError),
        }
        for nome, (fixas, erro) in casos.items():
            with self.subTest(caso=nome):
                with self.assertRaises(erro):
                    montar_escala(pessoas, datas, fixas=fixas, rng=Random(0))

    def test_fixas_que_impedem_completar_o_domingo(self):
        # A única pessoa de auxiliar está fixa na manhã.
        pessoas = [
            Pessoa(nome="Única Auxiliar", funcoes={"auxiliar"}, disponivel_manha=True),
            *[Pessoa(nome=f"N{f}", funcoes={f}) for f in FUNCOES if f != "auxiliar"],
        ]
        datas = domingos(1)

        with self.assertRaises(EscalaImpossivelError):
            montar_escala(
                pessoas, datas, fixas={datas[0]: {MANHA: "Única Auxiliar"}},
                rng=Random(0),
            )

    def test_travadas_invalidas_no_modelo(self):
        with self.assertRaises(ValueError):
            EscalaDia(PRIMEIRO_DOMINGO, "a", {}, frozenset({"bateria"}))


class TestPermutas(unittest.TestCase):

    def test_todos_podem_tudo(self):
        pessoas = equipe_completa(10)

        permutas = permutas_para("live", dia_com_ids(), pessoas)

        # Ocupante de live é p3; todos os outros 6 escalados podem trocar.
        self.assertEqual(
            sorted((p.id, posicao) for p, posicao in permutas),
            sorted([("p1", MANHA), ("p2", "projecao"), ("p4", "mesaDeSom"),
                    ("p5", "mesaDeSomLive"), ("p6", "fotografia"), ("p7", "auxiliar")]),
        )

    def test_exige_que_os_dois_possam_trocar(self):
        pessoas = equipe_completa(10)
        pessoas[1].funcoes = {"projecao"}                 # p2 não faz live
        pessoas[2].disponivel_manha = False               # p3 não faz manhã
        pessoas[3].indisponibilidade = {PRIMEIRO_DOMINGO}  # p4 ausente

        posicoes = {posicao for _, posicao in permutas_para("live", dia_com_ids(), pessoas)}

        self.assertNotIn("projecao", posicoes)
        self.assertNotIn(MANHA, posicoes)
        self.assertNotIn("mesaDeSom", posicoes)
        self.assertIn("fotografia", posicoes)

    def test_ocupante_desconhecido_nao_tem_permutas(self):
        dia = dia_com_ids()
        dia.noite["live"] = "sumiu"
        self.assertEqual(permutas_para("live", dia, equipe_completa()), [])

    def test_posicao_invalida(self):
        with self.assertRaises(ValueError):
            permutas_para("bateria", dia_com_ids(), equipe_completa())

    def test_com_ocupante_e_posicao_de(self):
        dia = dia_com_ids()
        novo = dia.com_ocupante("live", "p9")

        self.assertEqual(novo.noite["live"], "p9")
        self.assertEqual(dia.noite["live"], "p3")   # original intacto
        self.assertEqual(dia.posicao_de("p3"), "live")
        self.assertEqual(dia.posicao_de("p1"), MANHA)
        self.assertIsNone(dia.posicao_de("p9"))


if __name__ == "__main__":
    unittest.main()
