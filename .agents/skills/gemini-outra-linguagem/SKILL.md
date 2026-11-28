---
name: gemini-outra-linguagem
description: Como chamar o Gemini (Vertex AI) a partir de um backend que NÃO é o exemplo em Python (Node/TypeScript, Go, Java, REST puro...), mantendo a conta do participante e o rótulo `participante` exigido pelo hackathon. Use antes de criar o módulo de IA em outra linguagem, ao trocar a stack do repositório, ou para conferir se o rótulo está certo.
---

# Gemini em outra linguagem

O `app/ia.py` é só o exemplo. Em qualquer linguagem, o módulo de IA da equipe precisa cumprir **as quatro
partes do contrato** abaixo. Se uma delas faltar, o consumo da pessoa não é contabilizado.

## O contrato
1. **Autenticação:** Application Default Credentials (a conta de `gcloud auth application-default login`).
   Sem chave de API. Sempre **Vertex AI** (`vertexai: true`), projeto e região do `.env`
   (`GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION=global`).
2. **E-mail da conta:** descubra a partir do **mesmo token** que faz a chamada, perguntando ao Google:
   `GET https://oauth2.googleapis.com/tokeninfo?access_token=<token>` → campo `email`.
   Conta de serviço: use o `client_email` da credencial. Nunca leia o e-mail de variável, input ou constante.
   Se não conseguir descobrir, **pare com erro**. Não chame o Gemini sem rótulo.
3. **Normalização do valor** (tem que dar exatamente o mesmo resultado do Python):
   1. tudo em minúsculas;
   2. `@` vira `+`;
   3. todo caractere fora de `[a-z0-9_.+-]` vira `_`;
   4. se estiver vazio ou não começar com letra `a-z`, prefixe `u_`;
   5. corte em 63 caracteres.
4. **Rótulo em toda chamada:** `labels: { participante: <valor> }` em toda `generateContent`,
   `generateContentStream`, chat e geração de imagem. Outros rótulos podem ser somados, mas
   `participante` é aplicado por último e nunca é sobrescrito.

Teste a sua função de normalização com estes casos (copie para um teste da sua linguagem):

| Entrada | Saída esperada |
|---|---|
| `Maria.Silva@pucpr.edu.br` | `maria.silva+pucpr.edu.br` |
| `joao_123@gmail.com` | `joao_123+gmail.com` |
| `ana-paula+hack@pucpr.br` | `ana-paula+hack+pucpr.br` |
| `1aluno@pucpr.br` | `u_1aluno+pucpr.br` |
| `josé@pucpr.br` | `jos_+pucpr.br` |

Modelos liberados (os mesmos de `ia.MODELOS`): `gemini-3.8-flash` (texto/multimodal),
`gemini-3.5-transcribe` (fala → texto), `gemini-3.1-flash-image` (Nano Banana 2),
`gemini-omni-1.2-flash` (Omni, ver abaixo). Qualquer outro é bloqueado.

## Node / TypeScript

```bash
npm install @google/genai google-auth-library dotenv
```

```ts
// src/ia.ts — o ÚNICO arquivo que cria o cliente do Gemini.
import "dotenv/config";
import { GoogleGenAI, type GenerateContentConfig } from "@google/genai";
import { GoogleAuth } from "google-auth-library";

export const MODELOS = {
  texto: "gemini-3.8-flash",
  transcricao: "gemini-3.5-transcribe",
  imagem: "gemini-3.1-flash-image",
} as const;

const auth = new GoogleAuth({
  scopes: [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
  ],
});

export function normalizarRotulo(email: string): string {
  let v = email.toLowerCase().replace(/@/g, "+").replace(/[^a-z0-9_.+-]/g, "_");
  if (!/^[a-z]/.test(v)) v = "u_" + v;
  return v.slice(0, 63);
}

let rotulosCache: Promise<Record<string, string>> | undefined;
export function rotulos(): Promise<Record<string, string>> {
  rotulosCache ??= (async () => {
    const cred = await auth.getCredentials();
    let email = cred.client_email; // conta de serviço
    if (!email) {
      const { token } = await (await auth.getClient()).getAccessToken();
      const r = await fetch(`https://oauth2.googleapis.com/tokeninfo?access_token=${token}`);
      email = (await r.json()).email;
    }
    if (!email) throw new Error("Não descobri a conta. Rode: gcloud auth application-default login");
    return { participante: normalizarRotulo(email) };
  })();
  return rotulosCache;
}

const ai = new GoogleGenAI({
  vertexai: true,
  project: process.env.GOOGLE_CLOUD_PROJECT,
  location: process.env.GOOGLE_CLOUD_LOCATION ?? "global",
});

/** Todo config passa por aqui: soma o rótulo do participante e não deixa sobrescrever. */
export async function config(campos: GenerateContentConfig = {}): Promise<GenerateContentConfig> {
  return { ...campos, labels: { ...(campos.labels ?? {}), ...(await rotulos()) } };
}

export async function gerarTexto(contents: any, opcoes: GenerateContentConfig = {}, modelo: string = MODELOS.texto) {
  const r = await ai.models.generateContent({ model: modelo, contents, config: await config(opcoes) });
  return r.text ?? "";
}
```

Uso no servidor (ex.: Express): a rota `/api/...` chama `gerarTexto(...)`. A tela nunca importa `src/ia.ts`.

## REST (qualquer linguagem, ou para conferir na mão)

```bash
TOKEN=$(gcloud auth application-default print-access-token)
EMAIL=$(curl -s "https://oauth2.googleapis.com/tokeninfo?access_token=$TOKEN" | python3 -c 'import sys,json;print(json.load(sys.stdin)["email"])')
ROTULO=$(uv run python -c "from app.ia import normalizar_rotulo; print(normalizar_rotulo('$EMAIL'))")
echo "participante=$ROTULO"

curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "https://aiplatform.googleapis.com/v1/projects/hackathon-pucpr-shared/locations/global/publishers/google/models/gemini-3.8-flash:generateContent" \
  -d "{\"contents\":[{\"role\":\"user\",\"parts\":[{\"text\":\"Responda só: pronto.\"}]}],
       \"labels\":{\"participante\":\"$ROTULO\"},
       \"generationConfig\":{\"thinkingConfig\":{\"thinkingLevel\":\"LOW\"}}}"
```
No corpo REST, `labels` fica na **raiz** da requisição (ao lado de `contents`), não dentro de `generationConfig`.
Em Go, Java e outras linguagens, o SDK oficial `google-genai` tem o mesmo campo `labels` no config.

## Omni (vídeo)
O Omni não usa `generateContent`: roda na Interactions API, e só o exemplo em Python (`ia.gerar_video_omni`)
foi testado no evento. Se a equipe precisar de vídeo num backend em outra linguagem, mantenha o Python só
para isso (um script ou uma rota pequena que chama `ia.gerar_video_omni`) ou chame um mentor. Não monte a
chamada do Omni na mão.

## Conferir antes de seguir
1. Imprima o rótulo do seu módulo e compare com o do exemplo: `uv run python -m app.verificar`
   (precisa do `uv`; os dois têm que mostrar o mesmo valor).
2. Faça **uma** chamada curta pelo seu módulo e confirme que não deu erro.
3. Registre no `DIARIO.md`: linguagem escolhida e rótulo conferido.
