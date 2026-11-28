# Diário da equipe

Uma linha por decisão, teste ou mudança de rumo. Vira base do material de apoio.

| Hora | Quem | O quê |
|---|---|---|
| 12:30 | Equipe | Definição do escopo do produto (AtualizaAula): Python/FastAPI + Tailwind em `public/`, upload de 1 Plano de Ensino + 1 ou mais decks PPTX/PDF, análise de atualidade com fontes + acessibilidade + novos slides para lacunas, revisão lado a lado, exportação PPTX em 3 temas acessíveis + Nano Banana sob demanda, sem login/BD e com exemplo pronto para demo. |
| 12:37 | Arthur, André, Lucas | Etapa 0 concluída: dependências adicionadas (`python-pptx`, `pymupdf`, `python-docx`, `pillow`, `pytest`), contrato compartilhado em `app/schemas.py` e payload de exemplo em `exemplos/resposta_exemplo.json`. Divisão em 3 branches paralelas (Arthur: leitura/acessibilidade/IA; André: PPTX/temas/Nano Banana/API; Lucas: frontend em `public/`). |
| 12:59 | Arthur, André, Lucas | Evolução v2 do produto para Plataforma de Curadoria + Atualização: contrato `app/schemas.py` e `exemplos/resposta_exemplo.json` atualizados com Matriz de Cobertura do Plano (`CoberturaPlano`), alterações granulares (`AlteracaoSugerida`: De→Para + Motivo + Referências REAIS com blindagem anti-alucinação via Grounding + whitelist) e exportação de Relatório de Curadoria (`RelatorioRequest`). |
| 14:36 | Arthur | Frente da Pessoa 1 concluída na branch `feat/pessoa1-analise-ia`: `app/extrator.py` (PPTX/PDF/Plano), `app/acessibilidade.py` (WCAG AA + score), `app/analisador.py` (curadoria de cobertura do plano, De→Para/Motivo/Referências e blindagem anti-alucinação em 3 camadas via `app/ia.py`) e `tests/test_pessoa1.py` (9/9 testes passando). |
| 17:15 | Arthur | Evolução v3 concluída na `main`: redesign responsivo com skill `frontend-design` + logo oficial PUCPR (`logo/`), Login + SQLite local (`app/db.py`) por Professor/Matéria/Turma com auto-save, extração prioritária da Bibliografia do Plano de Ensino, estimativa real de tempo da análise (`/api/estimar-analise`), conversão editável PDF→PPTX via PyMuPDF e PPTX moderno com fontes 22–24pt, nome da matéria/professor e slide final de Referências. |
