# AtualizaAula — Curadoria de Materiais Didáticos (PUCPR)

## Problema e público
Professores da PUCPR reutilizam apresentações (PPTX e PDF) de semestres anteriores sem uma forma rápida de auditar se o material ainda cobre 100% do Plano de Ensino vigente, se há dados/normas/tecnologias defasados, links quebrados ou barreiras de acessibilidade (fonte pequena, baixo contraste, excesso de texto, transbordo em projeção, imagens sem alt-text). Fazer essa curadoria e redesenhar dezenas de slides manualmente consome horas a cada semestre.

## O que o app faz
1. **Curadoria completa com base no Plano de Ensino (e criação do zero):**
   - Recebe 1 Plano de Ensino (PDF, DOCX ou texto — com extração prioritária da **Bibliografia Oficial** e reaproveitamento salvo por turma) e 1 ou mais decks antigos (PPTX ou PDF).
   - Permite escolher o escopo (**Apenas esta aula** ou **Disciplina inteira**), gera a **Matriz de Cobertura** (*coberto*, *parcial*, *ausente*) e propõe novos slides para lacunas.
   - Também permite **criar uma apresentação nova do zero** a partir de uma aula/tema do Plano de Ensino.
2. **Sugestões auditáveis e anti-alucinação (De → Para + Motivo + Referências REAIS):**
   - Cada alteração informa explicitamente *o que muda*, *para o que muda*, *o motivo* e *referências REAIS* exibidas por alteração (e consolidadas por slide com links *"Usada em"* e índice recolhível na exportação), priorizando a bibliografia do Plano de Ensino e validadas por **Google Search Grounding (Vertex AI) + filtro whitelist em Python**.
   - A IA **nunca inventa dados ou URLs** — sem fonte verificável, sinaliza `verificacao_manual` em grupo separado *"A conferir pelo professor"*.
   - Inclui conferência assistida na **Biblioteca PUCPR (Pergamum)**, geração de **Ficha de Solicitação de Aquisição** e **verificador de links antigos** (`link_checker.py`).
3. **Revisão assistida, acessibilidade WCAG e controle de layout:**
   - Painel lado a lado (*Original × Proposta editável*) com pré-visualização ao vivo em 16:9, controle de tamanho de fonte (com recomendação automática e alerta < 18pt), detector de transbordo (`verificador_layout.py`), botão **Dividir em 2 slides** (individual e em lote) para slides densos, filtros na barra lateral (incluindo *Pendente*), reordenação drag-and-drop, adição de slide manual e atalhos de teclado (`←`/`→`, `A`, `M`, `D`).
   - Upload de imagem própria do professor para inserir em qualquer slide (com texto alternativo) e remoção individual de arquivos antes do envio.
   - **Conta de Professor, Meu perfil e Turmas (SQLite local):** salva Planos de Ensino e revisões com auto-save por matéria/turma (com conta `Prof. Demo` em 1 clique) e tela **Meu perfil** para editar nome/e-mail, trocar senha e encerrar todas as sessões.
   - **Progresso real em background:** acompanhamento por etapa/slide com ETA suavizado (EMA + histerese) calibrado pelo histórico local.
4. **Exportação PPTX acessível e Relatório de Curadoria:**
   - Exporta `.pptx` em 3 temas acessíveis (**Acadêmico PUCPR** com logo oficial, **Moderno Claro**, **Alto Contraste WCAG AAA**) com slide(s) final(is) de *Referências da Aula* (sem corte em 8 itens, indicando os slides finais e excluindo `verificacao_manual`), notas agrupadas por alteração + *"A conferir pelo professor"*, alt-text e continuação automática sem marcadores duplicados.
   - Modo **Manter o design original**: atualiza apenas o texto no `.pptx` original (mapeando por ID e preservando a ordem final) ou converte `.pdf` preservando o fundo/diagramas com amostragem real de contraste WCAG por pixels.
   - Suporte a **múltiplos decks** (1 PPTX consolidado com divisores de aula ou `.zip` separado) e **Relatório de Curadoria** em HTML e Markdown com referências por alteração, **Índice de referências** e **Pendências de verificação manual**.

## O que fica de fora
- Integração direta via API privada com AVA/Canvas ou Pergamum (a conferência da biblioteca usa link direto ao Pergamum e ficha assistida de aquisição).
- Edição colaborativa simultânea em tempo real.
- Geração de vídeo (Omni) e transcrição de áudio.

## Como testar
- Rodar os testes automatizados: `uv run python -m pytest -q` (153 testes cobrindo extração, WCAG por tamanho de texto, blindagem anti-alucinação e grounding, preservação de design PPTX/PDF, imagens/upload em slides, ETA, layout, links, login/Meu perfil/SQLite, referências detalhadas e APIs).
- Conferir conta Google e rótulo `participante`: `uv run python -m app.verificar`.
- Subir o servidor: `uv run uvicorn app.server:app --reload --port 8000` e abrir `http://localhost:8000`.
- Fluxo rápido de demonstração:
  1. Clicar em **"Entrar como Prof. Demo"** (opcional, para turmas/auto-save) e **"Carregar exemplo pronto"** (ou subir PPTX/PDF + Plano de Ensino).
  2. Conferir a **Matriz de Cobertura**, revisar um slide com **De → Para + Motivo + Referências REAIS**, aprovar o slide (ou usar **Aprovar todos**) e revisar o novo slide sugerido.
  3. Inserir 1 imagem própria em um slide, ajustar tema ou **Manter design original** e exportar o `.pptx` e o **Relatório de Curadoria**.

## Fatias e entregas concluídas
| # | Fatia / Entrega | Dono | Status | Capacidade do Gemini |
|---|---|---|---|---|
| 1 | Extração PPTX/PDF/Plano + Bibliografia, auditoria WCAG, Matriz de Cobertura, análise De→Para e blindagem anti-alucinação (`extrator.py`, `acessibilidade.py`, `analisador.py`, `link_checker.py`, `verificador_layout.py`) | Arthur | Concluída | `gemini-3.8-flash` (multimodal + JSON + Grounding) |
| 2 | Interface responsiva institucional PUCPR (Etapas 1–3, Matriz de Cobertura, revisão lado a lado, prévia 16:9, fontes/transbordo, filtros, atalhos, login/turmas e criação do zero) (`public/`) | Lucas + Arthur | Concluída | `gemini-3.8-flash` (via API) |
| 3 | Geração `.pptx` nos 3 temas acessíveis + preservação de design PPTX/PDF + exportação múltipla (consolidado/`.zip`), Relatório HTML/MD, SQLite e jobs com ETA (`temas.py`, `gerador_pptx.py`, `relatorio.py`, `db.py`, `server.py`) | André + Arthur | Concluída | — (`python-pptx`, `pymupdf`, `pillow`) |
| 4 | Upload de imagem própria do professor por slide e fluxo de exemplo pronto (`ilustrador.py`, `exemplos/resposta_exemplo.json`) | André + Lucas | Concluída | — |

## Ferramentas e modelos de IA usados
- **Gemini multimodal (`gemini-3.8-flash`)** via Vertex AI (`app/ia.py`): curadoria contra o Plano de Ensino, geração de novos slides/apresentações, divisão de slides densos, ficha de aquisição da biblioteca e verificação factual com Google Search Grounding + filtro whitelist em Python.
- **Backend:** Python 3.12 (`uv`), FastAPI, SQLite, `python-pptx`, `pymupdf`, `python-docx`, `pillow`, `pytest`.
- **Frontend:** HTML/CSS/JS com Tailwind CSS e ícones Lucide em `public/`.
