"""
Abre o Hub da Escala de Mídia.

    python hub.py                  # abre o navegador em http://127.0.0.1:8765
    python hub.py --sem-navegador
    python hub.py --porta 9000

No Windows, também dá para abrir com dois cliques em abrir-hub.bat.
"""

from escala_midia.web.app import main


if __name__ == "__main__":
    main()
