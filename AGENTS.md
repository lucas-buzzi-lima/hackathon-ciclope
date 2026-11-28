# AGENTS.md

Instruções para o agente (Antigravity) que trabalha neste repositório. Leia este arquivo e o `PROJETO.md` antes de qualquer tarefa.

## O projeto
- O que a equipe está construindo, para quem e em quais fatias está no **`PROJETO.md`**. Siga-o. Se um pedido sair do escopo dele, avise antes de implementar.
- Decisões e testes do dia vão no **`DIARIO.md`** (uma linha por decisão, com o horário).

## Nosso produto (a equipe preenche)
Combinados de experiência que valem para toda tarefa. O escopo e as fatias ficam no `PROJETO.md`; aqui fica **como** o produto deve ser. Se um pedido for contra um destes combinados, avise antes de implementar.
- **Para quem é:** Professores universitários da PUCPR no momento de fazer a curadoria e atualizar seus materiais de aula com base no Plano de Ensino vigente.
- **Como falar com quem usa:** Tom respeitoso, claro, direto e pedagógico (em português do Brasil), sempre apresentando de forma auditável o que muda (De → Para), o motivo e referências reais verificadas — o professor é quem decide.
- **Como a tela deve ser:** Fluxo limpo em etapas (Enviar → Curadoria & Revisão lado a lado → Baixar PPTX e Relatório), com Matriz de Cobertura do Plano de Ensino, alertas visuais objetivos por slide e ações rápidas (aprovar por slide ou em lote).
- **O que o app nunca faz:** Nunca aplica alterações sem aprovação do professor, **nunca inventa dados, estatísticas, fontes ou URLs** (toda URL web passa por grounding real + whitelist em Python; sem fonte verificada, sinaliza explicitamente `verificacao_manual` ou citação literal do Plano de Ensino) e nunca gera imagens com IA sem clique explícito do professor.

> Daqui para baixo ficam as regras técnicas do modelo. Já estão prontas, e a equipe não precisa editar.

## Stack
O código deste repositório é um **exemplo em Python**. A equipe pode trocar a linguagem do backend
(Node, Go, Java...) e o framework das telas. O que não muda é o **contrato do rótulo**, descrito abaixo.
- Exemplo pronto: Python 3.12 com `uv` (`uv run ...`, `uv add <pacote>`), FastAPI em `app/server.py`, telas estáticas em `public/`, Gemini via SDK `google-genai` em `app/ia.py`.
- Outra linguagem: siga a skill `.agents/skills/gemini-outra-linguagem/SKILL.md` **antes** de escrever a primeira chamada.
- Se a equipe trocar de linguagem, avise antes de apagar o exemplo em Python e atualize a seção "Comandos" deste arquivo.

## Contrato do rótulo (vale para qualquer linguagem)
Toda chamada ao Gemini (Vertex AI) leva no campo `labels` da requisição:
- chave `participante`;
- valor = e-mail da conta Google autenticada (Application Default Credentials), normalizado assim:
  minúsculas → `@` vira `+` → todo caractere fora de `[a-z0-9_.+-]` vira `_` → se não começar com letra, prefixo `u_` → corta em 63 caracteres.
  Ex.: `Maria.Silva@pucpr.edu.br` → `maria.silva+pucpr.edu.br`.
- O e-mail vem da **mesma credencial** que faz a chamada (nunca digitado, nunca de variável de ambiente, nunca fixo no código).
A organização do hackathon mede o consumo de cada pessoa por esse rótulo. Chamada sem ele, ou com outro valor, é chamada fora da regra.

## Regras de chamada ao Gemini (obrigatórias)
1. **Toda chamada ao Gemini passa por um único módulo de IA.** No exemplo em Python é `app/ia.py`: use as funções prontas (`gerar_texto`, `transcrever`, `gerar_imagem`, `conversa_imagem`, `gerar_video_omni`) ou, para um caso novo, `ia.cliente()` com `config=ia.config(...)`. Em outra linguagem, crie um módulo equivalente (ex.: `src/ia.ts`) seguindo a skill, e só ele cria o cliente. Única exceção ao rótulo: `count_tokens`, que não aceita rótulo e é chamado sem config.
2. **Nunca** crie o cliente do Gemini fora desse módulo, nunca passe `api_key` e nunca peça ou grave chave de API. A autenticação é a conta Google de quem roda o app (Application Default Credentials). Sempre Vertex AI (`vertexai: true`), nunca a Gemini Developer API.
3. **Nunca remova nem sobrescreva o `labels`** do contrato acima. Outros rótulos podem ser somados, mas `participante` sempre vence.
4. Use só os modelos liberados (`ia.MODELOS` no Python; os mesmos nomes em outra linguagem). Outros modelos são bloqueados pelo Google Cloud do evento.
5. O navegador nunca fala com o Gemini direto: a tela chama uma rota do servidor (`/api/...`) e o servidor chama o módulo de IA.
6. O Omni só funciona por `ia.gerar_video_omni` (Python). Não monte a chamada dele na mão. Em outra linguagem, veja a seção do Omni na skill.
7. Depois de criar ou mudar o módulo de IA, rode a verificação (seção "Comandos") e mostre o rótulo impresso.

## Créditos (cada chamada consome o limite da equipe)
- Teste com entrada curta: 1 minuto de áudio, imagem pequena, vídeo de 4 segundos.
- Salve uma resposta real em arquivo (ex.: `exemplo.json`) e reutilize enquanto ajusta a tela.
- Todo laço que chama o Gemini precisa de um número máximo de tentativas.
- Vídeo (Omni) é o mais caro: deixe para o fim e gere uma vez por vez.
- Modelos com raciocínio gastam tokens "pensando" antes de responder. Se usar `max_output_tokens`, passe também `thinking_config=types.ThinkingConfig(thinking_level="LOW")` (em REST/Node: `thinkingConfig: { thinkingLevel: "LOW" }`), senão a resposta sai cortada. `"LOW"` é o mínimo: `"MINIMAL"` dá erro.

## Como trabalhar
- Uma fatia por vez, do início ao fim (ver `PROJETO.md`). Mostre o resultado antes de passar para a próxima.
- Antes de escrever código grande, proponha um plano curto.
- Não instale ferramentas globais nem altere configurações do sistema ou da conta Google.
- Não versione `.env`, credenciais nem arquivos em `saida/`.

## Comandos
- Conferir conta e rótulo: `uv run python -m app.verificar`
- Subir o app: `uv run uvicorn app.server:app --reload --port 8000` → http://localhost:8000
- Detalhes de cada capacidade do Gemini (Python): `.agents/skills/gemini/SKILL.md`
- Gemini em outra linguagem (contrato, exemplos Node e REST, verificação): `.agents/skills/gemini-outra-linguagem/SKILL.md`
