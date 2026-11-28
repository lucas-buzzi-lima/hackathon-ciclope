# AtualizaAula *(nome provisório)*

> O melhor prompt é um documento. Preencham em equipe, mostrem a um mentor antes da primeira fatia
> e peçam ao agente: "Leia o PROJETO.md e implemente só a fatia 1."

## Problema e público
Professores da PUCPR reutilizam apresentações (PPTX e PDF) de semestres anteriores que acabam ficando defasadas em relação a mudanças no Plano de Ensino, novas bibliografias, dados, tecnologias ou legislações, além de acumularem barreiras de acessibilidade (fonte pequena, baixo contraste, excesso de texto e imagens sem descrição). Revisar e redesenhar dezenas de slides manualmente consome horas a cada semestre.

## O que o app faz
1. **Envio de materiais:** o professor envia 1 Plano de Ensino (PDF, DOCX ou texto colado — opcional) e 1 ou mais decks antigos de slides (PPTX ou PDF), ou carrega um exemplo pronto em 1 clique.
2. **Diagnóstico híbrido (acessibilidade + atualização com fontes + lacunas):** o sistema combina checagem técnica em Python (tamanho de fonte, contraste WCAG AA, densidade de texto, alt-text) com o Gemini multimodal para apontar conteúdo desatualizado (com fontes), problemas de acessibilidade e tópicos do Plano de Ensino ausentes (sugerindo novos slides).
3. **Revisão slide a slide e exportação moderna:** em um painel lado a lado (*Original × Sugerido*) com barra lateral e badges, o professor aprova, edita, mantém o original ou gera ilustrações sob demanda com IA (Nano Banana 2), e baixa 1 `.pptx` novo por deck em 3 temas acessíveis (**Acadêmico PUCPR**, **Moderno Claro**, **Alto Contraste**), com notas do apresentador contendo as fontes e alt-text nas imagens.

## O que fica de fora
- Login, cadastro de contas e controle de permissões.
- Banco de dados persistente e histórico de análises (tudo funciona em sessão/memória).
- Edição colaborativa simultânea e integração direta com AVA/Canvas.
- Geração de vídeo (Omni) e transcrição de áudio.

## Como testar
- Subir um PPTX ou PDF antigo (com dados desatualizados e problemas de acessibilidade) + um Plano de Ensino — ou clicar em **"Carregar exemplo pronto"**.
- Confirmar que o diagnóstico aponta conteúdos desatualizados com fontes, alerta problemas reais de acessibilidade e propõe ao menos 1 novo slide para lacunas do Plano de Ensino.
- Revisar no painel *Original × Sugerido*, aprovar/editar os slides, testar a geração opcional de 1 ilustração (Nano Banana 2) e baixar o `.pptx` final no tema escolhido, conferindo no PowerPoint/LibreOffice legibilidade (fonte ≥ 18pt, alto contraste), notas com fontes e alt-text.

## Fatias e donos
Cada fatia funciona do início ao fim. Se o tempo acabar, ainda há o que mostrar.

| # | Fatia | Dono | Capacidade do Gemini |
|---|---|---|---|
| 1 | Upload de 1 PPTX/PDF + Plano de Ensino → extração de slides, checagem técnica de acessibilidade e diagnóstico com fontes e lacunas (`extrator.py`, `acessibilidade.py`, `analisador.py`) | Arthur | `gemini-3.8-flash` (multimodal + JSON) |
| 2 | Painel de revisão lado a lado (*Original × Sugerido*), múltiplos decks, badges, fontes clicáveis, edição manual, aprovação individual/em lote e novos slides sugeridos (`public/`) | Lucas | `gemini-3.8-flash` (via API) |
| 3 | Geração e download do `.pptx` moderno nos 3 temas acessíveis (Acadêmico PUCPR, Moderno Claro, Alto Contraste) com notas de fontes, alt-text, imagens preservadas e rotas da API (`temas.py`, `gerador_pptx.py`, `server.py`) | André | — (`python-pptx`) |
| 4 | Botão "Gerar ilustração com IA" sob demanda por slide + botão "Carregar exemplo pronto" (`ilustrador.py`, `exemplo_demo.py`, integração na UI) | André + Lucas | `gemini-3.1-flash-image` (Nano Banana 2) |

## Ferramentas e modelos de IA usados
- **Gemini multimodal (`gemini-3.8-flash`)** via Vertex AI (`app/ia.py`): análise de slides/PDF, verificação de atualidade com fontes, acessibilidade visual e cruzamento com o Plano de Ensino.
- **Nano Banana 2 (`gemini-3.1-flash-image`)** via Vertex AI (`app/ia.py`): geração opcional de ilustrações didáticas sob demanda por slide.
- **Backend:** Python 3.12 (`uv`), FastAPI, `python-pptx`, `pymupdf`, `python-docx`.
- **Frontend:** HTML/CSS/JS com Tailwind CSS em `public/`.
