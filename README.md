# Hackathon IA PUCPR 2026 · Repositório inicial

Ponto de partida da sua equipe. O Gemini já está ligado: cada chamada sai **com a sua conta Google**
(sem chave de API) e com o rótulo `participante`, que a organização usa para acompanhar o consumo
de créditos de cada pessoa. Vocês só precisam construir o app.

## Começar (uma vez por computador)

1. **Instalar as ferramentas**
   - [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) (`gcloud`)
   - [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python e dependências)

2. **Entrar com a sua conta do hackathon** (abre o navegador)
   ```bash
   gcloud auth application-default login
   ```
   Use a conta indicada pela organização do evento.

3. **Preparar o projeto**
   ```bash
   cp .env.example .env
   uv sync
   ```

4. **Primeira chamada real**
   ```bash
   uv run python -m app.verificar
   ```
   Deve mostrar a sua conta, o rótulo `{'participante': '...'}` e a resposta do Gemini.

5. **Subir o app**
   ```bash
   uv run uvicorn app.server:app --reload --port 8000
   ```
   Abra http://localhost:8000.

## Problemas comuns
| Mensagem | O que fazer |
|---|---|
| `Your active project does not match the quota project...` ou `...without a quota project` | É só um aviso. Para sumir: `gcloud auth application-default set-quota-project hackathon-pucpr-shared` |
| `Reauthentication failed` / `DefaultCredentialsError` | Login expirado: `gcloud auth application-default login` |
| `403 PERMISSION_DENIED` | A conta usada não é a do hackathon, ou ainda não tem acesso: chamem um mentor |

## Arquivos
| Arquivo | Papel |
|---|---|
| `PROJETO.md` | O prompt da equipe: problema, o que o app faz, o que fica de fora, como testar, fatias. |
| `AGENTS.md` | O que o agente do Antigravity segue: os combinados do produto, que a equipe preenche no topo, e as regras técnicas, que já vêm prontas. |
| `DIARIO.md` | Decisões e testes do dia. Base do material de apoio. |
| `.agents/skills/gemini/` | Como chamar cada capacidade do Gemini em Python (multimodal, Transcribe, Nano Banana, Omni). |
| `.agents/skills/gemini-outra-linguagem/` | O contrato do rótulo e exemplos em Node e REST, para quem trocar a linguagem do backend. |
| `app/ia.py` | **Único ponto de acesso ao Gemini.** Conta, rótulo, modelos liberados e funções prontas. |
| `app/server.py` | Servidor (FastAPI). O navegador chama `/api/...`; só o servidor fala com o Gemini. |
| `public/` | Telas do app. |
| `.env` / `.env.example` | Configuração local (projeto e região). Não há chave para guardar. |

## Outra linguagem
O backend em Python é um exemplo. A equipe pode usar Node, Go, Java ou o que preferir. A única exigência é
que **toda chamada ao Gemini leve o rótulo `participante`** com o e-mail da conta logada, no formato do
contrato em `AGENTS.md`. Peça ao agente do Antigravity para seguir a skill `gemini-outra-linguagem` e confira
o rótulo com `uv run python -m app.verificar` (os dois têm que mostrar o mesmo valor).

## Regras
- Chamem o Gemini **sempre** por um único módulo de IA (`app/ia.py` no exemplo). Não criem outro cliente nem usem chave de API.
- Não removam o rótulo `participante`: chamadas sem ele ficam fora da regra do evento.
- Os créditos da equipe têm limite. Testem com entradas curtas e deixem vídeo por último.
- Entreguem o repositório **sem credenciais**: o `.gitignore` já deixa o `.env` de fora.
