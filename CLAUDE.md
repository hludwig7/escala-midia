# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Visão geral

Hub local (Flask + uma página HTML) que monta a escala mensal da equipe de mídia da IPB Central para os domingos de culto. Código, identificadores, mensagens e README estão em português — mantenha esse padrão.

## Comandos

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt   # openpyxl, flask

python hub.py                               # abre http://127.0.0.1:8765
python hub.py --sem-navegador --porta 8799
abrir-hub.bat                               # usuário final: cria .venv/instala na 1ª vez

python -m unittest                                             # todos os testes
python -m unittest tests.test_servico                          # um arquivo
python -m unittest tests.test_servico.TestTravas               # uma classe
```

Requer Python 3.10+. Rode tudo da raiz do projeto (imports absolutos `escala_midia.…`). Sem lint/build configurados (`pyflakes` está só no `.venv`). Testes usam só `unittest`; algoritmo com `Random(semente)`, armazenamento com `TemporaryDirectory`, API com `criar_app(pasta, hosts_permitidos={"localhost"}, rng=Random(1)).test_client()`.

**Nunca rode o hub na pasta real para testar**: ele cria `dados/` com a equipe inicial e as escalas geradas entram no histórico dos pesos. Para teste manual/E2E, copie `abrir-hub.bat`, `hub.py`, `requirements.txt` e `escala_midia/` para uma pasta temporária e rode de lá.

`abrir-hub.bat` precisa ficar em **CRLF e só ASCII** (o cmd quebra com LF e acentos). Ele repassa argumentos (`%*`) para `hub.py`. Ao testá-lo a partir do Git Bash, chame pelo PowerShell (`& "C:\...\abrir-hub.bat"`); `cmd //c` não herda a pasta.

## Arquitetura

`hub.py` (raiz) só chama `escala_midia.web.app.main`. Camadas do pacote `escala_midia/` (cada uma só usa as de baixo):

- **`web/index.html`** — página única, CSS/JS puros, sem CDN. Monta o DOM com o helper `el()` (texto vira nó de texto; nunca `innerHTML` com dados). Toda chamada passa por `api()`, que envia `X-Escala-Hub: 1` em escritas.
- **`web/app.py`** — `criar_app()` (factory Flask): rotas JSON finas que delegam para `servico`. Exceções → HTTP: `ValueError` 400, `NaoEncontradoError` 404, `EscalaImpossivelError` 422, `DadosInvalidosError` 500. Um `threading.Lock` envolve rotas que gravam. `before_request` recusa Host fora de `127.0.0.1:<porta>`/`localhost:<porta>` (DNS rebinding) e escritas sem o cabeçalho (CSRF). `main()` usa `situacao_da_porta` para não subir um segundo hub (só abre o navegador).
- **`servico.py`** — operações: CRUD de pessoas, ausências, `gerar_mes`, `trocar`, `travar`, `candidatos`, `alertas`, `equilibrio`. **É aqui que ids ↔ nomes são convertidos.**
- **`dominio/`** — `modelos.py` (`Pessoa`, `EscalaDia`, `FUNCOES`, `POSICOES`, `NOMES_POSICOES`), `calendario.py` (`Mes`: domingos, anteriores, `AAAA-MM`, anos 2000–2100), `escalador.py` (algoritmo com **nomes**; `candidatos_para`/`permutas_para`/`problemas_do_dia` com dias **salvos, por id**).
- **`persistencia/armazenamento.py`** — JSON em `dados/pessoas.json` e `dados/escalas/AAAA-MM.json` (na raiz do projeto, `config.PASTA_DADOS`); escrita atômica. Escalas salvas guardam **ids** e `travadas` por dia (campo opcional: arquivos antigos sem ele continuam válidos).
- **`exportacao/planilha.py`** — `gerar_excel` → bytes.

`EscalaDia` é o mesmo tipo para nomes e ids; `traduzir_escala(dias, mapa)` converte e preserva `travadas`. Confundir os dois é o erro mais fácil de cometer aqui.

### Algoritmo (`escalador.montar_escala`)

- 7 posições distintas por domingo: `manha` + 6 `FUNCOES`. Elegibilidade única em `Pessoa.pode_ocupar(posicao, data)` (ativo, sem ausência na data, habilitado).
- Peso `1 / (1 + historico[nome] + usos_no_mes[nome])`, × `FATOR_PESO_DIA_SEGUINTE` (0.5) se serviu no domingo anterior — penalidade suave, não proibição.
- `_ordem_ponderada` sorteia uma **permutação completa** (sem reposição), usada como ordem de tentativas do backtracking; `_buscar_atribuicoes_noturnas` preenche primeiro a função com menos candidatos (MRV). Domingos resolvidos de forma gulosa, um por vez.
- `fixas={data: {posicao: nome}}`: posições travadas entram prontas, contam nos usos/penalidade e saem marcadas em `EscalaDia.travadas`. Fixa inelegível (ausência, inativa, sem função) → `EscalaImpossivelError` — a geração nunca "pula" uma trava.

### Regras de negócio no `servico`

- **Histórico**: participações (por id → nome atual) dos `HISTORICO_MESES` (4) meses **anteriores**; o próprio mês e meses futuros não contam. Gerar de novo substitui o arquivo do mês, mantendo as posições travadas da versão atual.
- `trabalharam_antes` = pessoas do último domingo do mês anterior salvo (penalidade atravessa meses).
- **Troca manual** (`trocar`): se a pessoa escolhida já está em outra posição no mesmo domingo, as duas **trocam de lugar** (ambas precisam passar em `motivo_impedimento`). Travas ficam presas à **posição**, não à pessoa.
- Excluir pessoa que aparece em alguma escala só a desativa (`ativo: false`).

## Pontos de atenção

- **Privacidade**: o dono não quer nomes reais da equipe no GitHub. `dados/` e `*.xlsx` estão no `.gitignore`. A equipe real existe só em `dados/pessoas.json`. `persistencia/equipe_inicial.py` tem nomes **fictícios**, mas com a mesma composição de funções e manhã da equipe real, da qual os testes dependem (ex.: 19 pessoas). Testes devem escolher pessoas por função, não por nome. Antes de commitar, confira que nenhum nome real entrou.

- **Adicionar/renomear função**: `FUNCOES` e `NOMES_POSICOES` em `modelos.py`. Escalas salvas sem a nova função passam a falhar na leitura (`_dia_de_dict` exige exatamente `FUNCOES`) — precisaria de migração dos JSON.
- Escalas salvas podem ficar inconsistentes (ausência marcada depois, pessoa desativada); isso não é erro: aparece em `alertas` e como célula vermelha na interface. Só bloqueia a geração se a posição inconsistente estiver travada.
- Ausências só podem ser domingos (`definir_ausencia` valida). Datas sempre `date` puro, nunca `datetime` (`Pessoa` rejeita).
- Flask ordena chaves JSON; a interface usa a ordem de `/api/configuracao`, não a ordem das chaves.
- Diálogos `<dialog>` modais tornam o resto da página inerte: em testes E2E, feche o diálogo antes de interagir com a tabela.
