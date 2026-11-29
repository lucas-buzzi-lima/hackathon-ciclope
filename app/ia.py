"""Ponto único de acesso ao Gemini nesta aplicação.

Toda chamada sai:
  1. com a SUA conta Google (IAM, via Application Default Credentials), sem chave de API;
  2. com a etiqueta (label) `participante`, preenchida automaticamente a partir dessa conta.

A etiqueta é o que permite à organização do hackathon acompanhar o consumo de cada pessoa.
Por isso: sempre chame o Gemini pelas funções deste arquivo, ou monte o config com `config(...)`.
Nunca crie `genai.Client(...)` direto em outro lugar do código.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import google.auth
import google.auth.transport.requests
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()

ROTULO = "participante"

# Modelos liberados para o hackathon (org policy `vertexai.allowedModels`).
# Chamadas a modelos fora desta lista são bloqueadas pelo Google Cloud.
MODELOS = {
    "texto": os.getenv("MODELO_TEXTO", "gemini-3.8-flash"),
    "transcricao": os.getenv("MODELO_TRANSCRICAO", "gemini-3.5-transcribe"),
    "imagem": os.getenv("MODELO_IMAGEM", "gemini-3.1-flash-image"),  # Nano Banana 2
    "omni": os.getenv("MODELO_OMNI", "gemini-omni-1.2-flash"),  # Gemini Omni
}

_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
]


# --------------------------------------------------------------------------- identidade


@lru_cache(maxsize=1)
def _credenciais():
    creds, projeto_adc = google.auth.default(scopes=_SCOPES)
    creds.refresh(google.auth.transport.requests.Request())
    return creds, projeto_adc


@lru_cache(maxsize=1)
def conta() -> str:
    """E-mail da conta que está fazendo as chamadas (a mesma que aparece no audit log)."""
    creds, _ = _credenciais()

    # Conta de serviço ou impersonação: o e-mail vem na própria credencial.
    email = getattr(creds, "service_account_email", None) or getattr(creds, "signer_email", None)
    if email and "@" in email:
        return email

    # Conta de usuário (gcloud auth application-default login): pergunta ao Google de quem é o token.
    try:
        url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"access_token": creds.token})
        with urllib.request.urlopen(url, timeout=10) as r:
            email = json.load(r).get("email")
        if email:
            return email
    except Exception:
        pass

    # Não caímos para `gcloud config get-value account`: essa conta pode ser outra que não a do ADC,
    # e o rótulo sairia com o e-mail errado. Melhor parar e pedir o login.
    raise RuntimeError(
        "Não consegui descobrir qual conta está logada. Rode:\n"
        "  gcloud auth application-default login"
    )


def normalizar_rotulo(valor: str) -> str:
    """Normaliza o valor do rótulo: minúsculas, '@' → '+' e caracteres [a-z0-9_.+-], até 63 caracteres."""
    valor = valor.lower().replace("@", "+")
    valor = re.sub(r"[^a-z0-9_.+-]", "_", valor)
    if not valor or not valor[0].isalpha():
        valor = "u_" + valor
    return valor[:63]


@lru_cache(maxsize=1)
def rotulos() -> dict[str, str]:
    """{'participante': 'email-autenticado-com-mais-no-lugar-do-arroba'} da conta logada."""
    return {ROTULO: normalizar_rotulo(conta())}


# --------------------------------------------------------------------------- cliente


def projeto() -> str:
    p = os.getenv("GOOGLE_CLOUD_PROJECT") or _credenciais()[1]
    if not p:
        raise RuntimeError("Defina GOOGLE_CLOUD_PROJECT no arquivo .env")
    return p


@cache
def cliente(location: str | None = None) -> genai.Client:
    """Cliente Gemini (Vertex AI) autenticado com a sua conta."""
    creds, _ = _credenciais()
    return genai.Client(
        vertexai=True,
        project=projeto(),
        location=location or os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        credentials=creds,
    )


def config[C: BaseModel](tipo: type[C] = types.GenerateContentConfig, **campos: Any) -> C:
    """Monta qualquer config do SDK já com a etiqueta do participante e timeout HTTP padrão.

    Ex.: config(temperature=0.2)
         config(response_mime_type="application/json")
    """
    labels = {**campos.pop("labels", {}), **rotulos()}  # a etiqueta do participante não pode ser sobrescrita
    if tipo is types.GenerateContentConfig and "http_options" not in campos:
        campos["http_options"] = types.HttpOptions(timeout=90_000)
    return tipo(labels=labels, **campos)


# --------------------------------------------------------------------------- capacidades


def gerar_texto(conteudo: Any, *, modelo: str | None = None, **opcoes: Any) -> str:
    """Gemini multimodal: texto, imagem, áudio ou vídeo + instrução → texto."""
    r = cliente().models.generate_content(
        model=modelo or MODELOS["texto"], contents=conteudo, config=config(**opcoes)
    )
    return texto_da_resposta(r)


def texto_da_resposta(resposta: types.GenerateContentResponse) -> str:
    """Junta só as partes de texto da resposta (ignora raciocínio, áudio e outras mídias)."""
    partes = []
    for cand in resposta.candidates or []:
        for parte in (cand.content.parts if cand.content else None) or []:
            if parte.text and not parte.thought:
                partes.append(parte.text)
    return "".join(partes)


# Tipos que o Gemini espera. O palpite padrão do Python erra em alguns formatos
# (ex.: .m4a vira audio/mp4a-latm, .webm gravado no navegador vira video/webm).
_TIPOS = {
    ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".webm": "audio/webm",
    ".ogg": "audio/ogg", ".flac": "audio/flac", ".aac": "audio/aac",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".mp4": "video/mp4", ".mov": "video/mov", ".pdf": "application/pdf",
}


def arquivo(caminho: str | Path, mime_type: str | None = None) -> types.Part:
    """Lê um arquivo local (imagem, áudio, vídeo, PDF) como parte do pedido.

    Para um vídeo .webm (e não áudio), informe mime_type="video/webm".
    """
    import mimetypes

    caminho = Path(caminho)
    mime = (
        mime_type
        or _TIPOS.get(caminho.suffix.lower())
        or mimetypes.guess_type(caminho.name)[0]
        or "application/octet-stream"
    )
    return types.Part.from_bytes(data=caminho.read_bytes(), mime_type=mime)


def transcrever(caminho_audio: str | Path, *, instrucao: str = "Transcreva este áudio em português.") -> str:
    """Gemini Transcribe: fala → texto."""
    return gerar_texto([arquivo(caminho_audio), instrucao], modelo=MODELOS["transcricao"])


def _midias(resposta: types.GenerateContentResponse) -> list[types.Blob]:
    blobs = []
    for cand in resposta.candidates or []:
        for parte in (cand.content.parts if cand.content else None) or []:
            if parte.inline_data and parte.inline_data.data:
                blobs.append(parte.inline_data)
    return blobs


def conversa_imagem(*, modelo: str | None = None, **opcoes: Any):
    """Nano Banana em modo conversa: crie, peça ajustes, refine.

    chat = conversa_imagem()
    r = chat.send_message("Descrição da imagem...")
    salvar_midias(r, "saida/imagem")
    """
    opcoes.setdefault("response_modalities", ["TEXT", "IMAGE"])
    return cliente().chats.create(model=modelo or MODELOS["imagem"], config=config(**opcoes))


def gerar_imagem(prompt: Any, destino: str | Path, **opcoes: Any) -> list[Path]:
    """Nano Banana: um pedido → imagem(ns) salva(s) em `destino` (sem extensão)."""
    opcoes.setdefault("response_modalities", ["TEXT", "IMAGE"])
    r = cliente().models.generate_content(model=MODELOS["imagem"], contents=prompt, config=config(**opcoes))
    return salvar_midias(r, destino)


def salvar_midias(resposta: types.GenerateContentResponse, destino: str | Path) -> list[Path]:
    import mimetypes

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    salvos = []
    for i, blob in enumerate(_midias(resposta)):
        ext = mimetypes.guess_extension(blob.mime_type or "") or ".bin"
        p = destino.with_name(f"{destino.name}{'' if i == 0 else f'-{i}'}{ext}")
        p.write_bytes(blob.data)
        salvos.append(p)
    return salvos


def gerar_video_omni(
    pedido: str,
    destino: str | Path,
    *,
    anterior: str | None = None,
    duracao_s: int = 4,
    resolucao: str = "720p",
    proporcao: str = "16:9",
    espera_max_s: int = 600,
) -> tuple[str, list[Path]]:
    """Gemini Omni: gera um vídeo, ou edita o anterior por conversa.

    O Omni não usa generate_content: ele roda na Interactions API.
      id1, _ = gerar_video_omni("Descrição da cena...", "saida/v1")
      id2, _ = gerar_video_omni("Ajuste: ...", "saida/v2", anterior=id1)
    Devolve (id da interação, arquivos salvos). Guarde o id para o próximo pedido de edição.
    """
    import base64

    cli = cliente()
    inter = cli.interactions.create(
        model=MODELOS["omni"],
        background=True,
        input=[{"type": "text", "text": pedido}],
        response_format=[{
            "type": "video", "delivery": "inline",
            "aspect_ratio": proporcao, "resolution": resolucao, "duration": f"{duracao_s}s",
        }],
        generation_config={"video_config": {"task": "edit" if anterior else "text_to_video"}},
        labels=rotulos(),
        **({"previous_interaction_id": anterior} if anterior else {}),
    )
    inicio = time.time()
    while str(inter.status).lower().endswith("in_progress"):
        if time.time() - inicio > espera_max_s:
            raise TimeoutError(f"Omni não terminou em {espera_max_s}s (interação {inter.id})")
        time.sleep(10)
        inter = cli.interactions.get(id=inter.id)
    dados = inter.model_dump(exclude_none=True, mode="json")
    if not str(inter.status).lower().endswith("completed"):
        raise RuntimeError(f"Omni terminou como {inter.status}: {dados.get('errors')}")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    salvos = []
    for passo in dados.get("steps") or []:
        for item in passo.get("content") or []:
            if item.get("type") == "video" and item.get("data"):
                p = destino.with_name(f"{destino.name}{'' if not salvos else f'-{len(salvos)}'}.mp4")
                p.write_bytes(base64.b64decode(item["data"]))
                salvos.append(p)
    return inter.id, salvos


if __name__ == "__main__":
    print("conta:   ", conta())
    print("projeto: ", projeto())
    print("rótulos: ", rotulos())
