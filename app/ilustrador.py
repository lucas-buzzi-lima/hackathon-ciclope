"""Geração sob demanda de ilustrações didáticas por slide via Nano Banana 2 (`app/ia.py`).

Regra do produto: nunca gera imagens automaticamente — apenas quando o professor clica
explicitamente em "Gerar ilustração com IA".
"""

from __future__ import annotations

import re
import urllib.parse
import uuid
from pathlib import Path

from app import ia
from app.schemas import IlustrarRequest, IlustrarResponse

BASE_DIR = Path(__file__).resolve().parent.parent
SAIDA_DIR = BASE_DIR / "saida"
SAIDA_ILUSTRACOES = SAIDA_DIR / "ilustracoes"

_ESTILOS_TEMA = {
    "pucpr": "paleta institucional acadêmica (bordô #8B1E3F, fundo claro limpo, detalhes cinza escuro)",
    "academico_pucpr": "paleta institucional acadêmica (bordô #8B1E3F, fundo claro limpo, detalhes cinza escuro)",
    "moderno_claro": "estilo editorial moderno, fundo branco/gelo, azul profissional (#0F4C81) e linhas limpas",
    "alto_contraste": "alto contraste WCAG AAA, fundo escuro (#000000), traços nítidos em branco e amarelo (#FFD700)",
}


def _slug_seguro(texto: str) -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]+", "_", texto or "slide").strip("_")
    return (limpo or "slide")[:40]


def montar_prompt_ilustracao(req: IlustrarRequest) -> str:
    estilo = _ESTILOS_TEMA.get(req.tema, _ESTILOS_TEMA["pucpr"])
    topicos_txt = "; ".join(t.strip() for t in req.topicos[:5] if t.strip())
    return (
        "Crie uma ilustração didática limpa e minimalista para um slide universitário da PUCPR. "
        f"Tema do slide: '{req.titulo}'. "
        f"Conceitos principais: {topicos_txt or 'conceito central do título'}. "
        f"Estilo visual: {estilo}. "
        "Formato vetorial/flat acadêmico, excelente legibilidade, sem parágrafos longos nem texto poluído."
    )


def gerar_ilustracao_slide(req: IlustrarRequest) -> IlustrarResponse:
    """Gera 1 ilustração didática via Nano Banana 2 (app/ia.py) e devolve URL + alt-text."""
    SAIDA_ILUSTRACOES.mkdir(parents=True, exist_ok=True)

    nome_base = f"{_slug_seguro(req.sessao_id)}_{_slug_seguro(req.slide_id)}_{uuid.uuid4().hex[:6]}"
    destino = SAIDA_ILUSTRACOES / nome_base
    prompt = montar_prompt_ilustracao(req)

    arquivos = ia.gerar_imagem(prompt, destino)
    if not arquivos:
        raise RuntimeError("O modelo de imagem não retornou nenhuma mídia.")

    arquivo = arquivos[0]
    alt_text = f"Ilustração didática sobre {req.titulo}."
    return IlustrarResponse(
        slide_id=req.slide_id,
        ilustracao_url=f"/saida/ilustracoes/{arquivo.name}",
        ilustracao_alt=alt_text,
    )


def resolver_caminho_ilustracao(ilustracao_url: str | None) -> Path | None:
    """Resolve `/saida/<subcaminho>` (ilustrações IA, uploads do professor e imagens extraídas)
    para um caminho local seguro dentro de `saida/`, bloqueando path traversal."""
    if not ilustracao_url:
        return None
    limpa = urllib.parse.unquote(ilustracao_url.split("?", 1)[0]).strip()
    if not limpa.startswith("/saida/"):
        return None
    relativo = limpa[len("/saida/"):].lstrip("/")
    if not relativo:
        return None
    base = SAIDA_DIR.resolve()
    candidato = (base / relativo).resolve()
    try:
        candidato.relative_to(base)
    except ValueError:
        return None
    return candidato if candidato.is_file() else None
