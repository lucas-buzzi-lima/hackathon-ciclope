# AtualizaAula *(nome provisório)*

> O melhor prompt é um documento. Preencham em equipe, mostrem a um mentor antes da primeira fatia
> e peçam ao agente: "Leia o PROJETO.md e implemente só a fatia 1."

## Problema e público
Professores da PUCPR reutilizam apresentações (PPTX e PDF) de semestres anteriores sem uma forma rápida de auditar se o material ainda cobre 100% do Plano de Ensino vigente, se há dados/normas/tecnologias defasados ou se existem barreiras de acessibilidade (fonte pequena, baixo contraste, excesso de texto, imagens sem alt-text). Fazer essa curadoria e redesenhar dezenas de slides manualmente consome horas a cada semestre.

## O que o app faz
1. **Curadoria completa com base no Plano de Ensino:** recebe 1 Plano de Ensino (PDF, DOCX ou texto — fortemente recomendado, mas opcional) e 1 ou mais decks antigos (PPTX ou PDF), extrai os tópicos do plano e gera uma **Matriz de Cobertura** mostrando o que está *coberto*, *parcial* ou *ausente*, notificando lacunas e propondo novos slides.
2. **Sugestões auditáveis e anti-alucinação (De → Para + Motivo + Referências REAIS):** cada alteração sugerida informa explicitamente *o que muda*, *para o que muda*, *o motivo* e *referências REAIS* validadas por Google Search Grounding (Vertex AI) + filtro whitelist em Python ou citadas do próprio Plano de Ensino. A IA **nunca inventa dados ou URLs** — quando não há fonte verificável, sinaliza `verificacao_manual`.
3. **Revisão slide a slide, PPTX moderno e Relatório de Curadoria:** em um painel lado a lado (*Original × Sugerido*), o professor aprova, edita, mantém o original ou gera ilustrações sob demanda (Nano Banana 2), e baixa o `.pptx` moderno em 3 temas acessíveis (**Acadêmico PUCPR**, **Moderno Claro**, **Alto Contraste**) com notas de fontes e alt-text, além de um **Relatório de Curadoria** (HTML/Markdown).

## O que fica de fora
- Login, cadastro de contas e controle de permissões.
- Banco de dados persistente e histórico de análises (tudo funciona em sessão/memória).
- Edição colaborativa simultânea e integração direta com AVA/Canvas.
- Geração de vídeo (Omni) e transcrição de áudio.

## Como testar
- Subir um PPTX ou PDF antigo + um Plano de Ensino — ou clicar em **"Carregar exemplo pronto"**.
- Confirmar a **Matriz de Cobertura do Plano de Ensino** (% de cobertura, itens cobertos/parciais/ausentes) e a proposta de novo slide para lacunas.
- Confirmar nos slides que toda sugestão exibe **De → Para + Motivo + Referências REAIS** e que o teste unitário bloqueia qualquer URL inventada fora do grounding.
- Aprovar/editar no painel lado a lado, testar 1 ilustração sob demanda (Nano Banana 2), baixar o `.pptx` moderno e o **Relatório de Curadoria**.

## Fatias e donos
Cada fatia funciona do início ao fim. Se o tempo acabar, ainda há o que mostrar.

| # | Fatia | Dono | Capacidade do Gemini |
|---|---|---|---|
| 1 | Extração de PPTX/PDF/Plano, auditoria WCAG, Matriz de Cobertura do Plano e análise De→Para/Motivo/Referências REAIS com blindagem anti-alucinação (`extrator.py`, `acessibilidade.py`, `analisador.py`) | Arthur | `gemini-3.8-flash` (multimodal + JSON + Grounding) |
| 2 | Interface de Curadoria (Matriz de Cobertura) + Revisão lado a lado com cards De→Para/Motivo/Referências, edição manual, aprovação por slide/lote e tela de exportação (`public/`) | Lucas | `gemini-3.8-flash` (via API) |
| 3 | Geração do `.pptx` moderno nos 3 temas acessíveis (com notas de fontes e alt-text), **Relatório de Curadoria** (HTML/MD) e rotas REST (`temas.py`, `gerador_pptx.py`, `server.py`) | André | — (`python-pptx`) |
| 4 | Botão "Gerar ilustração com IA" sob demanda por slide + botão "Carregar exemplo pronto" (`ilustrador.py`, `exemplo_demo.py`, integração na UI) | André + Lucas | `gemini-3.1-flash-image` (Nano Banana 2) |

## Ferramentas e modelos de IA usados
- **Gemini multimodal (`gemini-3.8-flash`)** via Vertex AI (`app/ia.py`): curadoria contra o Plano de Ensino, verificação factual com Google Search Grounding + filtro anti-alucinação em Python, acessibilidade visual e sugestões estruturadas De→Para.
- **Nano Banana 2 (`gemini-3.1-flash-image`)** via Vertex AI (`app/ia.py`): geração opcional de ilustrações didáticas sob demanda por slide.
- **Backend:** Python 3.12 (`uv`), FastAPI, `python-pptx`, `pymupdf`, `python-docx`, `pillow`.
- **Frontend:** HTML/CSS/JS com Tailwind CSS em `public/`.
