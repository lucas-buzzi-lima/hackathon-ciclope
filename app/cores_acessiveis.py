"""Ajuste de cores para contraste WCAG e perfis de geração por nível (A, AA, AAA)."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass

from app.acessibilidade import luminancia_relativa, razao_contraste

RGB = tuple[int, int, int]


@dataclass(frozen=True)
class PerfilWCAG:
    """Parâmetros de geração acessível para um nível WCAG (A, AA ou AAA)."""

    nivel: str
    contraste_normal: float
    contraste_grande: float
    fonte_titulo_min_pt: int
    fonte_corpo_min_pt: int
    fonte_rodape_min_pt: int
    entrelinha: float
    espaco_apos_paragrafo_pt: int
    max_topicos_slide: int
    alinhar_esquerda: bool
    max_chars_linha: int | None
    criar_secoes: bool


PERFIS_WCAG: dict[str, PerfilWCAG] = {
    "A": PerfilWCAG(
        nivel="A",
        contraste_normal=3.0,
        contraste_grande=3.0,
        fonte_titulo_min_pt=26,
        fonte_corpo_min_pt=18,
        fonte_rodape_min_pt=12,
        entrelinha=1.2,
        espaco_apos_paragrafo_pt=14,
        max_topicos_slide=7,
        alinhar_esquerda=False,
        max_chars_linha=None,
        criar_secoes=False,
    ),
    "AA": PerfilWCAG(
        nivel="AA",
        contraste_normal=4.5,
        contraste_grande=3.0,
        fonte_titulo_min_pt=28,
        fonte_corpo_min_pt=18,
        fonte_rodape_min_pt=14,
        entrelinha=1.5,
        espaco_apos_paragrafo_pt=16,
        max_topicos_slide=6,
        alinhar_esquerda=True,
        max_chars_linha=None,
        criar_secoes=False,
    ),
    "AAA": PerfilWCAG(
        nivel="AAA",
        contraste_normal=7.0,
        contraste_grande=4.5,
        fonte_titulo_min_pt=32,
        fonte_corpo_min_pt=20,
        fonte_rodape_min_pt=14,
        entrelinha=1.5,
        espaco_apos_paragrafo_pt=22,
        max_topicos_slide=5,
        alinhar_esquerda=True,
        max_chars_linha=80,
        criar_secoes=True,
    ),
}

NIVEL_PADRAO = "AA"


def normalizar_nivel_wcag(nivel: str | None) -> str:
    chave = (nivel or NIVEL_PADRAO).strip().upper()
    if chave not in PERFIS_WCAG:
        raise ValueError(f"Nível WCAG inválido: '{nivel}'. Use 'A', 'AA' ou 'AAA'.")
    return chave


def obter_perfil_wcag(nivel: str | None = None) -> PerfilWCAG:
    """Retorna o perfil WCAG correspondente ao nível solicitado ('A', 'AA' ou 'AAA')."""
    return PERFIS_WCAG[normalizar_nivel_wcag(nivel)]


def _hls_para_rgb(h: float, l_val: float, s: float) -> RGB:
    r, g, b = colorsys.hls_to_rgb(h, max(0.0, min(1.0, l_val)), max(0.0, min(1.0, s)))
    return (
        max(0, min(255, int(round(r * 255)))),
        max(0, min(255, int(round(g * 255)))),
        max(0, min(255, int(round(b * 255)))),
    )


def ajustar_cor_para_contraste(cor: RGB, fundo: RGB, alvo: float) -> RGB:
    """Escurece ou clareia `cor` mantendo o matiz (HSL) até atingir `alvo` contra `fundo`.

    - Se `cor` já atende `razao_contraste(cor, fundo) >= alvo`, devolve `cor` inalterada.
    - Caso contrário, busca por bissecção na luminosidade (L) mantendo o matiz (H) e
      a saturação (S) originais para obter a cor mais próxima que atinja o contraste alvo.
    """
    if alvo <= 1.0 or razao_contraste(cor, fundo) >= alvo:
        return cor

    h, l_orig, s = colorsys.rgb_to_hls(cor[0] / 255.0, cor[1] / 255.0, cor[2] / 255.0)
    lum_fundo = luminancia_relativa(fundo)

    # Avalia se escurecer (L -> 0) ou clarear (L -> 1) atinge o contraste alvo
    c_preto = razao_contraste((0, 0, 0), fundo)
    c_branco = razao_contraste((255, 255, 255), fundo)

    direcoes: list[str] = []
    if lum_fundo >= 0.18:
        direcoes = ["escurecer", "clarear"]
    else:
        direcoes = ["clarear", "escurecer"]

    melhor_cor: RGB | None = None
    melhor_contraste = razao_contraste(cor, fundo)

    for direcao in direcoes:
        if direcao == "escurecer":
            if c_preto < alvo:
                if c_preto > melhor_contraste:
                    melhor_contraste = c_preto
                    melhor_cor = (0, 0, 0)
                continue
            lo, hi = 0.0, l_orig
            candidata = (0, 0, 0)
            for _ in range(28):
                mid = (lo + hi) / 2.0
                rgb_mid = _hls_para_rgb(h, mid, s)
                if razao_contraste(rgb_mid, fundo) >= alvo:
                    candidata = rgb_mid
                    lo = mid  # tenta ficar o mais próximo possível de l_orig
                else:
                    hi = mid
            return candidata
        else:
            if c_branco < alvo:
                if c_branco > melhor_contraste:
                    melhor_contraste = c_branco
                    melhor_cor = (255, 255, 255)
                continue
            lo, hi = l_orig, 1.0
            candidata = (255, 255, 255)
            for _ in range(28):
                mid = (lo + hi) / 2.0
                rgb_mid = _hls_para_rgb(h, mid, s)
                if razao_contraste(rgb_mid, fundo) >= alvo:
                    candidata = rgb_mid
                    hi = mid  # tenta ficar o mais próximo possível de l_orig
                else:
                    lo = mid
            return candidata

    return melhor_cor if melhor_cor is not None else ((0, 0, 0) if c_preto >= c_branco else (255, 255, 255))
