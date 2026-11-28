---
name: gemini
description: Como chamar as capacidades do Gemini liberadas no hackathon (multimodal, Transcribe, Nano Banana, Omni) pelo app/ia.py, com a conta do participante e o rótulo de consumo. Use sempre que for adicionar ou alterar uma chamada ao Gemini.
---

# Gemini no app

Todas as funções estão em `app/ia.py`. Elas autenticam com a conta Google de quem roda o app
e colocam o rótulo `participante` em cada chamada. Não crie outro cliente.

```python
from app import ia
from google.genai import types
```

## 1. Gemini multimodal (texto, imagem, áudio, vídeo, PDF + instrução → texto)
Modelo: `ia.MODELOS["texto"]`
```python
resposta = ia.gerar_texto([ia.arquivo("material.png"), "Explique este material em 3 pontos."])

# Resposta em JSON, para a tela consumir:
dados = ia.gerar_texto(
    [conteudo, "Responda em JSON com os campos titulo e itens."],
    response_mime_type="application/json",
)
```
`gerar_texto(..., **opcoes)` aceita qualquer campo de `GenerateContentConfig` (temperature, response_schema...).

**Raciocínio e limite de tokens:** o modelo "pensa" antes de responder, e esse raciocínio conta dentro de
`max_output_tokens`. Se limitar a saída, reduza também o raciocínio, senão a resposta sai cortada:
```python
ia.gerar_texto(pedido, max_output_tokens=300, thinking_config=types.ThinkingConfig(thinking_level="LOW"))
```
O nível mais baixo aceito é `"LOW"`. `"MINIMAL"` é recusado (erro 400).

## 2. Gemini Transcribe (fala → texto)
Modelo: `ia.MODELOS["transcricao"]`
```python
texto = ia.transcrever("gravacao.m4a")
```

## 3. Nano Banana (criar e refinar imagens)
Modelo: `ia.MODELOS["imagem"]`
```python
ia.gerar_imagem("Descrição da imagem.", "saida/imagem")

# Conversa: cada pedido refina a imagem anterior
chat = ia.conversa_imagem(image_config=types.ImageConfig(aspect_ratio="16:9"))
ia.salvar_midias(chat.send_message("Primeira versão..."), "saida/v1")
ia.salvar_midias(chat.send_message("Ajuste: ..."), "saida/v2")
```

## 4. Gemini Omni (gerar e editar vídeo por conversa)
Modelo: `ia.MODELOS["omni"]`. O vídeo sai com áudio. Duração de 3 a 15 s.
```python
id1, _ = ia.gerar_video_omni("Descrição da cena.", "saida/v1")
id2, _ = ia.gerar_video_omni("Ajuste: ...", "saida/v2", anterior=id1)   # edita o vídeo anterior
```
- **Use sempre `ia.gerar_video_omni`. Não monte a chamada do Omni na mão.** Ele não funciona com
  `generate_content` nem com `chats` (erro "only supported in the Interactions API"), e a chamada quebra
  se receber `response_modalities`. A função já envia o formato que funciona.
- Guarde o id devolvido: é ele que liga a edição seguinte ao vídeo anterior (válido por 7 dias).
- Numa edição, use a mesma `duracao_s` do vídeo anterior.

## Voz
Não há modelo de voz em tempo real liberado. Para uma conversa por voz: grave o áudio no navegador,
transcreva com `ia.transcrever`, responda com `ia.gerar_texto` e leia a resposta em voz alta no navegador
(`speechSynthesis`, sem custo de créditos).

## Contar tokens antes de chamar
`count_tokens` **não aceita rótulo**: chame sem `config` e sem `ia.config()` (com ele, dá erro).
É a única exceção à regra de usar `ia.config()`.
```python
n = ia.cliente().models.count_tokens(model=ia.MODELOS["texto"], contents=conteudo).total_tokens
```

## Erros comuns
| Mensagem | Causa | O que fazer |
|---|---|---|
| `Reauthentication failed` / `DefaultCredentialsError` | Login expirado ou ausente | `gcloud auth application-default login` |
| `403 PERMISSION_DENIED` | Conta sem acesso ao projeto do evento | Chamar um mentor |
| `only supported in the Interactions API` | Omni chamado com `generate_content` | Usar `ia.gerar_video_omni` |
| `Thinking level is unsupported` | `thinking_level="MINIMAL"` | Usar `"LOW"` |
| `ValidationError ... CountTokensConfig` | `ia.config()` em `count_tokens` | Chamar `count_tokens` sem config |
| Resposta cortada no meio | `max_output_tokens` baixo + raciocínio | `thinking_level="LOW"` ou limite maior |
| Modelo bloqueado por política | Modelo fora da lista liberada | Usar só `ia.MODELOS` |
