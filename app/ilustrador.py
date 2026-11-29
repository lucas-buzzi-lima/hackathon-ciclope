"""Helpers seguros para caminhos e slugs de imagens enviadas pelo professor em `saida/`."""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SAIDA_DIR = BASE_DIR / "saida"


def _slug_seguro(texto: str) -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]+", "_", texto or "slide").strip("_")
    return (limpo or "slide")[:40]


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
