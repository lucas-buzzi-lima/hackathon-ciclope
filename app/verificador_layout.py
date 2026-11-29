"""Verificação de transbordo horizontal e vertical de texto em caixas de slide (Item 2.5).

Roda em todos os slides (originais mantidos, atualizados e novos) e sob demanda
sempre que o professor edita texto ou tamanho da fonte.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.cores_acessiveis import obter_perfil_wcag

# Dimensões úteis das caixas no slide 16:9 (13.333 x 7.5 in), já descontando padding interno
LARGURA_TITULO_IN = 10.2
ALTURA_TITULO_IN = 1.1
LARGURA_CORPO_SEM_IMG_IN = 10.8
LARGURA_CORPO_COM_IMG_IN = 5.9
ALTURA_CORPO_IN = 4.05

_MARCADOR_INICIO_RE = re.compile(r"^[\s]*(?:[•\-\*–—·]+|\d+[\.\)])[\s]*")
_SUFIXO_PARTE_RE = re.compile(
    r"(?:\s*\((?:continua[çc][ãa]o|\d+\s*/\s*\d+)\))+\s*$",
    re.IGNORECASE,
)


def limpar_sufixo_parte(titulo: str) -> str:
    """Remove sufixos acumulados como '(2/2) (continuação)' para manter título limpo."""
    return _SUFIXO_PARTE_RE.sub("", (titulo or "").strip()).strip() or (titulo or "").strip()


def formatar_titulo_parte(titulo: str, parte: int, total_partes: int) -> str:
    """Formata título padronizado 'Título (1/2)', 'Título (2/2)' sem acumular sufixos."""
    base = limpar_sufixo_parte(titulo)
    if total_partes <= 1:
        return base
    return f"{base} ({parte}/{total_partes})"


def ajustar_titulo_para_area(
    titulo: str,
    largura_in: float,
    tamanho_desejado_pt: int,
    *,
    min_pt: int = 26,
    max_linhas: int = 2,
) -> tuple[str, int, int, float]:
    """Calcula a melhor fonte para o título caber sem colidir com elementos abaixo.

    Prioriza 1 linha reduzindo a fonte até 28pt; se precisar de 2 linhas, retorna a altura
    exata necessária para deslocar linha decorativa e card proporcionalmente.
    Retorna: (titulo_final, fonte_pt, num_linhas, altura_in).
    """
    txt = (titulo or "").strip()
    if not txt:
        return "", tamanho_desejado_pt, 1, _altura_linha_in(tamanho_desejado_pt, 1.18)

    def _contar_linhas(texto: str, pt: int) -> int:
        char_w = _largura_media_char_in(pt) * 1.04  # títulos em negrito são levemente mais largos
        chars_linha = max(10, int(largura_in / char_w))
        linhas = 1
        col = 0
        for palavra in texto.split():
            tam = len(palavra)
            if col == 0:
                col = tam
            elif col + 1 + tam <= chars_linha:
                col += 1 + tam
            else:
                linhas += 1
                col = tam
            if col > chars_linha:
                linhas += math.ceil(col / chars_linha) - 1
                col = col % chars_linha
        return linhas

    # 1) Tenta caber em 1 linha reduzindo até 28pt
    piso_uma_linha = max(min_pt, 28)
    for pt in range(tamanho_desejado_pt, piso_uma_linha - 1, -2):
        if _contar_linhas(txt, pt) == 1:
            return txt, pt, 1, _altura_linha_in(pt, 1.18)

    # 2) Tenta caber em até max_linhas (2 linhas) reduzindo até min_pt
    for pt in range(min(tamanho_desejado_pt, 32), min_pt - 1, -2):
        linhas = _contar_linhas(txt, pt)
        if linhas <= max_linhas:
            return txt, pt, linhas, linhas * _altura_linha_in(pt, 1.18)

    # 3) Encurta sem perder o sentido se ultrapassar max_linhas mesmo na fonte mínima
    char_w = _largura_media_char_in(min_pt) * 1.04
    max_chars = max(24, int((largura_in / char_w) * max_linhas) - 3)
    encurtado = txt[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…" if len(txt) > max_chars else txt
    linhas = min(max_linhas, _contar_linhas(encurtado, min_pt))
    return encurtado, min_pt, linhas, linhas * _altura_linha_in(min_pt, 1.18)


def limpar_marcador_e_nivel(texto: str) -> tuple[str, int]:
    """Remove marcadores duplicados no início do tópico e identifica se é subitem (nível 1)."""
    bruto = str(texto or "")
    eh_sub = bruto.startswith(("  ", "\t")) or bool(re.match(r"^\s*[•\-\*–—·]\s*[•\-\*–—·]", bruto))
    limpo = bruto.strip()
    # Remove múltiplos marcadores consecutivos ("• • ", "- ", "* ", "– ", "· ")
    anterior = None
    while limpo != anterior:
        anterior = limpo
        limpo = _MARCADOR_INICIO_RE.sub("", limpo).strip()
    return limpo, (1 if eh_sub else 0)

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
    # Aproximação conservadora para Calibri/Arial evitando corte nas bordas
    pt = max(1, int(tamanho_pt))
    return (pt / 72.0) * 0.56


def _altura_linha_in(tamanho_pt: int, espacamento: float = 1.32) -> float:
    pt = max(1, int(tamanho_pt))
    return (pt / 72.0) * espacamento


def _medir_corpo(topicos: list[str], tamanho_pt: int, largura_in: float) -> tuple[bool, bool, float]:
    """Retorna (transborda_horizontal, transborda_vertical, altura_total_in)."""
    char_w = _largura_media_char_in(tamanho_pt)
    chars_por_linha = max(10, int(largura_in / char_w))
    altura_linha = _altura_linha_in(tamanho_pt, 1.32)
    espaco_apos_bullet_in = 14.0 / 72.0  # space_after = 14pt

    transborda_h = False
    altura_total = 0.0

    for item in topicos:
        limpo, nivel = limpar_marcador_e_nivel(item)
        if not limpo:
            continue
        larg_efetiva = max(2.0, largura_in - (0.45 if nivel == 1 else 0.0))
        chars_linha_item = max(10, int(larg_efetiva / char_w))
        txt = f"•  {limpo}"
        for palavra in txt.split():
            if len(palavra) * char_w > larg_efetiva * 1.02:
                transborda_h = True
        linhas = 1
        col = 0
        for palavra in txt.split():
            tam = len(palavra)
            if col == 0:
                col = tam
            elif col + 1 + tam <= chars_linha_item:
                col += 1 + tam
            else:
                linhas += 1
                col = tam
            if col > chars_linha_item:
                extras = math.ceil(col / chars_linha_item) - 1
                linhas += extras
                col = col % chars_linha_item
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
    nivel_wcag: str | None = None,
) -> ResultadoLayout:
    """Verifica se título e tópicos cabem na caixa do slide, sugerindo redução de fonte ou divisão."""
    perfil = obter_perfil_wcag(nivel_wcag) if nivel_wcag is not None else None
    piso_fonte = perfil.fonte_corpo_min_pt if perfil is not None else FONTE_MINIMA_ABSOLUTA
    largura_corpo = LARGURA_CORPO_COM_IMG_IN if tem_imagem else LARGURA_CORPO_SEM_IMG_IN
    aviso_pequena = tamanho_corpo_pt < piso_fonte or tamanho_titulo_pt < FONTE_MINIMA_ABSOLUTA

    # Checa título usando a mesma lógica de ajuste (até 2 linhas com redução até 26pt nunca exige dividir o corpo!)
    _, tam_tit_ef, linhas_tit, _ = ajustar_titulo_para_area(titulo or "", LARGURA_TITULO_IN, tamanho_titulo_pt)
    tit_transborda_v = linhas_tit > 2

    # Checa corpo
    itens = [t.rstrip() for t in (topicos or []) if t and t.strip()]
    excede_topicos_perfil = perfil is not None and len(itens) > perfil.max_topicos_slide
    transborda_h, transborda_v, _ = _medir_corpo(itens, tamanho_corpo_pt, largura_corpo)
    transborda_v = transborda_v or tit_transborda_v

    if not transborda_h and not transborda_v and not excede_topicos_perfil:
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

    if excede_topicos_perfil and perfil is not None:
        return ResultadoLayout(
            transborda=True,
            transborda_horizontal=transborda_h,
            transborda_vertical=transborda_v,
            fonte_corpo_sugerida_pt=max(piso_fonte, tamanho_corpo_pt),
            sugerir_dividir=True,
            aviso_fonte_pequena=aviso_pequena,
            mensagem=(
                f"Slide com {len(itens)} tópicos excede o limite do perfil WCAG {perfil.nivel} "
                f"({perfil.max_topicos_slide} tópicos) — sugerimos dividir em mais slides."
            ),
        )

    # Tenta reduzir a fonte do corpo até o mínimo recomendado (piso_fonte)
    fonte_cabivel: int | None = None
    for cand_pt in range(min(tamanho_corpo_pt - 1, 28), piso_fonte - 1, -1):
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
        fonte_corpo_sugerida_pt=piso_fonte,
        sugerir_dividir=True,
        aviso_fonte_pequena=aviso_pequena,
        mensagem=f"Texto não cabe na caixa mesmo em {piso_fonte}pt — sugerimos dividir em 2 slides ou resumir.",
    )


def calcular_fonte_recomendada_slide(
    titulo: str,
    topicos: list[str],
    *,
    tem_imagem: bool = False,
) -> tuple[int, int]:
    """Calcula automaticamente (titulo_pt, corpo_pt) recomendados que cabem sem transbordar."""
    largura_corpo = LARGURA_CORPO_COM_IMG_IN if tem_imagem else LARGURA_CORPO_SEM_IMG_IN
    itens = [t.rstrip() for t in (topicos or []) if t and t.strip()]

    # Título: tenta 40pt -> 36pt -> 32pt
    titulo_pt = 36
    for cand_t in (40, 36, 32):
        char_w = _largura_media_char_in(cand_t)
        chars = max(10, int(LARGURA_TITULO_IN / char_w))
        linhas = max(1, math.ceil(len((titulo or "").strip()) / chars))
        if (linhas * _altura_linha_in(cand_t, 1.15)) <= ALTURA_TITULO_IN:
            titulo_pt = cand_t
            break

    # Corpo: tenta 26pt -> 24pt -> ... -> 18pt
    corpo_pt = FONTE_MINIMA_ABSOLUTA
    for cand_c in (26, 24, 22, 20, 18):
        h_ov, v_ov, _ = _medir_corpo(itens, cand_c, largura_corpo)
        if not h_ov and not v_ov:
            corpo_pt = cand_c
            break

    return titulo_pt, corpo_pt


def dividir_topicos_para_caixa(
    topicos: list[str],
    largura_in: float,
    altura_in: float,
    tamanho_pt: int,
) -> tuple[list[str], list[str]]:
    """Separa os tópicos que cabem na caixa e os excedentes, evitando sobrar 1 item isolado."""
    itens = [t.rstrip() for t in (topicos or []) if t and t.strip()]
    if not itens:
        return [], []

    _, _, altura_tudo = _medir_corpo(itens, tamanho_pt, max(2.5, largura_in))
    if altura_tudo <= max(1.2, altura_in):
        return itens, []

    # Se não cabe tudo e há >= 4 itens, divide de forma equilibrada (ex.: 6 -> 3+3, nunca 5+1)
    cabem: list[str] = []
    sobram: list[str] = []
    for idx, item in enumerate(itens):
        teste = cabem + [item]
        _, _, altura_usada = _medir_corpo(teste, tamanho_pt, max(2.5, largura_in))
        if altura_usada <= max(1.2, altura_in) or not cabem:
            cabem.append(item)
        else:
            sobram = itens[idx:]
            break

    # Equilibra quando sobram poucos itens (ex.: 5+1 -> 3+3) se a segunda metade também couber
    if sobram and len(cabem) - len(sobram) >= 2:
        meio = (len(itens) + 1) // 2
        p1, p2 = itens[:meio], itens[meio:]
        _, _, alt1 = _medir_corpo(p1, tamanho_pt, max(2.5, largura_in))
        if alt1 <= max(1.2, altura_in):
            return p1, p2

    return cabem, sobram


def dividir_topicos_equilibrado(
    topicos: list[str],
    largura_in: float,
    altura_in: float,
    tamanho_pt: int,
    *,
    min_pt: int = FONTE_MINIMA_ABSOLUTA,
    priorizar_divisao: bool = True,
    max_topicos: int | None = None,
    nivel_wcag: str | None = None,
) -> tuple[list[list[str]], int]:
    """Divide uma lista de tópicos em blocos equilibrados que cabem na caixa.

    - Quando `max_topicos` ou `nivel_wcag` é informado, divide automaticamente para que
      nenhum slide ultrapasse o limite de tópicos do perfil WCAG.
    - Primeiro verifica se todo o conteúdo cabe no tamanho recomendado (`tamanho_pt`) e
      respeita `max_topicos`.
    - Se não couber e houver >= 4 itens (evitando slide com 1 item isolado), divide
      automaticamente de forma equilibrada (ex.: 6 -> 3+3, 5 -> 3+2, 4 -> 2+2) mantendo
      a fonte recomendada (ou a maior possível >= min_pt).
    - Quebra apenas entre itens inteiros, nunca no meio de uma frase.
    Retorna: (lista_de_blocos, fonte_efetiva_pt).
    """
    if nivel_wcag is not None:
        perfil = obter_perfil_wcag(nivel_wcag)
        if max_topicos is None:
            max_topicos = perfil.max_topicos_slide
        min_pt = max(min_pt, perfil.fonte_corpo_min_pt)
        tamanho_pt = max(tamanho_pt, min_pt)

    itens = [t.rstrip() for t in (topicos or []) if t and t.strip()]
    if not itens:
        return [[]], tamanho_pt

    larg = max(2.5, largura_in)
    alt = max(1.2, altura_in)

    limite_excedido = max_topicos is not None and max_topicos > 0 and len(itens) > max_topicos

    # 1) Cabe inteiro na fonte recomendada e respeita o limite de tópicos do perfil?
    _, _, alt_total = _medir_corpo(itens, tamanho_pt, larg)
    if alt_total <= alt and not limite_excedido:
        return [itens], tamanho_pt

    # 2) Se há <= 3 itens (e não excede limite de tópicos), tenta reduzir fonte até min_pt
    if (len(itens) <= 3 or not priorizar_divisao) and not limite_excedido:
        for cand in range(tamanho_pt - 1, min_pt - 1, -1):
            _, _, a_cand = _medir_corpo(itens, cand, larg)
            if a_cand <= alt:
                return [itens], cand
        if len(itens) <= 2:
            return [itens], min_pt

    # 3) Divide em k partes equilibradas respeitando max_topicos (quando definido)
    k_min = math.ceil(len(itens) / max_topicos) if limite_excedido and max_topicos else 2
    for k in range(max(2, k_min), max(5, k_min + 3)):
        if len(itens) < k:
            break
        if not limite_excedido and len(itens) < k * 2:
            continue
        base_sz = len(itens) // k
        extra = len(itens) % k
        partes: list[list[str]] = []
        pos = 0
        for i in range(k):
            tam = base_sz + (1 if i < extra else 0)
            partes.append(itens[pos : pos + tam])
            pos += tam
        # Prefere manter o tamanho recomendado; se não couber, reduz suavemente até min_pt
        for cand_pt in range(tamanho_pt, min_pt - 1, -1):
            if all(_medir_corpo(p, cand_pt, larg)[2] <= alt for p in partes):
                return partes, cand_pt

    # 4) Se não coube nem em partes com >= 2 itens e não há limite de tópicos, tenta reduzir fonte para 1 slide
    if not limite_excedido:
        for cand in range(tamanho_pt - 1, min_pt - 1, -1):
            _, _, a_cand = _medir_corpo(itens, cand, larg)
            if a_cand <= alt:
                return [itens], cand

    # Fallback: corte progressivo garantindo progresso e limite de tópicos
    blocos: list[list[str]] = []
    restante = list(itens)
    while restante and len(blocos) < 6:
        fatia = restante[:max_topicos] if (max_topicos and max_topicos > 0) else restante
        c, s = dividir_topicos_para_caixa(fatia, larg, alt, min_pt)
        blocos.append(c)
        restante = s + (restante[len(fatia) :] if len(fatia) < len(restante) else [])
    if restante and blocos:
        blocos[-1].extend(restante)
    return blocos, min_pt
