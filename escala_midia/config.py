
from pathlib import Path


DIRETORIO_PACOTE = Path(__file__).resolve().parent

# Raiz do projeto (pasta acima do pacote escala_midia).
DIRETORIO_PROJETO = DIRETORIO_PACOTE.parent

# Pessoas (pessoas.json) e escalas mensais (escalas/AAAA-MM.json).
PASTA_DADOS = DIRETORIO_PROJETO / "dados"

# Página única do hub (index.html).
PASTA_WEB = DIRETORIO_PACOTE / "web"

# Quantos meses anteriores ao mês gerado entram no cálculo dos pesos.
HISTORICO_MESES = 4

# O hub só aceita conexões deste computador.
HOST = "127.0.0.1"
PORTA = 8765
