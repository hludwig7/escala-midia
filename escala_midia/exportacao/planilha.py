
from io import BytesIO
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from escala_midia.dominio.calendario import Mes
from escala_midia.dominio.modelos import FUNCOES, NOMES_POSICOES, POSICOES, EscalaDia


COLUNAS_EXCEL = ["Data", *[NOMES_POSICOES[posicao] for posicao in POSICOES]]

FORMATO_DATA = "DD/MM/YYYY"


def gerar_excel(mes: Mes, escala: Sequence[EscalaDia]) -> bytes:
    """
    Gera o .xlsx da escala do mês e devolve o conteúdo do arquivo.

    `escala` deve identificar as pessoas pelo nome.
    """

    if not escala:
        raise ValueError("A escala está vazia.")

    for item in escala:
        if set(item.noite) != set(FUNCOES):
            raise ValueError(
                f"{item.data.isoformat()}: existem funções ausentes ou inválidas."
            )

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = mes.titulo.replace(" de ", " ")

    worksheet.append(COLUNAS_EXCEL)

    for item in escala:
        worksheet.append([
            item.data,
            *[item.ocupante(posicao) for posicao in POSICOES],
        ])

    # Cabeçalho.
    for celula in worksheet[1]:
        celula.fill = PatternFill(fill_type="solid", fgColor="1F4E78")
        celula.font = Font(bold=True, color="FFFFFF")
        celula.alignment = Alignment(horizontal="center", vertical="center")

    worksheet.row_dimensions[1].height = 25
    worksheet.freeze_panes = "A2"
    worksheet.sheet_view.showGridLines = False

    for linha in worksheet.iter_rows(min_row=2):
        for celula in linha:
            celula.alignment = Alignment(horizontal="center", vertical="center")

        linha[0].number_format = FORMATO_DATA

    # Largura das colunas pelo maior texto (datas ocupam 10 caracteres).
    maior_conteudo = [10] + [
        max(len(item.ocupante(posicao)) for item in escala)
        for posicao in POSICOES
    ]

    for indice, (nome_coluna, conteudo) in enumerate(
        zip(COLUNAS_EXCEL, maior_conteudo), start=1
    ):
        worksheet.column_dimensions[get_column_letter(indice)].width = min(
            max(len(nome_coluna), conteudo) + 3, 32
        )

    tabela = Table(displayName="TabelaEscala", ref=worksheet.dimensions)
    tabela.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    worksheet.add_table(tabela)

    saida = BytesIO()
    workbook.save(saida)
    workbook.close()

    return saida.getvalue()
