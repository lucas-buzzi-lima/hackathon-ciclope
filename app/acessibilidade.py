"""Auditoria técnica e determinística de acessibilidade (WCAG AA) para slides.

Responsabilidade da Pessoa 1 (Arthur — Task 1.2).
Consome `SlideExtraido` de `app/extrator.py` e gera `AlertaAcessibilidade` de `app/schemas.py`.
"""

from __future__ import annotations

from app.extrator import RGB, SlideExtraido
from app.schemas import AlertaAcessibilidade

_PENALIDADE_SEVERIDADE = {
    "alta": 25,
    "media": 12,
    "baixa": 5,
}


def _canal_linear(c: int) -> float:
    s = max(0.0, min(1.0, c / 255.0))
    if s <= 0.04045:
        return s / 12.92
    return ((s + 0.055) / 1.055) ** 2.4


def luminancia_relativa(rgb: RGB) -> float:
    """Calcula a luminância relativa W3C (0.0 a 1.0) de uma cor RGB."""
    r, g, b = rgb
    return (
        0.2126 * _canal_linear(r)
        + 0.7152 * _canal_linear(g)
        + 0.0722 * _canal_linear(b)
    )


def razao_contraste(cor_texto: RGB, cor_fundo: RGB) -> float:
    """Calcula a razão de contraste WCAG (1.0 a 21.0) entre texto e fundo."""
    l1 = luminancia_relativa(cor_texto)
    l2 = luminancia_relativa(cor_fundo)
    clara = max(l1, l2)
    escura = min(l1, l2)
    return (clara + 0.05) / (escura + 0.05)


def _rgb_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def auditar_slide(slide: SlideExtraido) -> list[AlertaAcessibilidade]:
    """Executa auditoria determinística de acessibilidade em um slide extraído."""
    alertas: list[AlertaAcessibilidade] = []

    # 1. Tamanho mínimo de fonte (legibilidade em sala de aula)
    if slide.menor_fonte_pt is not None:
        if slide.menor_fonte_pt < 14.0:
            alertas.append(
                AlertaAcessibilidade(
                    tipo="fonte_pequena",
                    severidade="alta",
                    mensagem=(
                        f"Menor fonte detectada: {slide.menor_fonte_pt:g}pt "
                        "(mínimo recomendado: 18pt para leitura em sala de aula)."
                    ),
                )
            )
        elif slide.menor_fonte_pt < 18.0:
            alertas.append(
                AlertaAcessibilidade(
                    tipo="fonte_pequena",
                    severidade="media",
                    mensagem=(
                        f"Fonte abaixo do ideal: {slide.menor_fonte_pt:g}pt "
                        "(recomendado mínimo 18pt para projeção)."
                    ),
                )
            )

    # 2. Contraste WCAG AA (3:1 para texto grande >= 18pt ou >= 14pt negrito; 4.5:1 para texto normal)
    pior_razao: float | None = None
    pior_par: tuple[RGB, RGB] | None = None
    pior_minimo: float = 4.5
    pior_deficit: float = 0.0
    for entrada in slide.pares_cores:
        if len(entrada) >= 4:
            cor_txt, cor_bg, tam_pt, negrito = entrada[0], entrada[1], entrada[2], bool(entrada[3])
        else:
            cor_txt, cor_bg, tam_pt, negrito = entrada[0], entrada[1], None, False
        eh_grande = tam_pt is not None and (tam_pt >= 18.0 or (tam_pt >= 14.0 and negrito))
        minimo_wcag = 3.0 if eh_grande else 4.5
        razao = razao_contraste(cor_txt, cor_bg)
        deficit = minimo_wcag - razao
        if deficit > 0 and (pior_razao is None or deficit > pior_deficit):
            pior_razao = razao
            pior_par = (cor_txt, cor_bg)
            pior_minimo = minimo_wcag
            pior_deficit = deficit

    if pior_razao is not None and pior_par is not None:
        cor_txt, cor_bg = pior_par
        alertas.append(
            AlertaAcessibilidade(
                tipo="contraste",
                severidade="alta",
                mensagem=(
                    f"Baixo contraste entre texto ({_rgb_hex(cor_txt)}) e fundo ({_rgb_hex(cor_bg)}): "
                    f"razão {pior_razao:.1f}:1 (mínimo WCAG AA: {pior_minimo:.1f}:1)."
                ),
            )
        )

    # 3. Excesso de texto / sobrecarga cognitiva
    qtd_topicos = len(slide.topicos)
    if slide.total_palavras > 80 or qtd_topicos > 7:
        alertas.append(
            AlertaAcessibilidade(
                tipo="excesso_texto",
                severidade="media",
                mensagem=(
                    f"Slide denso ({slide.total_palavras} palavras e {qtd_topicos} tópicos; "
                    "recomendado até 80 palavras e 7 tópicos)."
                ),
            )
        )

    # 4. Imagens sem texto alternativo (alt-text)
    sem_alt = sum(1 for img in slide.imagens if not img.alt.strip())
    if sem_alt > 0:
        plural = "imagem sem texto alternativo" if sem_alt == 1 else "imagens sem texto alternativo"
        alertas.append(
            AlertaAcessibilidade(
                tipo="sem_alt_text",
                severidade="alta",
                mensagem=f"{sem_alt} {plural} (alt-text) para leitores de tela.",
            )
        )

    # 5. Slide sem título identificável (navegação por leitores de tela)
    if not slide.tem_titulo:
        alertas.append(
            AlertaAcessibilidade(
                tipo="sem_titulo",
                severidade="media",
                mensagem="Slide sem título identificável, dificultando a navegação por leitores de tela.",
            )
        )

    return alertas


def calcular_score(alertas_por_slide: list[list[AlertaAcessibilidade]]) -> int:
    """Calcula um score geral de acessibilidade (0 a 100) para o deck."""
    if not alertas_por_slide:
        return 100

    scores_slides: list[int] = []
    for alertas in alertas_por_slide:
        penalidade = sum(_PENALIDADE_SEVERIDADE.get(a.severidade, 0) for a in alertas)
        scores_slides.append(max(0, 100 - penalidade))

    return round(sum(scores_slides) / len(scores_slides))


def auditar_deck(
    slides: list[SlideExtraido],
) -> tuple[dict[str, list[AlertaAcessibilidade]], int]:
    """Audita todos os slides de um deck e retorna (mapa {slide_id: alertas}, score_0_100)."""
    mapa: dict[str, list[AlertaAcessibilidade]] = {}
    lista_alertas: list[list[AlertaAcessibilidade]] = []

    for slide in slides:
        alertas = auditar_slide(slide)
        mapa[slide.id] = alertas
        lista_alertas.append(alertas)

    return mapa, calcular_score(lista_alertas)
