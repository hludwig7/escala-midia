"""
Equipe de exemplo usada para criar dados/pessoas.json na primeira execução.

Os nomes são fictícios: a equipe real fica só em dados/pessoas.json, que
não vai para o Git. Depois de criado, o arquivo é mantido pelo hub; editar
esta lista não altera um pessoas.json que já existe.
"""

EQUIPE_INICIAL = (
    ("Ana", {"mesaDeSom"}, False),
    ("Bento", {"mesaDeSom"}, True),
    ("Caio", {"mesaDeSom", "projecao", "live"}, True),
    ("Diana", {"projecao", "live"}, False),
    ("Elias", {"projecao", "live"}, False),
    ("Fábio", {"projecao", "live"}, True),
    ("Helena", {"projecao", "live"}, True),
    ("Igor", {"projecao", "live"}, True),
    ("Júlia", {"live", "mesaDeSomLive"}, True),
    ("Lucas", {"live", "mesaDeSomLive"}, False),
    ("Marta", {"live", "mesaDeSomLive"}, True),
    ("Nina", {"auxiliar"}, False),
    ("Otávio", {"auxiliar"}, False),
    ("Paulo", {"projecao", "live"}, False),
    ("Rafael", {"projecao", "live", "fotografia"}, True),
    ("Sofia", {"fotografia"}, True),
    ("Tiago", {"fotografia"}, False),
    ("Vera", {"fotografia"}, False),
    ("Yara", {"fotografia"}, False),
)
