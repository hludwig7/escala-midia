"""
Hub da Escala de Mídia: servidor local + página única (index.html, nesta pasta).

Uso:
    python hub.py                 # (na raiz do projeto) abre o navegador
    python hub.py --sem-navegador
    python hub.py --porta 9000
"""

import argparse
import json
import logging
import socket
import sys
import threading
import urllib.request
import webbrowser
from io import BytesIO
from pathlib import Path
from random import Random
from typing import Any, Callable

from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

from escala_midia import servico
from escala_midia.persistencia.armazenamento import (
    Armazenamento,
    DadosInvalidosError,
    EscalaSalva,
    pessoa_para_dict,
)
from escala_midia.dominio.calendario import Mes
from escala_midia.config import HISTORICO_MESES, HOST, PASTA_DADOS, PASTA_WEB, PORTA
from escala_midia.dominio.escalador import EscalaImpossivelError
from escala_midia.dominio.modelos import FUNCOES, NOMES_POSICOES, POSICOES
from escala_midia.exportacao.planilha import gerar_excel


logger = logging.getLogger(__name__)

# Cabeçalho exigido em toda requisição que altera dados. Um site
# externo aberto no navegador não consegue enviá-lo sem permissão
# (CORS), o que impede que ele altere a escala por trás.
CABECALHO_HUB = "X-Escala-Hub"

METODOS_DE_ESCRITA = {"POST", "PUT", "PATCH", "DELETE"}

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _escala_para_json(salva: EscalaSalva | None) -> dict[str, Any] | None:
    if salva is None:
        return None

    return {
        "gerada_em": salva.gerada_em,
        "atualizada_em": salva.atualizada_em,
        "dias": [
            {
                "data": dia.data.isoformat(),
                "posicoes": {
                    posicao: dia.ocupante(posicao) for posicao in POSICOES
                },
                "travadas": [p for p in POSICOES if p in dia.travadas],
            }
            for dia in salva.dias
        ],
    }


def criar_app(
    pasta_dados: Path = PASTA_DADOS,
    *,
    porta: int = PORTA,
    hosts_permitidos: set[str] | None = None,
    rng: Random | None = None,
    historico_meses: int = HISTORICO_MESES,
) -> Flask:

    app = Flask(__name__, static_folder=None)
    app.json.ensure_ascii = False

    arm = Armazenamento(pasta_dados)

    if arm.inicializar():
        logger.info("Equipe inicial criada em %s", arm.arquivo_pessoas)

    # Evita que duas requisições simultâneas leiam e gravem os mesmos
    # arquivos ao mesmo tempo (ex.: dois cliques rápidos).
    trava = threading.Lock()

    hosts = hosts_permitidos or {f"127.0.0.1:{porta}", f"localhost:{porta}"}

    # -- proteções ----------------------------------------------------------

    @app.before_request
    def verificar_origem() -> tuple[Response, int] | None:
        # Bloqueia DNS rebinding: só aceita o endereço local do hub.
        if request.host not in hosts:
            return jsonify(erro="Endereço não permitido."), 403

        if (
            request.method in METODOS_DE_ESCRITA
            and request.headers.get(CABECALHO_HUB) != "1"
        ):
            return jsonify(erro="Requisição recusada."), 403

        return None

    # -- erros --------------------------------------------------------------

    @app.errorhandler(DadosInvalidosError)
    def dados_invalidos(erro: DadosInvalidosError):
        logger.error("Dados inválidos: %s", erro)
        return jsonify(erro=str(erro)), 500

    @app.errorhandler(ValueError)
    def entrada_invalida(erro: ValueError):
        return jsonify(erro=str(erro)), 400

    @app.errorhandler(servico.NaoEncontradoError)
    def nao_encontrado(erro: servico.NaoEncontradoError):
        return jsonify(erro=str(erro)), 404

    @app.errorhandler(EscalaImpossivelError)
    def escala_impossivel(erro: EscalaImpossivelError):
        return jsonify(erro=str(erro)), 422

    @app.errorhandler(HTTPException)
    def erro_http(erro: HTTPException):
        return jsonify(erro=erro.description), erro.code

    @app.errorhandler(Exception)
    def erro_inesperado(erro: Exception):
        logger.exception("Erro inesperado")
        return jsonify(erro="Erro interno no hub. Veja o terminal."), 500

    # -- utilitários ----------------------------------------------------------

    def corpo_json() -> Any:
        dados = request.get_json(silent=True)

        if dados is None:
            raise ValueError("Envie os dados em JSON.")

        return dados

    def resumo_mes(mes: Mes) -> dict[str, Any]:
        pessoas = arm.carregar_pessoas()
        salva = arm.carregar_escala(mes)

        return {
            "mes": str(mes),
            "titulo": mes.titulo,
            "domingos": [domingo.isoformat() for domingo in mes.domingos()],
            "escala": _escala_para_json(salva),
            "alertas": servico.alertas(mes, pessoas, salva),
        }

    def com_trava(funcao: Callable[[], Any]) -> Any:
        with trava:
            return funcao()

    # -- página -------------------------------------------------------------

    @app.get("/")
    def pagina():
        resposta = send_from_directory(PASTA_WEB, "index.html")
        resposta.headers["Cache-Control"] = "no-store"
        return resposta

    @app.get("/api/configuracao")
    def configuracao():
        return jsonify(
            posicoes=[
                {"id": posicao, "nome": NOMES_POSICOES[posicao]}
                for posicao in POSICOES
            ],
            funcoes=list(FUNCOES),
            historico_meses=historico_meses,
        )

    # -- pessoas ------------------------------------------------------------

    @app.get("/api/pessoas")
    def listar_pessoas():
        return jsonify(pessoas=[
            pessoa_para_dict(p) for p in servico.listar_pessoas(arm)
        ])

    @app.post("/api/pessoas")
    def criar_pessoa():
        dados = corpo_json()
        pessoa = com_trava(lambda: servico.criar_pessoa(arm, dados))
        return jsonify(pessoa=pessoa_para_dict(pessoa)), 201

    @app.put("/api/pessoas/<pessoa_id>")
    def atualizar_pessoa(pessoa_id: str):
        dados = corpo_json()
        pessoa = com_trava(
            lambda: servico.atualizar_pessoa(arm, pessoa_id, dados)
        )
        return jsonify(pessoa=pessoa_para_dict(pessoa))

    @app.delete("/api/pessoas/<pessoa_id>")
    def remover_pessoa(pessoa_id: str):
        resultado = com_trava(lambda: servico.remover_pessoa(arm, pessoa_id))
        return jsonify(resultado=resultado)

    @app.put("/api/pessoas/<pessoa_id>/ausencias/<data>")
    def definir_ausencia(pessoa_id: str, data: str):
        dados = corpo_json()

        if not isinstance(dados, dict):
            raise ValueError("Envie os dados em JSON.")

        pessoa = com_trava(lambda: servico.definir_ausencia(
            arm, pessoa_id, data, dados.get("ausente")
        ))
        return jsonify(pessoa=pessoa_para_dict(pessoa))

    # -- meses --------------------------------------------------------------

    @app.get("/api/meses/<texto_mes>")
    def ver_mes(texto_mes: str):
        return jsonify(resumo_mes(Mes.de_texto(texto_mes)))

    @app.post("/api/meses/<texto_mes>/gerar")
    def gerar_mes(texto_mes: str):
        mes = Mes.de_texto(texto_mes)

        def gerar():
            servico.gerar_mes(
                arm, mes, rng=rng, historico_meses=historico_meses
            )
            return resumo_mes(mes)

        return jsonify(com_trava(gerar))

    @app.delete("/api/meses/<texto_mes>")
    def apagar_mes(texto_mes: str):
        mes = Mes.de_texto(texto_mes)
        removida = com_trava(lambda: arm.remover_escala(mes))
        return jsonify(removida=removida)

    @app.put("/api/meses/<texto_mes>/dias/<data>/<posicao>")
    def trocar(texto_mes: str, data: str, posicao: str):
        mes = Mes.de_texto(texto_mes)
        dados = corpo_json()

        if not isinstance(dados, dict):
            raise ValueError("Envie os dados em JSON.")

        def aplicar():
            servico.trocar(arm, mes, data, posicao, dados.get("pessoa_id"))
            return resumo_mes(mes)

        return jsonify(com_trava(aplicar))

    @app.put("/api/meses/<texto_mes>/dias/<data>/<posicao>/trava")
    def travar(texto_mes: str, data: str, posicao: str):
        mes = Mes.de_texto(texto_mes)
        dados = corpo_json()

        if not isinstance(dados, dict):
            raise ValueError("Envie os dados em JSON.")

        def aplicar():
            servico.travar(arm, mes, data, posicao, dados.get("travada"))
            return resumo_mes(mes)

        return jsonify(com_trava(aplicar))

    @app.get("/api/meses/<texto_mes>/dias/<data>/<posicao>/candidatos")
    def candidatos(texto_mes: str, data: str, posicao: str):
        livres, permutas = servico.candidatos(
            arm, Mes.de_texto(texto_mes), data, posicao
        )
        return jsonify(
            livres=[{"id": p.id, "nome": p.nome} for p in livres],
            permutas=[
                {
                    "id": pessoa.id,
                    "nome": pessoa.nome,
                    "posicao": outra,
                    "posicao_nome": NOMES_POSICOES[outra],
                }
                for pessoa, outra in permutas
            ],
        )

    @app.get("/api/meses/<texto_mes>/equilibrio")
    def equilibrio(texto_mes: str):
        return jsonify(servico.equilibrio(
            arm, Mes.de_texto(texto_mes), historico_meses=historico_meses
        ))

    @app.get("/api/meses/<texto_mes>/excel")
    def baixar_excel(texto_mes: str):
        mes = Mes.de_texto(texto_mes)
        conteudo = gerar_excel(mes, servico.escala_em_nomes(arm, mes))

        return send_file(
            BytesIO(conteudo),
            mimetype=TIPO_XLSX,
            as_attachment=True,
            download_name=f"escala-midia-{mes}.xlsx",
        )

    return app


def situacao_da_porta(porta: int) -> str:
    """
    'livre', 'hub' (este hub já está rodando nela) ou 'ocupada'
    (outro programa está usando a porta).
    """

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conexao:
        conexao.settimeout(0.5)
        if conexao.connect_ex((HOST, porta)) != 0:
            return "livre"

    try:
        with urllib.request.urlopen(
            f"http://{HOST}:{porta}/api/configuracao", timeout=2
        ) as resposta:
            dados = json.load(resposta)
    except (OSError, ValueError):
        return "ocupada"

    return "hub" if isinstance(dados, dict) and "posicoes" in dados else "ocupada"


def main() -> None:
    parser = argparse.ArgumentParser(description="Hub da Escala de Mídia")
    parser.add_argument("--porta", type=int, default=PORTA)
    parser.add_argument(
        "--sem-navegador",
        action="store_true",
        help="não abre o navegador automaticamente",
    )
    argumentos = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    endereco = f"http://{HOST}:{argumentos.porta}/"
    situacao = situacao_da_porta(argumentos.porta)

    if situacao == "hub":
        print(f"O hub já está aberto em {endereco}")
        if not argumentos.sem_navegador:
            webbrowser.open(endereco)
        return

    if situacao == "ocupada":
        print(
            f"A porta {argumentos.porta} está sendo usada por outro programa. "
            "Use outra porta, por exemplo: python hub.py --porta 8766"
        )
        sys.exit(1)

    app = criar_app(porta=argumentos.porta)

    print(f"Hub da Escala de Mídia em {endereco}")
    print("Para encerrar, pressione Ctrl+C.")

    if not argumentos.sem_navegador:
        threading.Timer(1.0, webbrowser.open, args=(endereco,)).start()

    app.run(host=HOST, port=argumentos.porta, debug=False)


if __name__ == "__main__":
    main()
