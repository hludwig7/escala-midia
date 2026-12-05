import socket
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from random import Random

from openpyxl import load_workbook

from escala_midia.web.app import CABECALHO_HUB, criar_app, situacao_da_porta


ESCRITA = {CABECALHO_HUB: "1"}


class TestHub(unittest.TestCase):

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._temp.name)
        self.app = criar_app(
            self.pasta, hosts_permitidos={"localhost"}, rng=Random(1)
        )
        self.cliente = self.app.test_client()

    def tearDown(self):
        self._temp.cleanup()

    def pessoas(self) -> list[dict]:
        return self.cliente.get("/api/pessoas").get_json()["pessoas"]

    # -- página e configuração -------------------------------------------

    def test_pagina_e_configuracao(self):
        pagina = self.cliente.get("/")
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(b"Escala de M", pagina.data)
        pagina.close()

        config = self.cliente.get("/api/configuracao").get_json()
        self.assertEqual(config["posicoes"][0], {"id": "manha", "nome": "Manhã"})
        self.assertEqual(config["historico_meses"], 4)

    def test_equipe_inicial_criada(self):
        self.assertEqual(len(self.pessoas()), 19)
        self.assertTrue((self.pasta / "pessoas.json").is_file())

    # -- proteções -------------------------------------------------------

    def test_escrita_sem_cabecalho_e_recusada(self):
        resposta = self.cliente.post("/api/meses/2026-12/gerar")

        self.assertEqual(resposta.status_code, 403)
        self.assertFalse((self.pasta / "escalas").exists())

    def test_host_desconhecido_e_recusado(self):
        resposta = self.cliente.get(
            "/api/pessoas", headers={"Host": "site-malicioso.com"}
        )
        self.assertEqual(resposta.status_code, 403)

    def test_hosts_padrao_usam_a_porta(self):
        app = criar_app(self.pasta, porta=9999)
        cliente = app.test_client()

        self.assertEqual(
            cliente.get("/api/configuracao", base_url="http://127.0.0.1:9999").status_code,
            200,
        )
        self.assertEqual(
            cliente.get("/api/configuracao", base_url="http://127.0.0.1:8000").status_code,
            403,
        )

    # -- pessoas ---------------------------------------------------------

    def test_crud_de_pessoa(self):
        criada = self.cliente.post("/api/pessoas", headers=ESCRITA, json={
            "nome": "Nova Pessoa", "funcoes": ["live"], "disponivel_manha": True,
        })
        self.assertEqual(criada.status_code, 201)
        pessoa_id = criada.get_json()["pessoa"]["id"]

        editada = self.cliente.put(f"/api/pessoas/{pessoa_id}", headers=ESCRITA, json={
            "nome": "Nome Novo", "funcoes": ["fotografia"],
            "disponivel_manha": False, "ativo": True,
        })
        self.assertEqual(editada.get_json()["pessoa"]["funcoes"], ["fotografia"])

        ausencia = self.cliente.put(
            f"/api/pessoas/{pessoa_id}/ausencias/2026-12-06",
            headers=ESCRITA, json={"ausente": True},
        )
        self.assertEqual(ausencia.get_json()["pessoa"]["indisponibilidade"], ["2026-12-06"])

        removida = self.cliente.delete(f"/api/pessoas/{pessoa_id}", headers=ESCRITA)
        self.assertEqual(removida.get_json(), {"resultado": "removida"})
        self.assertNotIn(pessoa_id, {p["id"] for p in self.pessoas()})

    def test_erros_de_pessoa(self):
        sem_json = self.cliente.post("/api/pessoas", headers=ESCRITA, data="x")
        self.assertEqual(sem_json.status_code, 400)
        self.assertIn("JSON", sem_json.get_json()["erro"])

        repetida = self.cliente.post("/api/pessoas", headers=ESCRITA, json={
            "nome": "caio", "funcoes": ["live"], "disponivel_manha": False,
        })
        self.assertEqual(repetida.status_code, 400)
        self.assertIn("nome", repetida.get_json()["erro"])

        inexistente = self.cliente.put("/api/pessoas/xyz", headers=ESCRITA, json={
            "nome": "A", "funcoes": ["live"], "disponivel_manha": False,
        })
        self.assertEqual(inexistente.status_code, 404)

        ausencia_texto = self.cliente.put(
            f"/api/pessoas/{self.pessoas()[0]['id']}/ausencias/2026-12-06",
            headers=ESCRITA, json=["lista"],
        )
        self.assertEqual(ausencia_texto.status_code, 400)

    # -- meses -----------------------------------------------------------

    def test_fluxo_completo_do_mes(self):
        vazio = self.cliente.get("/api/meses/2026-12").get_json()
        self.assertEqual(vazio["titulo"], "Dezembro de 2026")
        self.assertEqual(len(vazio["domingos"]), 4)
        self.assertIsNone(vazio["escala"])

        sem_escala = self.cliente.get("/api/meses/2026-12/excel")
        self.assertEqual(sem_escala.status_code, 404)

        gerado = self.cliente.post("/api/meses/2026-12/gerar", headers=ESCRITA)
        self.assertEqual(gerado.status_code, 200)
        dias = gerado.get_json()["escala"]["dias"]
        self.assertEqual([d["data"] for d in dias], vazio["domingos"])
        self.assertEqual(len(set(dias[0]["posicoes"].values())), 7)

        # Troca manual com um candidato livre.
        opcoes = self.cliente.get(
            "/api/meses/2026-12/dias/2026-12-06/live/candidatos"
        ).get_json()
        self.assertEqual(set(opcoes), {"livres", "permutas"})
        atual = dias[0]["posicoes"]["live"]
        novo = next(c for c in opcoes["livres"] if c["id"] != atual)

        trocado = self.cliente.put(
            "/api/meses/2026-12/dias/2026-12-06/live",
            headers=ESCRITA, json={"pessoa_id": novo["id"]},
        )
        self.assertEqual(trocado.status_code, 200)
        self.assertEqual(
            trocado.get_json()["escala"]["dias"][0]["posicoes"]["live"], novo["id"]
        )

        # Troca inválida: pessoa que só faz Auxiliar não pode ir para Live.
        so_auxiliar = next(
            p for p in self.pessoas() if p["funcoes"] == ["auxiliar"]
        )
        invalido = self.cliente.put(
            "/api/meses/2026-12/dias/2026-12-06/live",
            headers=ESCRITA, json={"pessoa_id": so_auxiliar["id"]},
        )
        self.assertEqual(invalido.status_code, 400)
        self.assertIn("habilitado", invalido.get_json()["erro"])

        excel = self.cliente.get("/api/meses/2026-12/excel")
        self.assertEqual(excel.status_code, 200)
        self.assertIn("escala-midia-2026-12.xlsx", excel.headers["Content-Disposition"])
        planilha = load_workbook(BytesIO(excel.data)).active
        self.assertEqual(planilha.max_row, 5)
        nomes = {p["nome"] for p in self.pessoas()}
        self.assertTrue(all(c.value in nomes for c in planilha[2][1:]))
        excel.close()

        equilibrio = self.cliente.get("/api/meses/2026-12/equilibrio").get_json()
        self.assertEqual(sum(p["mes"] for p in equilibrio["pessoas"]), 4 * 7)

        apagado = self.cliente.delete("/api/meses/2026-12", headers=ESCRITA)
        self.assertEqual(apagado.get_json(), {"removida": True})
        self.assertIsNone(self.cliente.get("/api/meses/2026-12").get_json()["escala"])

    def test_troca_de_lugar_e_travas(self):
        self.cliente.post("/api/meses/2026-12/gerar", headers=ESCRITA)
        base = "/api/meses/2026-12/dias/2026-12-06"

        # Procura uma posição com alguma troca de lugar possível.
        for posicao in ("projecao", "live", "manha", "mesaDeSomLive", "fotografia"):
            permutas = self.cliente.get(f"{base}/{posicao}/candidatos").get_json()["permutas"]
            if permutas:
                break
        self.assertTrue(permutas, "deveria existir ao menos uma troca de lugar")

        dia = self.cliente.get("/api/meses/2026-12").get_json()["escala"]["dias"][0]
        outra = permutas[0]["posicao"]
        self.assertEqual(permutas[0]["posicao_nome"], {
            "manha": "Manhã", "projecao": "Projeção", "live": "Live",
            "mesaDeSom": "Mesa de Som", "mesaDeSomLive": "Mesa de Som Live",
            "fotografia": "Fotografia", "auxiliar": "Auxiliar",
        }[outra])

        resposta = self.cliente.put(
            f"{base}/{posicao}", headers=ESCRITA, json={"pessoa_id": permutas[0]["id"]}
        )
        novo = resposta.get_json()["escala"]["dias"][0]["posicoes"]
        self.assertEqual(novo[posicao], dia["posicoes"][outra])
        self.assertEqual(novo[outra], dia["posicoes"][posicao])

        # Travar, gerar de novo e conferir que a posição foi mantida.
        travado = self.cliente.put(
            f"{base}/{posicao}/trava", headers=ESCRITA, json={"travada": True}
        ).get_json()
        self.assertEqual(travado["escala"]["dias"][0]["travadas"], [posicao])

        regerado = self.cliente.post("/api/meses/2026-12/gerar", headers=ESCRITA).get_json()
        self.assertEqual(regerado["escala"]["dias"][0]["posicoes"][posicao], novo[posicao])
        self.assertEqual(regerado["escala"]["dias"][0]["travadas"], [posicao])

        destravado = self.cliente.put(
            f"{base}/{posicao}/trava", headers=ESCRITA, json={"travada": False}
        ).get_json()
        self.assertEqual(destravado["escala"]["dias"][0]["travadas"], [])

        sem_corpo = self.cliente.put(f"{base}/{posicao}/trava", headers=ESCRITA, json={})
        self.assertEqual(sem_corpo.status_code, 400)

    def test_excluir_pessoa_com_historico_desativa(self):
        dias = self.cliente.post(
            "/api/meses/2026-12/gerar", headers=ESCRITA
        ).get_json()["escala"]["dias"]
        pessoa_id = dias[0]["posicoes"]["manha"]

        resposta = self.cliente.delete(f"/api/pessoas/{pessoa_id}", headers=ESCRITA)

        self.assertEqual(resposta.get_json(), {"resultado": "desativada"})
        pessoa = next(p for p in self.pessoas() if p["id"] == pessoa_id)
        self.assertFalse(pessoa["ativo"])

    def test_escala_impossivel_retorna_422(self):
        for pessoa in self.pessoas():
            self.cliente.put(
                f"/api/pessoas/{pessoa['id']}/ausencias/2026-12-13",
                headers=ESCRITA, json={"ausente": True},
            )

        resposta = self.cliente.post("/api/meses/2026-12/gerar", headers=ESCRITA)

        self.assertEqual(resposta.status_code, 422)
        self.assertIn("13/12/2026", resposta.get_json()["erro"])

    def test_mes_invalido_e_rota_inexistente(self):
        self.assertEqual(self.cliente.get("/api/meses/2026-13").status_code, 400)
        self.assertEqual(self.cliente.get("/api/meses/abc").status_code, 400)

        inexistente = self.cliente.get("/api/nada")
        self.assertEqual(inexistente.status_code, 404)
        self.assertIn("erro", inexistente.get_json())

    def test_arquivo_corrompido_retorna_500_com_mensagem(self):
        (self.pasta / "pessoas.json").write_text("{ruim", encoding="utf-8")

        with self.assertLogs("escala_midia.web.app", level="ERROR"):
            resposta = self.cliente.get("/api/pessoas")

        self.assertEqual(resposta.status_code, 500)
        self.assertIn("pessoas.json", resposta.get_json()["erro"])


class TestSituacaoDaPorta(unittest.TestCase):

    def test_porta_livre_e_ocupada_por_outro_programa(self):
        with socket.socket() as servidor:
            servidor.bind(("127.0.0.1", 0))
            porta = servidor.getsockname()[1]

            # Ninguém escutando ainda.
            self.assertEqual(situacao_da_porta(porta), "livre")

            # Um programa qualquer (não HTTP) escutando na porta.
            servidor.listen()
            self.assertEqual(situacao_da_porta(porta), "ocupada")


if __name__ == "__main__":
    unittest.main()
