# Escala de Mídia — IPB Central

Hub local para montar a escala mensal da equipe de mídia nos domingos de
culto da Igreja Presbiteriana do Brasil (IPB) Central. No navegador você
cadastra a equipe, marca ausências, gera a escala de todos os domingos do mês,
ajusta à mão, confere o equilíbrio entre as pessoas e exporta para Excel ou
para uma folha pronta para o WhatsApp (print ou PDF).

Tudo roda no seu computador: os dados ficam em arquivos na pasta `dados/` e o
hub só aceita conexões da própria máquina.

## Requisitos

- Python 3.10 ou superior
- `openpyxl` e `flask` (em `requirements.txt`)

## Instalação

No terminal, na pasta do projeto:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

No Linux ou macOS, ative com `source .venv/bin/activate`.

## Como usar

**No Windows:** dê dois cliques em `abrir-hub.bat`. Na primeira vez ele cria o
ambiente e instala as dependências sozinho (precisa do Python instalado).
Deixe a janela preta aberta enquanto usar o hub; fechá-la encerra o hub. Se o
hub já estiver aberto, o `.bat` só abre o navegador.

**Pelo terminal:**

```powershell
python hub.py
```

O navegador abre em `http://127.0.0.1:8765/`. Para encerrar, pressione
`Ctrl+C` no terminal. Opções: `--porta 9000` e `--sem-navegador` (também
funcionam no `.bat`).

Na primeira execução, `dados/pessoas.json` é criado com uma equipe de exemplo
de nomes fictícios (`equipe_inicial.py`). Edite, exclua ou adicione as pessoas
reais pela aba **Pessoas**; daí em diante a equipe é mantida pelo hub.

### Abas

- **Escala do mês**: escolha o mês no topo. A tabela mostra todos os domingos.
  - *Ausências do mês*: marque os domingos em que cada pessoa não pode servir.
  - *Gerar escala*: monta e salva a escala do mês. Gerar de novo substitui a
    anterior, após confirmação, mantendo só as posições travadas.
  - Clique em um nome para trocar a pessoa daquela posição. O diálogo mostra:
    - *Colocar outra pessoa*: quem está habilitado, ativo, sem ausência e
      livre naquele domingo;
    - *Trocar de lugar*: quem já está escalado no mesmo domingo e pode trocar
      de posição com a pessoa atual (as duas precisam poder ocupar a nova
      posição).
  - Cadeado: trava a posição. Ao gerar novamente, as posições travadas são
    mantidas e só as demais são sorteadas. A trava fica na posição (se você
    trocar a pessoa, a nova continua travada). Se alguém travado marcar
    ausência ou for desativado, o hub não gera e avisa qual posição destravar
    ou trocar.
  - *Compartilhar*: folha da escala para tirar print ou salvar em PDF
    (`Ctrl+P` também imprime só a folha).
  - *Baixar Excel*: arquivo `.xlsx` do mês.
  - *Alertas*: posições com poucas pessoas, domingos sem gente suficiente e
    conflitos numa escala já salva (ex.: alguém marcou ausência depois).
- **Pessoas**: adicionar, editar e excluir. Excluir alguém que já aparece em
  alguma escala apenas desativa a pessoa, para não perder o histórico.
- **Equilíbrio**: quantas vezes cada pessoa serviu nos meses usados nos pesos
  e no mês selecionado.

## Regras da escala

Cada domingo tem 7 posições, cada uma com uma pessoa diferente: **Manhã** e as
seis funções da noite (**Projeção, Live, Mesa de Som, Mesa de Som Live,
Fotografia, Auxiliar**).

A escolha é aleatória e ponderada: peso `1 / (1 + participações)`, contando os
**4 meses anteriores** ao mês gerado e o que já foi escalado no próprio mês.
Quem serviu no domingo anterior tem o peso reduzido pela metade, inclusive no
primeiro domingo do mês (com base no último domingo do mês anterior, se ele
estiver salvo). Quando uma escolha impede completar o domingo, o algoritmo
tenta outras combinações. Se não houver combinação possível, o hub informa qual
domingo falhou e a escala salva não é alterada.

O número de meses do histórico fica em `HISTORICO_MESES`, em `config.py`.

## Dados

```text
dados/
├── pessoas.json          # equipe, funções, ausências
└── escalas/
    └── AAAA-MM.json      # uma escala por mês
```

As escalas guardam o id de cada pessoa, então renomear alguém não perde o
histórico. A pasta `dados/` tem os nomes da equipe e fica fora do Git
(`.gitignore`), assim como os `.xlsx` exportados: faça backup dela por outro
meio (pendrive, nuvem particular).

## Testes

```powershell
python -m unittest
```

## Estrutura

```text
.
├── abrir-hub.bat            # Abre o hub com dois cliques (Windows)
├── hub.py                   # Atalho: python hub.py
├── requirements.txt
├── escala_midia/
│   ├── config.py            # Pastas, porta e janela do histórico
│   ├── servico.py           # Operações do hub: gerar, trocar, travar, alertas, equilíbrio
│   ├── dominio/
│   │   ├── modelos.py       # Pessoa, EscalaDia, funções
│   │   ├── calendario.py    # Meses e domingos
│   │   └── escalador.py     # Algoritmo de distribuição
│   ├── persistencia/
│   │   ├── armazenamento.py # Leitura e escrita dos arquivos JSON
│   │   └── equipe_inicial.py# Equipe de exemplo (fictícia) para criar pessoas.json
│   ├── exportacao/
│   │   └── planilha.py      # Geração do Excel
│   └── web/
│       ├── app.py           # Servidor Flask (API JSON + página)
│       └── index.html       # Interface (página única, sem dependências externas)
├── dados/                   # Criada na primeira execução
└── tests/
```
