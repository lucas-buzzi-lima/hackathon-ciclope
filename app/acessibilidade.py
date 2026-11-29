"""Auditoria técnica e determinística de acessibilidade (WCAG 2.2 A / AA / AAA) para slides.

Consome `SlideExtraido` de `app/extrator.py` e gera `AlertaAcessibilidade` de `app/schemas.py`
respeitando o `PerfilAcessibilidade` definido em `app/niveis_wcag.py`.
"""

from __future__ import annotations

import re
from typing import Literal

from app.extrator import RGB, SlideExtraido
from app.niveis_wcag import (
    CRITERIOS_WCAG,
    NIVEIS,
    PerfilAcessibilidade,
    obter_perfil,
)
from app.schemas import AlertaAcessibilidade

_PENALIDADE_SEVERIDADE = {
    "alta": 25,
    "media": 12,
    "baixa": 5,
}

_ORDEM_NIVEL: dict[str, int] = {"A": 1, "AA": 2, "AAA": 3}

_SUFIXO_TITULO_RE = re.compile(
    r"(?:\s*\((?:continua[çc][ãa]o|\d+\s*/\s*\d+)\))+\s*$",
    re.IGNORECASE,
)

_TEXTOS_LINK_GENERICOS = {
    "aqui",
    "clique",
    "clique aqui",
    "acesse",
    "acesse aqui",
    "saiba mais",
    "leia mais",
    "veja mais",
    "veja aqui",
    "ver mais",
    "mais",
    "link",
    "este link",
    "neste link",
    "url",
    "site",
    "página",
    "pagina",
    "here",
    "click here",
    "read more",
    "learn more",
    "more",
}

_URL_TEXTO_RE = re.compile(r"^(?:https?://|www\.)\S+$", re.IGNORECASE)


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


def _resolver_perfil(perfil: PerfilAcessibilidade | str | None) -> PerfilAcessibilidade:
    if isinstance(perfil, PerfilAcessibilidade):
        return perfil
    return obter_perfil(perfil)


def _normalizar_titulo_dedup(titulo: str) -> str:
    limpo = re.sub(r"\s+", " ", (titulo or "").strip().lower())
    # Slides divididos com sufixo explícito '(1/2)', '(2/2)', '(continuação)' não são tratados como duplicata entre si
    if _SUFIXO_TITULO_RE.search(limpo):
        return ""
    return limpo


def _link_eh_nao_descritivo(texto: str, url: str) -> bool:
    t = re.sub(r"\s+", " ", (texto or "").strip()).strip(" .,:;!?-–—")
    if not t:
        return True
    if t.lower() in _TEXTOS_LINK_GENERICOS:
        return True
    if _URL_TEXTO_RE.match(t):
        return True
    u_limpa = (url or "").strip().lower().rstrip("/")
    if u_limpa and t.lower().rstrip("/") == u_limpa:
        return True
    return False


def auditar_slide(
    slide: SlideExtraido,
    perfil: PerfilAcessibilidade | str | None = None,
) -> list[AlertaAcessibilidade]:
    """Executa auditoria determinística de acessibilidade em um slide extraído."""
    p = _resolver_perfil(perfil)
    alertas: list[AlertaAcessibilidade] = []

    # 1. Tamanho mínimo de fonte (heurística do Lúmen para projeção; não é critério WCAG)
    if slide.menor_fonte_pt is not None:
        piso_pt = float(p.fonte_min_corpo_pt)
        if slide.menor_fonte_pt < 14.0:
            alertas.append(
                AlertaAcessibilidade(
                    tipo="fonte_pequena",
                    severidade="alta",
                    mensagem=(
                        f"Menor fonte detectada: {slide.menor_fonte_pt:g}pt "
                        f"(recomendação do Lúmen para projeção: mínimo {p.fonte_min_corpo_pt}pt; "
                        "a WCAG não fixa tamanho mínimo)."
                    ),
                    criterio=None,
                    nivel=None,
                    verificacao="automatica",
                )
            )
        elif slide.menor_fonte_pt < piso_pt:
            alertas.append(
                AlertaAcessibilidade(
                    tipo="fonte_pequena",
                    severidade="media",
                    mensagem=(
                        f"Fonte abaixo do ideal: {slide.menor_fonte_pt:g}pt "
                        f"(recomendação do Lúmen para projeção: mínimo {p.fonte_min_corpo_pt}pt; "
                        "a WCAG não fixa tamanho mínimo)."
                    ),
                    criterio=None,
                    nivel=None,
                    verificacao="automatica",
                )
            )

    # 2. Contraste WCAG (A: informativo recomendado a partir do AA; AA: 1.4.3; AAA: 1.4.6)
    min_normal = p.contraste_normal if p.contraste_normal is not None else 4.5
    min_grande = p.contraste_grande if p.contraste_grande is not None else 3.0
    pior_razao: float | None = None
    pior_par: tuple[RGB, RGB] | None = None
    pior_minimo: float = min_normal
    pior_deficit: float = 0.0
    for entrada in slide.pares_cores:
        if len(entrada) >= 4:
            cor_txt, cor_bg, tam_pt, negrito = entrada[0], entrada[1], entrada[2], bool(entrada[3])
        else:
            cor_txt, cor_bg, tam_pt, negrito = entrada[0], entrada[1], None, False
        eh_grande = tam_pt is not None and (tam_pt >= 18.0 or (tam_pt >= 14.0 and negrito))
        minimo_wcag = min_grande if eh_grande else min_normal
        razao = razao_contraste(cor_txt, cor_bg)
        deficit = minimo_wcag - razao
        if deficit > 0 and (pior_razao is None or deficit > pior_deficit):
            pior_razao = razao
            pior_par = (cor_txt, cor_bg)
            pior_minimo = minimo_wcag
            pior_deficit = deficit

    if pior_razao is not None and pior_par is not None:
        cor_txt, cor_bg = pior_par
        if p.contraste_normal is None:
            alertas.append(
                AlertaAcessibilidade(
                    tipo="contraste",
                    severidade="baixa",
                    mensagem=(
                        f"Baixo contraste entre texto ({_rgb_hex(cor_txt)}) e fundo ({_rgb_hex(cor_bg)}): "
                        f"razão {pior_razao:.1f}:1 — recomendado (exigido a partir do AA: {pior_minimo:.1f}:1)."
                    ),
                    criterio="1.4.3",
                    nivel="AA",
                    verificacao="automatica",
                )
            )
        else:
            crit_contraste = "1.4.6" if p.nivel == "AAA" else "1.4.3"
            alertas.append(
                AlertaAcessibilidade(
                    tipo="contraste",
                    severidade="alta",
                    mensagem=(
                        f"Baixo contraste entre texto ({_rgb_hex(cor_txt)}) e fundo ({_rgb_hex(cor_bg)}): "
                        f"razão {pior_razao:.1f}:1 (mínimo WCAG {p.nivel}: {pior_minimo:.1f}:1)."
                    ),
                    criterio=crit_contraste,
                    nivel=p.nivel,
                    verificacao="automatica",
                )
            )

    # 3. Excesso de texto / sobrecarga cognitiva (heurística do Lúmen; não é critério WCAG)
    qtd_topicos = len(slide.topicos)
    if slide.total_palavras > p.max_palavras or qtd_topicos > p.max_topicos:
        alertas.append(
            AlertaAcessibilidade(
                tipo="excesso_texto",
                severidade="media",
                mensagem=(
                    f"Slide denso ({slide.total_palavras} palavras e {qtd_topicos} tópicos; "
                    f"recomendação do Lúmen: até {p.max_palavras} palavras e {p.max_topicos} tópicos — "
                    "heurística para projeção, não critério WCAG)."
                ),
                criterio=None,
                nivel=None,
                verificacao="automatica",
            )
        )

    # 4. Imagens sem texto alternativo (alt-text) — WCAG 1.1.1 (A)
    sem_alt = sum(1 for img in slide.imagens if not img.alt.strip())
    if sem_alt > 0:
        plural = "imagem sem texto alternativo" if sem_alt == 1 else "imagens sem texto alternativo"
        alertas.append(
            AlertaAcessibilidade(
                tipo="sem_alt_text",
                severidade="alta",
                mensagem=f"{sem_alt} {plural} (alt-text) para leitores de tela.",
                criterio="1.1.1",
                nivel="A",
                verificacao="automatica",
            )
        )

    # 5. Slide sem título identificável — WCAG 2.4.2 (A)
    if not slide.tem_titulo:
        alertas.append(
            AlertaAcessibilidade(
                tipo="sem_titulo",
                severidade="media",
                mensagem="Slide sem título identificável, dificultando a navegação por leitores de tela.",
                criterio="2.4.2",
                nivel="A",
                verificacao="automatica",
            )
        )

    # 6. Links não descritivos ou URLs cruas visíveis — WCAG 2.4.4 (A) e 2.4.9 (AAA)
    links_ruins = [
        (txt or url) for txt, url in slide.links if _link_eh_nao_descritivo(txt, url)
    ]
    urls_cruas = list(slide.urls_cruas)
    if urls_cruas or links_ruins:
        detalhes: list[str] = []
        if urls_cruas:
            detalhes.append(f"{len(urls_cruas)} URL(s) crua(s) visível(is)")
        if links_ruins:
            detalhes.append(f"{len(links_ruins)} link(s) com texto não descritivo")
        resumo_links = " e ".join(detalhes)
        alertas.append(
            AlertaAcessibilidade(
                tipo="link_nao_descritivo",
                severidade="media",
                mensagem=(
                    f"Detectado {resumo_links}. Use texto descritivo que indique o destino do link."
                ),
                criterio="2.4.4",
                nivel="A",
                verificacao="automatica",
            )
        )
        if p.nivel == "AAA":
            alertas.append(
                AlertaAcessibilidade(
                    tipo="link_nao_descritivo",
                    severidade="media",
                    mensagem=(
                        f"No nível AAA (2.4.9), o texto do link sozinho deve identificar o destino ({resumo_links})."
                    ),
                    criterio="2.4.9",
                    nivel="AAA",
                    verificacao="automatica",
                )
            )

    # 7. Possível imagem de texto — WCAG 1.4.5 (AA) / 1.4.9 (AAA), verificação manual
    if not p.permite_imagem_de_texto and slide.possivel_imagem_de_texto:
        crit_img = "1.4.9" if p.nivel == "AAA" else "1.4.5"
        alertas.append(
            AlertaAcessibilidade(
                tipo="imagem_de_texto",
                severidade="baixa",
                mensagem=(
                    "Possível imagem contendo texto (heurística). "
                    "Verifique manualmente se há texto em imagem que deveria ser texto real no slide."
                ),
                criterio=crit_img,
                nivel=p.nivel,
                verificacao="manual",
            )
        )

    # 8. Critério 1.4.8 (AAA) — Apresentação visual
    if p.entrelinha_min > 1.0 and slide.entrelinhas:
        menor_entrelinha = min(slide.entrelinhas)
        if menor_entrelinha < p.entrelinha_min:
            sufixo_imp = (
                " — valor não definido no slide; considerado espaçamento simples (1,0)."
                if slide.entrelinha_implicita and menor_entrelinha == 1.0
                else "."
            )
            alertas.append(
                AlertaAcessibilidade(
                    tipo="entrelinha",
                    severidade="media",
                    mensagem=(
                        f"Entrelinha de {menor_entrelinha:g}× abaixo do mínimo WCAG AAA ({p.entrelinha_min:g}×){sufixo_imp}"
                    ),
                    criterio="1.4.8",
                    nivel="AAA",
                    verificacao="automatica",
                )
            )

    if p.espaco_paragrafo_fator is not None and slide.espacos_paragrafo:
        menor_espaco = min(slide.espacos_paragrafo)
        if menor_espaco < p.espaco_paragrafo_fator:
            sufixo_imp_sp = (
                " — valor não definido no slide; considerado espaçamento simples (1,0)."
                if slide.espaco_paragrafo_implicito and menor_espaco == 0.0
                else "."
            )
            alertas.append(
                AlertaAcessibilidade(
                    tipo="entrelinha",
                    severidade="media",
                    mensagem=(
                        f"Espaço entre parágrafos ({menor_espaco:g}× entrelinha) abaixo do mínimo WCAG AAA "
                        f"({p.espaco_paragrafo_fator:g}×){sufixo_imp_sp}"
                    ),
                    criterio="1.4.8",
                    nivel="AAA",
                    verificacao="automatica",
                )
            )

    if not p.permite_justificado and slide.tem_texto_justificado:
        alertas.append(
            AlertaAcessibilidade(
                tipo="texto_justificado",
                severidade="media",
                mensagem="Texto justificado detectado; o nível WCAG AAA recomenda alinhamento à esquerda.",
                criterio="1.4.8",
                nivel="AAA",
                verificacao="automatica",
            )
        )

    if (
        p.max_chars_linha is not None
        and slide.max_chars_linha_estimado is not None
        and slide.max_chars_linha_estimado > p.max_chars_linha
    ):
        alertas.append(
            AlertaAcessibilidade(
                tipo="linha_longa",
                severidade="media",
                mensagem=(
                    f"Linha estimada com {slide.max_chars_linha_estimado} caracteres "
                    f"(máximo WCAG AAA: {p.max_chars_linha} caracteres por linha)."
                ),
                criterio="1.4.8",
                nivel="AAA",
                verificacao="automatica",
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
    perfil: PerfilAcessibilidade | str | None = None,
) -> tuple[dict[str, list[AlertaAcessibilidade]], int]:
    """Audita todos os slides de um deck e retorna (mapa {slide_id: alertas}, score_0_100)."""
    p = _resolver_perfil(perfil)
    mapa: dict[str, list[AlertaAcessibilidade]] = {}

    for slide in slides:
        mapa[slide.id] = auditar_slide(slide, perfil=p)

    # Regra de deck: títulos duplicados — WCAG 2.4.6 (AA), ignorando sufixos "(1/2)" e "(continuação)"
    if _ORDEM_NIVEL[p.nivel] >= _ORDEM_NIVEL["AA"]:
        grupos_titulo: dict[str, list[SlideExtraido]] = {}
        for slide in slides:
            chave = _normalizar_titulo_dedup(slide.titulo)
            if chave:
                grupos_titulo.setdefault(chave, []).append(slide)
        for slides_dup in grupos_titulo.values():
            if len(slides_dup) > 1:
                nums = ", ".join(str(s.numero) for s in slides_dup)
                for s in slides_dup:
                    mapa[s.id].append(
                        AlertaAcessibilidade(
                            tipo="titulo_duplicado",
                            severidade="media",
                            mensagem=(
                                f"Título repetido nos slides {nums} ('{s.titulo}'). "
                                "Use títulos únicos e descritivos (WCAG 2.4.6)."
                            ),
                            criterio="2.4.6",
                            nivel="AA",
                            verificacao="automatica",
                        )
                    )

    lista_alertas = [mapa[s.id] for s in slides]
    return mapa, calcular_score(lista_alertas)


def calcular_nivel_atingido(
    slides: list[SlideExtraido],
) -> Literal["nenhum", "A", "AA", "AAA"]:
    """Executa os 3 perfis e devolve o maior nível sem falha em critério automático.

    Critérios manuais e de IA não reprovam o nível automático, mas também não
    contam como verificados automaticamente.
    """
    if not slides:
        return "AAA"

    atingido: Literal["nenhum", "A", "AA", "AAA"] = "nenhum"
    for nv in NIVEIS:
        limite = _ORDEM_NIVEL[nv]
        mapa, _ = auditar_deck(slides, perfil=nv)
        falhou = False
        for alertas in mapa.values():
            for a in alertas:
                if a.verificacao != "automatica" or not a.criterio:
                    continue
                crit = CRITERIOS_WCAG.get(a.criterio)
                if crit is None or crit.verificacao != "automatica":
                    continue
                nivel_alerta = a.nivel or crit.nivel
                if _ORDEM_NIVEL[nivel_alerta] <= limite:
                    falhou = True
                    break
            if falhou:
                break
        if falhou:
            break
        atingido = nv

    return atingido
