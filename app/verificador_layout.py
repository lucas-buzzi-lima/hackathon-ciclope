"""Verificação de transbordo horizontal e vertical de texto em caixas de slide (Item 2.5).

Roda em todos os slides (originais mantidos, atualizados e novos) e sob demanda
sempre que o professor edita texto ou tamanho da fonte.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Dimensões úteis das caixas no slide 16:9 (13.333 x 7.5 in)
LARGURA_TITULO_IN = 10.4
ALTURA_TITULO_IN = 1.15
LARGURA_CORPO_SEM_IMG_IN = 11.2
LARGURA_CORPO_COM_IMG_IN = 6.2
ALTURA_CORPO_IN = 4.45

FONTE_TITULO_REC_MIN = 36
FONTE_TITULO_REC_MAX = 44
FONTE_CORPO_REC_MIN = 24
FONTE_CORPO_REC_MAX = 28
FONTE_MINIMA_ABSOLUTA = 18


@dataclass
class ResultadoLayout:
    transborda: bool
    transborda_horizontal: bool
    transborda_vertical: bool
    fonte_corpo_sugerida_pt: int | None
    sugerir_dividir: bool
    aviso_fonte_pequena: bool
    mensagem: str


def _largura_media_char_in(tamanho_pt: int) -> float:
    # Aproximação conservadora para fontes sans-serif (Calibri/Arial): ~0.52 * em
    return (tamanho_pt / 72.0) * 0.52


def _altura_linha_in(tamanho_pt: int, espacamento: float = 1.25) -> float:
    return (tamanho_pt / 72.0) * espacamento


def _medir_corpo(topicos: list[str], tamanho_pt: int, largura_in: float) -> tuple[bool, bool, float]:
    """Retorna (transborda_horizontal, transborda_vertical, altura_total_in)."""
    char_w = _largura_media_char_in(tamanho_pt)
    chars_por_linha = max(12, int(largura_in / char_w))
    altura_linha = _altura_linha_in(tamanho_pt, 1.25)
    espaco_apos_bullet_in = 12.0 / 72.0  # space_after ~ 12pt

    transborda_h = False
    altura_total = 0.0

    for item in topicos:
        txt = f"•  {item.strip()}"
        if not item.strip():
            continue
        # Checa transbordo horizontal por palavra indivisível maior que a largura da caixa
        for palavra in txt.split():
            if len(palavra) * char_w > largura_in * 1.02:
                transborda_h = True
        # Quebra de linhas por palavras
        linhas = 1
        col = 0
        for palavra in txt.split():
            tam = len(palavra)
            if col == 0:
                col = tam
            elif col + 1 + tam <= chars_por_linha:
                col += 1 + tam
            else:
                linhas += 1
                col = tam
            if col > chars_por_linha:
                extras = math.ceil(col / chars_por_linha) - 1
                linhas += extras
                col = col % chars_por_linha
        altura_total += (linhas * altura_linha) + espaco_apos_bullet_in

    transborda_v = altura_total > ALTURA_CORPO_IN
    return transborda_h, transborda_v, altura_total


def verificar_transbordo_slide(
    titulo: str,
    topicos: list[str],
    *,
    tamanho_titulo_pt: int = 36,
    tamanho_corpo_pt: int = 24,
    tem_imagem: bool = False,
) -> ResultadoLayout:
    """Verifica se título e tópicos cabem na caixa do slide, sugerindo redução de fonte ou divisão."""
    largura_corpo = LARGURA_CORPO_COM_IMG_IN if tem_imagem else LARGURA_CORPO_SEM_IMG_IN
    aviso_pequena = tamanho_corpo_pt < FONTE_MINIMA_ABSOLUTA or tamanho_titulo_pt < FONTE_MINIMA_ABSOLUTA

    # Checa título
    char_w_tit = _largura_media_char_in(tamanho_titulo_pt)
    chars_tit = max(10, int(LARGURA_TITULO_IN / char_w_tit))
    linhas_tit = max(1, math.ceil(len((titulo or "").strip()) / chars_tit))
    tit_transborda_v = (linhas_tit * _altura_linha_in(tamanho_titulo_pt, 1.15)) > ALTURA_TITULO_IN

    # Checa corpo
    itens = [t.strip() for t in (topicos or []) if t and t.strip()]
    transborda_h, transborda_v, _ = _medir_corpo(itens, tamanho_corpo_pt, largura_corpo)
    transborda_v = transborda_v or tit_transborda_v

    if not transborda_h and not transborda_v:
        msg = "Pode ficar ilegível em projeção (abaixo de 18pt)." if aviso_pequena else "Texto cabe na caixa."
        return ResultadoLayout(
            transborda=False,
            transborda_horizontal=False,
            transborda_vertical=False,
            fonte_corpo_sugerida_pt=None,
            sugerir_dividir=False,
            aviso_fonte_pequena=aviso_pequena,
            mensagem=msg,
        )

    # Tenta reduzir a fonte do corpo até o mínimo recomendado (18pt)
    fonte_cabivel: int | None = None
    for cand_pt in range(min(tamanho_corpo_pt - 1, 28), FONTE_MINIMA_ABSOLUTA - 1, -1):
        h_c, v_c, _ = _medir_corpo(itens, cand_pt, largura_corpo)
        if not h_c and not v_c and not tit_transborda_v:
            fonte_cabivel = cand_pt
            break

    if fonte_cabivel is not None:
        return ResultadoLayout(
            transborda=True,
            transborda_horizontal=transborda_h,
            transborda_vertical=transborda_v,
            fonte_corpo_sugerida_pt=fonte_cabivel,
            sugerir_dividir=False,
            aviso_fonte_pequena=aviso_pequena,
            mensagem=f"Texto não cabe na caixa em {tamanho_corpo_pt}pt — reduzido para {fonte_cabivel}pt.",
        )

    return ResultadoLayout(
        transborda=True,
        transborda_horizontal=transborda_h,
        transborda_vertical=transborda_v,
        fonte_corpo_sugerida_pt=FONTE_MINIMA_ABSOLUTA,
        sugerir_dividir=True,
        aviso_fonte_pequena=aviso_pequena,
        mensagem="Texto não cabe na caixa mesmo em 18pt — sugerimos dividir em 2 slides ou resumir.",
    )
