"""Gerador de apresentações PPTX modernas, acessíveis (com logo PUCPR) e preservação de design."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
import unicodedata
import uuid

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches, Pt

from app.acessibilidade import razao_contraste
from app.cores_acessiveis import NIVEL_PADRAO, PerfilWCAG, obter_perfil_wcag
from app.temas import TEMA_PADRAO, TemaSlide, cor_card_tema, obter_tema
from app.verificador_layout import (
    ALTURA_CORPO_IN,
    FONTE_MINIMA_ABSOLUTA,
    LARGURA_CORPO_COM_IMG_IN,
    LARGURA_CORPO_SEM_IMG_IN,
    _largura_media_char_in,
    ajustar_titulo_para_area,
    dividir_topicos_equilibrado,
    dividir_topicos_para_caixa,
    formatar_titulo_parte,
    limpar_marcador_e_nivel,
    limpar_sufixo_parte,
    verificar_transbordo_slide,
)

BASE_DIR = Path(__file__).resolve().parent.parent
LOGO_DIR = BASE_DIR / "logo"

SLIDE_LARGURA = Inches(13.333)
SLIDE_ALTURA = Inches(7.5)

_DECORATIVE_EXT_URI = "{C183D7F6-B498-43B3-948B-1728B52AA6E4}"
_DECORATIVE_NS = "http://schemas.microsoft.com/office/drawing/2017/decorative"
_SECTION_EXT_URI = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
_P14_NS = "http://schemas.microsoft.com/office/powerpoint/2010/main"


def _marcar_decorativo(shape) -> None:
    """Marca uma forma/imagem como decorativa (OOXML Microsoft Accessibility Checker).

    Insere <a:ext uri="{C183D7F6-B498-43B3-948B-1728B52AA6E4}">
    <adec:decorative xmlns:adec="http://schemas.microsoft.com/office/drawing/2017/decorative" val="1"/>
    </a:ext> dentro de <p:cNvPr><a:extLst> e mantém descr vazio.
    """
    el = shape._element
    c_nv_pr = el.find(".//" + qn("p:cNvPr"))
    if c_nv_pr is None:
        return
    c_nv_pr.set("descr", "")
    ext_lst = c_nv_pr.find(qn("a:extLst"))
    if ext_lst is None:
        ext_lst = parse_xml(f"<a:extLst {nsdecls('a')}/>")
        c_nv_pr.append(ext_lst)
    for ext in ext_lst.findall(qn("a:ext")):
        if ext.get("uri") == _DECORATIVE_EXT_URI:
            return
    ext_xml = (
        f'<a:ext {nsdecls("a")} uri="{_DECORATIVE_EXT_URI}">'
        f'<adec:decorative xmlns:adec="{_DECORATIVE_NS}" val="1"/>'
        f"</a:ext>"
    )
    ext_lst.append(parse_xml(ext_xml))


def _aplicar_bullet_nativo(paragraph, *, nivel: int = 0, fonte: str = "Arial") -> None:
    """Aplica lista real do PowerPoint via <a:buChar> em vez de caractere digitado no texto."""
    p_pr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont"):
        existente = p_pr.find(qn(tag))
        if existente is not None:
            p_pr.remove(existente)
    mar_l = 457200 if nivel >= 1 else 228600
    indent = -228600
    p_pr.set("marL", str(mar_l))
    p_pr.set("indent", str(indent))
    char = "◦" if nivel >= 1 else "•"
    p_pr.append(parse_xml(f'<a:buFont {nsdecls("a")} typeface="{fonte}"/>'))
    p_pr.append(parse_xml(f'<a:buChar {nsdecls("a")} char="{char}"/>'))


def _eh_decorativo(shape) -> bool:
    """Retorna True se o shape estiver marcado com adec:decorative val='1'."""
    dec_tag = f"{{{_DECORATIVE_NS}}}decorative"
    for ext in shape._element.findall(".//" + qn("a:ext")):
        if ext.get("uri") == _DECORATIVE_EXT_URI:
            dec = ext.find(dec_tag)
            if dec is not None and dec.get("val") == "1":
                return True
    return False


def _reordenar_sp_tree(
    slide,
    *,
    titulo=None,
    corpo=None,
    imagens: list | None = None,
    rodape=None,
) -> None:
    """Reordena os shapes no spTree para ordem de leitura: título → corpo → imagem → rodapé.

    Shapes decorativos (barras, cards, linhas, fundo) ficam primeiro no spTree para
    permanecerem atrás do conteúdo visualmente e serem ignorados por leitores de tela.
    """
    sp_tree = slide.shapes._spTree
    tags_header = {qn("p:nvGrpSpPr"), qn("p:grpSpPr")}

    decorativos_els = [sh._element for sh in slide.shapes if _eh_decorativo(sh)]
    vistos: set[int] = {id(el) for el in decorativos_els}

    ordenados: list = list(decorativos_els)

    def _adicionar(sh) -> None:
        if sh is None:
            return
        el = sh._element
        if id(el) not in vistos:
            vistos.add(id(el))
            ordenados.append(el)

    _adicionar(titulo)
    if isinstance(corpo, (list, tuple)):
        for c in corpo:
            _adicionar(c)
    else:
        _adicionar(corpo)

    for img in imagens or []:
        _adicionar(img)

    # Qualquer outro shape não decorativo restante (ex.: subtítulo/etiqueta) vai antes do rodapé
    rodape_el_id = id(rodape._element) if rodape is not None else None
    for child in list(sp_tree):
        if child.tag in tags_header:
            continue
        if id(child) not in vistos and id(child) != rodape_el_id:
            vistos.add(id(child))
            ordenados.append(child)

    _adicionar(rodape)

    for el in ordenados:
        if el.getparent() is sp_tree:
            sp_tree.remove(el)
            sp_tree.append(el)


def _definir_idioma_runs(slide, lang: str = "pt-BR") -> None:
    """Garante lang='pt-BR' em todos os runs (<a:rPr>) do slide e das notas."""
    def _aplicar_em_tf(tf) -> None:
        for p in tf.paragraphs:
            for r in p.runs:
                r_pr = r._r.get_or_add_rPr()
                r_pr.set("lang", lang)
            end_rpr = p._p.find(qn("a:endParaRPr"))
            if end_rpr is not None:
                end_rpr.set("lang", lang)

    for sh in slide.shapes:
        if sh.has_text_frame:
            _aplicar_em_tf(sh.text_frame)
    if slide.has_notes_slide:
        _aplicar_em_tf(slide.notes_slide.notes_text_frame)


def _preencher_core_properties(
    prs: Presentation,
    *,
    title: str,
    subject: str = "",
    author: str = "",
    language: str = "pt-BR",
) -> None:
    """Preenche os metadados acessíveis do pacote PPTX (core_properties)."""
    props = prs.core_properties
    props.title = (title or "Apresentação Atualizada").strip()[:255]
    props.subject = (subject or "Material didático acessível — PUCPR").strip()[:255]
    props.author = (author or "Docente PUCPR").strip()[:255]
    props.language = (language or "pt-BR").strip()[:255]


_REF_URL_RE = re.compile(
    r"^(?P<titulo>.+?)\s+[—\-–]\s+(?P<url>https?://\S+?)(?:\s+\((?P<slides>slides?\s+[^)]+)\))?\s*$"
)


def _rgb(cor: tuple[int, int, int]) -> RGBColor:
    return RGBColor(cor[0], cor[1], cor[2])


def _obter_logo_pucpr(tema: TemaSlide) -> Path | None:
    if tema.id == "alto_contraste":
        candidatos = [LOGO_DIR / "pucpr_logo_branco.png", LOGO_DIR / "pucpr_cor.png"]
    else:
        candidatos = [LOGO_DIR / "pucpr_cor.png", LOGO_DIR / "pucpr_cor_preta.png"]
    for c in candidatos:
        if c.is_file():
            return c
    return None


def _cor_card(tema: TemaSlide) -> RGBColor:
    if tema.id == "alto_contraste":
        return RGBColor(18, 22, 32)
    return RGBColor(255, 255, 255)


def _aplicar_fundo(slide, tema: TemaSlide) -> None:
    fundo = slide.background
    preenchimento = fundo.fill
    preenchimento.solid()
    preenchimento.fore_color.rgb = _rgb(tema.cor_fundo)


def _inserir_logo(slide, tema: TemaSlide, *, left, top, height):
    logo = _obter_logo_pucpr(tema)
    if logo:
        pic = slide.shapes.add_picture(str(logo), left, top, height=height)
        pic._element._nvXxPr.cNvPr.set("descr", "Logo institucional da PUCPR")
        return pic
    return None


def _obter_layout_titulo(prs: Presentation):
    """Retorna o layout 'Title Only' (apenas placeholder <p:ph type='title'/>), com fallback seguro."""
    for layout in prs.slide_layouts:
        if (layout.name or "").strip().lower() == "title only":
            return layout
    if len(prs.slide_layouts) > 5:
        candidato = prs.slide_layouts[5]
        if any(
            getattr(ph.placeholder_format, "type", None) == PP_PLACEHOLDER.TITLE
            for ph in candidato.placeholders
        ):
            return candidato
    for layout in prs.slide_layouts:
        tipos = [getattr(ph.placeholder_format, "type", None) for ph in layout.placeholders]
        if PP_PLACEHOLDER.TITLE in tipos and PP_PLACEHOLDER.BODY not in tipos and PP_PLACEHOLDER.OBJECT not in tipos:
            return layout
    return prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[0]


def _criar_slide_com_titulo(prs: Presentation):
    """Cria um slide usando layout com placeholder real de título (<p:ph type='title'/>)."""
    return prs.slides.add_slide(_obter_layout_titulo(prs))


def _configurar_placeholder_titulo(slide, left, top, width, height):
    """Posiciona e retorna o placeholder real de título (<p:ph type='title'/>) do slide.

    Caso o layout herdado não possua placeholder de título, cria uma caixa de texto e
    injeta <p:ph type='title'/> em <p:nvPr> para que leitores de tela e o Verificador
    de Acessibilidade do PowerPoint reconheçam o título do slide.
    """
    titulo_shape = slide.shapes.title
    if titulo_shape is None:
        titulo_shape = slide.shapes.add_textbox(left, top, width, height)
        nv_pr = titulo_shape._element.nvSpPr.nvPr
        if nv_pr.find(qn("p:ph")) is None:
            nv_pr.append(parse_xml(f'<p:ph {nsdecls("p")} type="title"/>'))
    else:
        titulo_shape.left = left
        titulo_shape.top = top
        titulo_shape.width = width
        titulo_shape.height = height
    return titulo_shape


def _adicionar_capa(
    prs: Presentation,
    titulo: str,
    subtitulo: str,
    tema: TemaSlide,
    *,
    nome_materia: str = "",
    nome_professor: str = "",
    turma_codigo: str = "",
) -> None:
    slide = _criar_slide_com_titulo(prs)
    _aplicar_fundo(slide, tema)

    # Faixa lateral institucional
    faixa = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.55), SLIDE_ALTURA
    )
    faixa.fill.solid()
    faixa.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    faixa.line.fill.background()
    _marcar_decorativo(faixa)

    # Filete dourado decorativo
    filete = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(0), Inches(0.08), SLIDE_ALTURA
    )
    filete.fill.solid()
    filete.fill.fore_color.rgb = RGBColor(184, 138, 30) if tema.id == "academico_pucpr" else _rgb(tema.cor_borda)
    filete.line.fill.background()
    _marcar_decorativo(filete)

    # Logo oficial da PUCPR no topo direito
    logo_pic = _inserir_logo(slide, tema, left=Inches(10.35), top=Inches(0.55), height=Inches(0.95))

    # Nome da matéria + turma no topo esquerdo
    caixa_mat = None
    etiqueta_materia = " · ".join(p for p in [nome_materia.strip(), turma_codigo.strip()] if p)
    if etiqueta_materia:
        caixa_mat = slide.shapes.add_textbox(Inches(1.2), Inches(1.25), Inches(8.8), Inches(0.5))
        p_mat = caixa_mat.text_frame.paragraphs[0]
        p_mat.text = etiqueta_materia.upper()
        p_mat.font.name = tema.fonte_corpo
        p_mat.font.size = Pt(14)
        p_mat.font.bold = True
        p_mat.font.color.rgb = _rgb(tema.cor_destaque)

    caixa_titulo = _configurar_placeholder_titulo(
        slide, Inches(1.2), Inches(1.95), Inches(10.8), Inches(2.6)
    )
    tf_titulo = caixa_titulo.text_frame
    tf_titulo.clear()
    tf_titulo.word_wrap = True
    p_titulo = tf_titulo.paragraphs[0]
    p_titulo.text = titulo or "Apresentação Atualizada"
    p_titulo.font.name = tema.fonte_titulo
    p_titulo.font.size = Pt(tema.tamanho_capa_titulo)
    p_titulo.font.bold = True
    p_titulo.font.color.rgb = _rgb(tema.cor_titulo)

    # Linha divisória
    div = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.2), Inches(4.75), Inches(2.2), Inches(0.06))
    div.fill.solid()
    div.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    div.line.fill.background()
    _marcar_decorativo(div)

    linhas_meta: list[str] = []
    linha_rodape_capa = " · ".join(
        p for p in [nome_materia.strip(), f"Prof. {nome_professor.strip()}" if nome_professor.strip() else ""] if p
    )
    if linha_rodape_capa:
        linhas_meta.append(linha_rodape_capa)
    elif subtitulo.strip():
        linhas_meta.append(subtitulo.strip())

    caixa_sub = None
    if linhas_meta:
        caixa_sub = slide.shapes.add_textbox(Inches(1.2), Inches(5.05), Inches(10.8), Inches(1.4))
        tf_sub = caixa_sub.text_frame
        tf_sub.word_wrap = True
        for i, linha in enumerate(linhas_meta):
            p_sub = tf_sub.paragraphs[0] if i == 0 else tf_sub.add_paragraph()
            p_sub.text = linha
            p_sub.space_after = Pt(6)
            p_sub.font.name = tema.fonte_corpo
            p_sub.font.size = Pt(tema.tamanho_capa_subtitulo if i == 0 else max(16, tema.tamanho_capa_subtitulo - 4))
            p_sub.font.bold = i == 0 and bool(nome_professor.strip())
            p_sub.font.color.rgb = _rgb(tema.cor_texto)

    corpos_capa = [c for c in (caixa_mat, caixa_sub) if c is not None]
    _reordenar_sp_tree(
        slide,
        titulo=caixa_titulo,
        corpo=corpos_capa,
        imagens=[logo_pic] if logo_pic is not None else [],
    )
    _definir_idioma_runs(slide)


def _formatar_lista_slides_ref(nums: list[int]) -> str:
    unicos = sorted(set(nums))
    if not unicos:
        return ""
    if len(unicos) == 1:
        return f"slide {unicos[0]}"
    if len(unicos) == 2:
        return f"slides {unicos[0]} e {unicos[1]}"
    return "slides " + ", ".join(str(n) for n in unicos[:-1]) + f" e {unicos[-1]}"


def _formatar_notas(slide_dados: dict) -> str:
    linhas: list[str] = []
    notas = (slide_dados.get("notas") or "").strip()
    if notas:
        linhas.append(notas)

    alteracoes = slide_dados.get("alteracoes") or []
    a_conferir: list[str] = []
    if alteracoes:
        for idx_a, alt in enumerate(alteracoes, start=1):
            if not isinstance(alt, dict):
                continue
            cat = str(alt.get("categoria") or "atualização").strip()
            motivo_a = str(alt.get("motivo") or "").strip()
            cab = f"Alteração {idx_a} ({cat})"
            if motivo_a:
                linhas.append(f"{cab}: {motivo_a}")
            else:
                linhas.append(f"{cab}:")
            refs_a = alt.get("referencias") or []
            for ref in refs_a:
                if not isinstance(ref, dict):
                    linhas.append(f"  - {str(ref).strip()}")
                    continue
                titulo = (ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
                url = (ref.get("url") or "").strip()
                tipo = str(ref.get("tipo") or "").strip()
                trecho = str(ref.get("trecho_evidencia") or "").strip()
                item_txt = f"{titulo} — {url}" if url else titulo
                if trecho:
                    item_txt = f"{item_txt} | Trecho: {trecho}"
                if tipo == "verificacao_manual":
                    a_conferir.append(f"{item_txt} ({cab})")
                else:
                    linhas.append(f"  - {item_txt}")
            if not alt.get("verificada", True) and not any(
                isinstance(r, dict) and r.get("tipo") == "verificacao_manual" for r in refs_a
            ):
                a_conferir.append(f"{cab}: {motivo_a or 'confirmar atualização manualmente'}")
    else:
        motivo = (slide_dados.get("motivo") or "").strip()
        if motivo:
            linhas.append(f"Motivo da atualização: {motivo}")

        referencias = slide_dados.get("referencias") or slide_dados.get("fontes") or []
        comprovadas: list[str] = []
        for ref in referencias:
            if isinstance(ref, dict):
                titulo = (ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
                url = (ref.get("url") or "").strip()
                tipo = str(ref.get("tipo") or "").strip()
                item_txt = f"{titulo}: {url}" if url else titulo
                if tipo == "verificacao_manual":
                    a_conferir.append(item_txt)
                else:
                    comprovadas.append(item_txt)
            else:
                comprovadas.append(str(ref).strip())

        if comprovadas:
            linhas.append("Referências:")
            for item in comprovadas:
                linhas.append(f"- {item}")

    if a_conferir:
        linhas.append("A conferir pelo professor:")
        vistos_ac: set[str] = set()
        for item in a_conferir:
            if item not in vistos_ac:
                vistos_ac.add(item)
                linhas.append(f"- {item}")
    elif slide_dados.get("verificacao_manual"):
        linhas.append("A conferir pelo professor: confirmar dado/fonte manualmente.")

    return "\n".join(linhas)


def _aplicar_notas(slide, texto_notas: str) -> None:
    if not texto_notas:
        return
    notes_slide = slide.notes_slide
    notes_slide.notes_text_frame.text = texto_notas


_FORMATOS_PPTX_NATIVOS = {"PNG", "JPEG", "GIF", "BMP", "TIFF"}


def _preparar_imagem_para_pptx(
    imagem_origem: str | Path | bytes,
) -> tuple[BytesIO | str, int, int]:
    """Abre a imagem, converte formatos não suportados pelo python-pptx (ex.: WEBP) para PNG
    e retorna (stream_ou_caminho, largura_px, altura_px)."""
    if isinstance(imagem_origem, (bytes, bytearray)):
        raw_bytes = bytes(imagem_origem)
        with Image.open(BytesIO(raw_bytes)) as im:
            w, h = im.size
            fmt = (im.format or "").upper()
            if fmt in _FORMATOS_PPTX_NATIVOS:
                return BytesIO(raw_bytes), w, h
            out = BytesIO()
            im.convert("RGBA" if "A" in im.getbands() else "RGB").save(out, format="PNG")
            out.seek(0)
            return out, w, h

    caminho = Path(str(imagem_origem))
    with Image.open(caminho) as im:
        w, h = im.size
        fmt = (im.format or "").upper()
        if fmt in _FORMATOS_PPTX_NATIVOS:
            return str(caminho), w, h
        out = BytesIO()
        im.convert("RGBA" if "A" in im.getbands() else "RGB").save(out, format="PNG")
        out.seek(0)
        return out, w, h


def _adicionar_imagem_com_alt_text(
    slide,
    imagem_origem: str | Path | bytes,
    alt_text: str,
    *,
    left=Inches(7.75),
    top=Inches(1.85),
    width=Inches(4.75),
    max_height=Inches(4.65),
):
    stream, img_w, img_h = _preparar_imagem_para_pptx(imagem_origem)
    max_w_emu = int(width)
    max_h_emu = int(max_height) if max_height is not None else None

    if max_h_emu and img_w > 0 and img_h > 0:
        escala = min(max_w_emu / img_w, max_h_emu / img_h)
        w_final = max(1, int(round(img_w * escala)))
        h_final = max(1, int(round(img_h * escala)))
        left_final = int(left) + (max_w_emu - w_final) // 2
        top_final = int(top) + (max_h_emu - h_final) // 2
        pic = slide.shapes.add_picture(stream, left_final, top_final, width=w_final, height=h_final)
    else:
        pic = slide.shapes.add_picture(stream, left, top, width=width)

    if alt_text:
        pic._element._nvXxPr.cNvPr.set("descr", alt_text)
    return pic


def _preencher_paragrafos_limpos(
    tf,
    itens: list[str],
    tema: TemaSlide,
    tamanho_pt: int,
    cor_rgb: RGBColor,
    *,
    eh_referencias: bool = False,
    perfil: PerfilWCAG | None = None,
) -> None:
    """Insere tópicos como lista real (<a:buChar>), sem marcadores digitados, aplicando recuo e desativando autofit.

    Quando `eh_referencias=True`, referências com URL são inseridas como hyperlink com texto descritivo.
    """
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    piso_pt = perfil.fonte_corpo_min_pt if perfil is not None else FONTE_MINIMA_ABSOLUTA
    entrelinha = perfil.entrelinha if perfil is not None else 1.2
    espaco_padrao = perfil.espaco_apos_paragrafo_pt if perfil is not None else 14
    alinhar_esq = perfil.alinhar_esquerda if perfil is not None else True

    idx_p = 0
    for bruto in itens:
        texto, nivel = limpar_marcador_e_nivel(bruto)
        if not texto:
            continue
        p = tf.paragraphs[0] if idx_p == 0 else tf.add_paragraph()
        idx_p += 1
        p.level = nivel
        if alinhar_esq:
            p.alignment = PP_ALIGN.LEFT
        _aplicar_bullet_nativo(p, nivel=nivel, fonte=tema.fonte_corpo)
        p.space_after = Pt(max(12, espaco_padrao - 2) if nivel == 1 else espaco_padrao)
        p.line_spacing = entrelinha
        tam_item = Pt(max(piso_pt, tamanho_pt - (1 if nivel == 1 else 0)))

        m_ref = _REF_URL_RE.match(texto) if eh_referencias else None
        if m_ref:
            titulo_ref = m_ref.group("titulo").strip()
            url_ref = m_ref.group("url").strip()
            slides_lbl = (m_ref.group("slides") or "").strip()

            run_link = p.add_run()
            run_link.text = titulo_ref
            run_link.hyperlink.address = url_ref
            run_link.font.name = tema.fonte_corpo
            run_link.font.size = tam_item
            run_link.font.underline = True
            run_link.font.color.rgb = _rgb(tema.cor_destaque)

            if slides_lbl:
                run_suf = p.add_run()
                run_suf.text = f" ({slides_lbl})"
                run_suf.font.name = tema.fonte_corpo
                run_suf.font.size = tam_item
                run_suf.font.color.rgb = cor_rgb
        else:
            p.text = texto
            p.font.name = tema.fonte_corpo
            p.font.size = tam_item
            p.font.color.rgb = cor_rgb


def _dimensoes_slide_in(prs: Presentation) -> tuple[float, float]:
    return (prs.slide_width / 914400.0, prs.slide_height / 914400.0)


def _normalizar_chave_dedup(texto: str) -> str:
    sem_acento = "".join(
        ch for ch in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", sem_acento).strip()


def _deduplicar_slides_exportacao(slides: list[dict]) -> list[dict]:
    """Remove slides duplicados com título e conteúdo idênticos (ou quase idênticos)."""
    vistos: set[tuple[str, str]] = set()
    saida: list[dict] = []
    for s in slides:
        if s.get("decisao") == "descartado":
            continue
        tit = _normalizar_chave_dedup(str(s.get("titulo") or ""))
        topicos = s.get("topicos") or []
        if isinstance(topicos, str):
            topicos = [l for l in topicos.splitlines() if l.strip()]
        corpo = _normalizar_chave_dedup(" ".join(limpar_marcador_e_nivel(str(t))[0] for t in topicos))
        chave = (tit, corpo)
        if (tit or corpo) and chave in vistos:
            continue
        if tit or corpo:
            vistos.add(chave)
        saida.append(s)
    return saida


def _clamp_formas_ao_slide(slide, slide_w_in: float, slide_h_in: float) -> None:
    """Garante que toda forma fique dentro dos limites do slide (left>=0, top>=0, right<=W, bottom<=H)."""
    w_emu = int(round(slide_w_in * 914400))
    h_emu = int(round(slide_h_in * 914400))
    for sh in slide.shapes:
        try:
            left = int(sh.left)
            top = int(sh.top)
            width = int(sh.width)
            height = int(sh.height)
        except Exception:
            continue

        if left < 0:
            left = 0
        if top < 0:
            top = 0

        if width > w_emu or height > h_emu:
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE and width > 0 and height > 0:
                escala = min(w_emu / width, h_emu / height)
                width = int(round(width * escala))
                height = int(round(height * escala))
                left = max(0, (w_emu - width) // 2)
                top = max(0, (h_emu - height) // 2)
            else:
                width = min(width, w_emu)
                height = min(height, h_emu)

        if left + width > w_emu:
            if width <= w_emu:
                left = max(0, w_emu - width)
            else:
                left = 0
                width = w_emu
        if top + height > h_emu:
            if height <= h_emu:
                top = max(0, h_emu - height)
            else:
                top = 0
                height = h_emu

        sh.left = left
        sh.top = top
        sh.width = max(1, width)
        sh.height = max(1, height)


def _adicionar_imagem_contain(slide, imagem_bytes: bytes, slide_w_in: float, slide_h_in: float):
    """Insere imagem de página/fundo escalada com contain para nunca vazar das bordas do slide."""
    with Image.open(BytesIO(imagem_bytes)) as im:
        iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return slide.shapes.add_picture(BytesIO(imagem_bytes), Inches(0), Inches(0), width=Inches(slide_w_in), height=Inches(slide_h_in))
    ratio_img = iw / ih
    ratio_slide = slide_w_in / slide_h_in
    if abs(ratio_img - ratio_slide) < 0.015:
        w_in, h_in = slide_w_in, slide_h_in
        left_in, top_in = 0.0, 0.0
    elif ratio_img > ratio_slide:
        w_in = slide_w_in
        h_in = slide_w_in / ratio_img
        left_in = 0.0
        top_in = (slide_h_in - h_in) / 2.0
    else:
        h_in = slide_h_in
        w_in = slide_h_in * ratio_img
        left_in = (slide_w_in - w_in) / 2.0
        top_in = 0.0
    return slide.shapes.add_picture(BytesIO(imagem_bytes), Inches(left_in), Inches(top_in), width=Inches(w_in), height=Inches(h_in))


def verificar_colisoes_slide(slide, slide_w_in: float, slide_h_in: float) -> list[str]:
    """Verifica colisões de bounding box entre caixas de texto e TODAS as outras formas do slide.

    Ignora formas de fundo que envolvem completamente a caixa de texto (ex.: card branco,
    faixa de fundo, imagem de fundo cheia).
    """
    avisos: list[str] = []
    shapes_info: list[tuple[int, object, tuple[float, float, float, float], bool]] = []
    for idx, sh in enumerate(slide.shapes):
        try:
            bb = _bbox_shape_in(sh)
        except Exception:
            continue
        eh_texto = bool(sh.has_text_frame and sh.text_frame.text.strip())
        shapes_info.append((idx, sh, bb, eh_texto))

    def _area(bb: tuple[float, float, float, float]) -> float:
        return max(0.0, bb[2] - bb[0]) * max(0.0, bb[3] - bb[1])

    def _inter(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
        ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
        ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
        return max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)

    for i, sh_a, bb_a, eh_txt_a in shapes_info:
        if not eh_txt_a:
            continue
        # Verifica limites do slide
        if bb_a[0] < -0.02 or bb_a[1] < -0.02 or bb_a[2] > slide_w_in + 0.02 or bb_a[3] > slide_h_in + 0.02:
            avisos.append("Caixa de texto fora dos limites do slide.")
        area_a = _area(bb_a)
        if area_a <= 0:
            continue
        for j, sh_b, bb_b, eh_txt_b in shapes_info:
            if i == j:
                continue
            inter = _inter(bb_a, bb_b)
            if inter <= 0.01:
                continue
            area_b = _area(bb_b)
            # Texto x Texto NUNCA é permitido sobrepor!
            if eh_txt_b:
                avisos.append(f"Sobreposição texto×texto detectada entre forma #{i + 1} e forma #{j + 1}.")
                continue
            # Se sh_b é uma forma de fundo que contém >= 85% da caixa de texto (e é maior), é container legítimo
            if area_b > area_a * 1.15 and (inter / area_a) >= 0.85:
                continue
            avisos.append(f"Sobreposição detectada entre texto e forma #{j + 1}.")
    return avisos


def _atualizar_numeracao_rodapes(prs: Presentation, *, pular_capa: bool = False) -> None:
    """Atualiza 'Slide X/Y' em todos os rodapés para refletir o total real final do deck."""
    slides_lista = list(prs.slides)
    inicio = 1 if pular_capa and len(slides_lista) > 1 else 0
    total = max(1, len(slides_lista) - inicio)
    padrao = re.compile(r"Slide\s+\d+/\d+")
    for num, sl in enumerate(slides_lista[inicio:], start=1):
        for sh in sl.shapes:
            if sh.has_text_frame:
                txt = sh.text_frame.text
                if padrao.search(txt):
                    for p in sh.text_frame.paragraphs:
                        if padrao.search(p.text):
                            p.text = padrao.sub(f"Slide {num}/{total}", p.text)


def _adicionar_slide_conteudo(
    prs: Presentation,
    numero: int,
    total_slides: int,
    slide_dados: dict,
    tema: TemaSlide,
    *,
    rodape_contexto: str = "",
    perfil: PerfilWCAG | None = None,
) -> int:
    """Adiciona 1 slide de conteúdo (ou múltiplos equilibrados com '(1/2)', '(2/2)').

    - Calcula todas as posições a partir das dimensões reais do deck (16:9, 4:3 ou PDF).
    - Ajusta o título para não cruzar a linha decorativa nem o logo.
    - Mantém o rodapé completo (matéria + professor) em todos os slides gerados.
    """
    perfil_ef = perfil or obter_perfil_wcag(NIVEL_PADRAO)
    slide_w, slide_h = _dimensoes_slide_in(prs)
    margem_x = max(0.45, slide_w * 0.056)
    largura_conteudo = slide_w - 2 * margem_x

    titulo_raw_in = str(slide_dados.get("titulo") or f"Slide {numero}").strip()
    # Remove apenas '(continuação)' acumulado; preserva '(1/2)'/'(2/2)' se o slide não for redividido
    titulo_sem_cont = re.sub(r"(?:\s*\(continua[çc][ãa]o\))+\s*$", "", titulo_raw_in, flags=re.IGNORECASE).strip() or titulo_raw_in
    titulo_base = limpar_sufixo_parte(titulo_sem_cont)
    topicos = slide_dados.get("topicos") or []
    if isinstance(topicos, str):
        topicos = [linha for linha in topicos.splitlines() if linha.strip()]
    itens_todos = [t for t in topicos if str(t).strip()]

    imagem_path = slide_dados.get("imagem_path")
    imagem_bytes = slide_dados.get("imagem_bytes")
    tem_imagem = bool(imagem_bytes or (imagem_path and Path(str(imagem_path)).is_file()))

    tamanho_tit_req = max(perfil_ef.fonte_titulo_min_pt, int(slide_dados.get("tamanho_titulo_pt") or tema.tamanho_titulo))
    tamanho_corp = max(perfil_ef.fonte_corpo_min_pt, int(slide_dados.get("tamanho_corpo_pt") or tema.tamanho_corpo))

    # Largura útil do título (deixa espaço livre à direita para o logo institucional)
    logo_larg_reservada = 1.65
    largura_tit_in = max(4.5, largura_conteudo - logo_larg_reservada)

    # Pré-calcula se o título precisará de 2 linhas para saber a altura livre do card
    _, _, _, alt_tit_prev = ajustar_titulo_para_area(
        titulo_base, largura_tit_in, tamanho_tit_req, min_pt=perfil_ef.fonte_titulo_min_pt
    )
    top_tit_in = 0.34
    y_linha_prev = top_tit_in + alt_tit_prev + 0.10
    y_card_prev = y_linha_prev + 0.24
    y_rodape_in = slide_h - 0.52
    alt_card_prev = max(2.8, y_rodape_in - 0.18 - y_card_prev)
    alt_corpo_util = max(2.2, alt_card_prev - 0.55)

    largura_card_sem_img = largura_conteudo
    largura_card_com_img = largura_conteudo * 0.57
    largura_texto_util = (largura_card_com_img if tem_imagem else largura_card_sem_img) - 0.72
    if perfil_ef.max_chars_linha:
        largura_max_chars = perfil_ef.max_chars_linha * _largura_media_char_in(tamanho_corp)
        largura_texto_util = min(largura_texto_util, largura_max_chars)

    eh_slide_refs = bool(slide_dados.get("eh_referencias"))
    limite_topicos = None if eh_slide_refs else perfil_ef.max_topicos_slide

    blocos_itens, tamanho_efetivo = dividir_topicos_equilibrado(
        itens_todos,
        largura_texto_util,
        alt_corpo_util,
        tamanho_corp,
        min_pt=perfil_ef.fonte_corpo_min_pt,
        max_topicos=limite_topicos,
    )

    total_partes = len(blocos_itens)
    criados = 0
    for idx_b, itens_b in enumerate(blocos_itens):
        tit_raw = titulo_sem_cont if total_partes == 1 else formatar_titulo_parte(titulo_base, idx_b + 1, total_partes)
        tit_b, tam_tit_b, _, alt_tit_b = ajustar_titulo_para_area(tit_raw, largura_tit_in, tamanho_tit_req)
        usa_img_b = tem_imagem and idx_b == 0

        y_linha = top_tit_in + alt_tit_b + 0.10
        y_card = y_linha + 0.24
        alt_card = max(2.6, y_rodape_in - 0.18 - y_card)

        slide = _criar_slide_com_titulo(prs)
        _aplicar_fundo(slide, tema)

        topo = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(slide_w), Inches(0.12)
        )
        topo.fill.solid()
        topo.fill.fore_color.rgb = _rgb(tema.cor_destaque)
        topo.line.fill.background()
        _marcar_decorativo(topo)

        logo_pic = _inserir_logo(slide, tema, left=Inches(slide_w - margem_x - 1.15), top=Inches(0.28), height=Inches(0.55))

        caixa_titulo = _configurar_placeholder_titulo(
            slide,
            Inches(margem_x),
            Inches(top_tit_in),
            Inches(largura_tit_in),
            Inches(alt_tit_b + 0.06),
        )
        tf_titulo = caixa_titulo.text_frame
        tf_titulo.clear()
        tf_titulo.word_wrap = True
        tf_titulo.margin_top = 0
        tf_titulo.margin_bottom = 0
        p_titulo = tf_titulo.paragraphs[0]
        if perfil_ef.alinhar_esquerda:
            p_titulo.alignment = PP_ALIGN.LEFT
        p_titulo.text = tit_b
        p_titulo.font.name = tema.fonte_titulo
        p_titulo.font.size = Pt(tam_tit_b)
        p_titulo.font.bold = True
        p_titulo.font.color.rgb = _rgb(tema.cor_titulo)

        linha = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(margem_x), Inches(y_linha), Inches(2.2), Inches(0.06)
        )
        linha.fill.solid()
        linha.fill.fore_color.rgb = _rgb(tema.cor_destaque)
        linha.line.fill.background()
        _marcar_decorativo(linha)

        largura_card = largura_card_com_img if usa_img_b else largura_card_sem_img
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(margem_x), Inches(y_card), Inches(largura_card), Inches(alt_card)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = _cor_card(tema)
        card.line.color.rgb = _rgb(tema.cor_borda)
        card.line.width = Pt(1)
        _marcar_decorativo(card)

        largura_caixa_corpo = max(2.0, largura_card - 0.70)
        if perfil_ef.max_chars_linha:
            largura_max_chars = perfil_ef.max_chars_linha * _largura_media_char_in(tamanho_efetivo)
            largura_caixa_corpo = min(largura_caixa_corpo, max(2.0, largura_max_chars))

        caixa_corpo = slide.shapes.add_textbox(
            Inches(margem_x + 0.35),
            Inches(y_card + 0.24),
            Inches(largura_caixa_corpo),
            Inches(max(1.8, alt_card - 0.48)),
        )
        _preencher_paragrafos_limpos(
            caixa_corpo.text_frame,
            itens_b,
            tema,
            tamanho_efetivo,
            _rgb(tema.cor_texto),
            eh_referencias=eh_slide_refs,
            perfil=perfil_ef,
        )

        imagens_conteudo = []
        if usa_img_b:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {tit_b}")
            img_left = margem_x + largura_card + 0.30
            img_w = max(2.2, slide_w - margem_x - img_left)
            img_pic = _adicionar_imagem_com_alt_text(
                slide, origem, alt_text, left=Inches(img_left), top=Inches(y_card), width=Inches(img_w)
            )
            imagens_conteudo.append(img_pic)
        if logo_pic is not None:
            imagens_conteudo.append(logo_pic)

        rodape = slide.shapes.add_textbox(Inches(margem_x), Inches(y_rodape_in), Inches(largura_conteudo), Inches(0.36))
        p_rodape = rodape.text_frame.paragraphs[0]
        num_exib = numero + idx_b
        partes_rodape = [f"Slide {num_exib}/{max(total_slides, num_exib)}"]
        if rodape_contexto:
            partes_rodape.append(rodape_contexto)
        if slide_dados.get("novo_slide"):
            partes_rodape.append("Novo slide (Plano de Ensino)")
        p_rodape.text = " · ".join(partes_rodape)
        if perfil_ef.alinhar_esquerda:
            p_rodape.alignment = PP_ALIGN.LEFT
        p_rodape.font.name = tema.fonte_corpo
        p_rodape.font.size = Pt(max(tema.tamanho_rodape, perfil_ef.fonte_rodape_min_pt))
        p_rodape.font.color.rgb = _rgb(tema.cor_rodape)

        _clamp_formas_ao_slide(slide, slide_w, slide_h)
        _aplicar_notas(slide, _formatar_notas(slide_dados))
        _reordenar_sp_tree(
            slide,
            titulo=caixa_titulo,
            corpo=caixa_corpo,
            imagens=imagens_conteudo,
            rodape=rodape,
        )
        _definir_idioma_runs(slide)
        criados += 1

    return criados


def _coletar_referencias_unicas(
    slides_ativos: list[dict],
    numeros_slides: list[int] | None = None,
) -> list[str]:
    """Coleta todas as referências comprovadas (web_verificada e plano_ensino), sem limite de 8,
    indicando em quais slides finais cada obra foi utilizada. Exclui verificacao_manual."""
    ordem: list[str] = []
    mapa: dict[str, dict] = {}
    for idx_s, s in enumerate(slides_ativos):
        num_slide = numeros_slides[idx_s] if numeros_slides and idx_s < len(numeros_slides) else (idx_s + 1)
        refs_coletadas: list = []
        for alt in s.get("alteracoes") or []:
            if isinstance(alt, dict):
                refs_coletadas.extend(alt.get("referencias") or [])
        if not refs_coletadas:
            refs_coletadas.extend(s.get("referencias") or s.get("fontes") or [])

        for r in refs_coletadas:
            if isinstance(r, dict):
                tipo = str(r.get("tipo") or "").strip()
                if tipo == "verificacao_manual":
                    continue
                if tipo and tipo not in {"web_verificada", "plano_ensino"}:
                    continue
                titulo = (r.get("titulo") or r.get("fonte") or "").strip()
                url = (r.get("url") or "").strip()
                if not titulo:
                    continue
                chave = f"{titulo.lower()}|{url.lower()}"
                base = f"{titulo} — {url}" if url else titulo
            else:
                texto = str(r).strip()
                if not texto:
                    continue
                chave = texto.lower()
                base = texto

            if chave not in mapa:
                ordem.append(chave)
                mapa[chave] = {"base": base, "slides": []}
            if num_slide not in mapa[chave]["slides"]:
                mapa[chave]["slides"].append(num_slide)

    saida: list[str] = []
    for chave in ordem:
        info = mapa[chave]
        rotulo_slides = _formatar_lista_slides_ref(info["slides"])
        saida.append(f"{info['base']} ({rotulo_slides})" if rotulo_slides else info["base"])
    return saida


def _adicionar_secoes_pptx(prs: Presentation, secoes: list[tuple[str, list[int]]]) -> None:
    """Adiciona seções nativas do PowerPoint (<p14:sectionLst>) ao presentation.xml."""
    secoes_validas = [(nome.strip(), ids) for nome, ids in secoes if nome.strip() and ids]
    if not secoes_validas:
        return

    pres_el = prs._element
    ext_lst = pres_el.find(qn("p:extLst"))
    if ext_lst is None:
        ext_lst = parse_xml(f"<p:extLst {nsdecls('p')}/>")
        pres_el.append(ext_lst)

    # Remove sectionLst anterior se existir
    for ext in list(ext_lst.findall(qn("p:ext"))):
        if ext.get("uri") == _SECTION_EXT_URI:
            ext_lst.remove(ext)

    from xml.sax.saxutils import escape as xml_escape

    blocos_sec = []
    for nome, sld_ids in secoes_validas:
        sec_guid = "{" + str(uuid.uuid4()).upper() + "}"
        itens_id = "".join(f'<p14:sldId id="{int(sid)}"/>' for sid in sld_ids)
        blocos_sec.append(
            f'<p14:section name="{xml_escape(nome)}" id="{sec_guid}">'
            f"<p14:sldIdLst>{itens_id}</p14:sldIdLst>"
            f"</p14:section>"
        )

    ext_xml = (
        f'<p:ext {nsdecls("p")} uri="{_SECTION_EXT_URI}">'
        f'<p14:sectionLst xmlns:p14="{_P14_NS}">'
        + "".join(blocos_sec)
        + "</p14:sectionLst></p:ext>"
    )
    ext_lst.append(parse_xml(ext_xml))


def _adicionar_slide_divisor_secao(
    prs: Presentation,
    titulo_secao: str,
    tema: TemaSlide,
    *,
    subtitulo: str = "",
) -> int:
    """Adiciona um slide divisor de seção acessível (usado no nível AAA) e retorna seu slide_id."""
    slide_w, slide_h = _dimensoes_slide_in(prs)
    slide = _criar_slide_com_titulo(prs)
    _aplicar_fundo(slide, tema)

    faixa = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.45), Inches(slide_h)
    )
    faixa.fill.solid()
    faixa.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    faixa.line.fill.background()
    _marcar_decorativo(faixa)

    caixa_titulo = _configurar_placeholder_titulo(
        slide, Inches(1.15), Inches(2.4), Inches(slide_w - 2.3), Inches(1.8)
    )
    tf_t = caixa_titulo.text_frame
    tf_t.clear()
    tf_t.word_wrap = True
    p_t = tf_t.paragraphs[0]
    p_t.alignment = PP_ALIGN.LEFT
    p_t.text = titulo_secao
    p_t.font.name = tema.fonte_titulo
    p_t.font.size = Pt(max(36, tema.tamanho_titulo + 4))
    p_t.font.bold = True
    p_t.font.color.rgb = _rgb(tema.cor_titulo)

    linha = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(1.15), Inches(4.35), Inches(2.4), Inches(0.08)
    )
    linha.fill.solid()
    linha.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    linha.line.fill.background()
    _marcar_decorativo(linha)

    caixa_sub = None
    if subtitulo.strip():
        caixa_sub = slide.shapes.add_textbox(Inches(1.15), Inches(4.65), Inches(slide_w - 2.3), Inches(1.0))
        tf_s = caixa_sub.text_frame
        tf_s.word_wrap = True
        p_s = tf_s.paragraphs[0]
        p_s.alignment = PP_ALIGN.LEFT
        p_s.text = subtitulo.strip()
        p_s.font.name = tema.fonte_corpo
        p_s.font.size = Pt(max(20, tema.tamanho_corpo))
        p_s.font.color.rgb = _rgb(tema.cor_texto)

    _reordenar_sp_tree(slide, titulo=caixa_titulo, corpo=caixa_sub)
    _definir_idioma_runs(slide)
    return slide.slide_id


def gerar_pptx_bytes(
    slides: list[dict],
    tema_id: str = TEMA_PADRAO,
    titulo_apresentacao: str = "Apresentação Atualizada",
    subtitulo_apresentacao: str = "",
    *,
    nome_materia: str = "",
    nome_professor: str = "",
    turma_codigo: str = "",
    incluir_slide_referencias: bool = True,
    nivel_wcag: str = NIVEL_PADRAO,
) -> bytes:
    """Gera um arquivo PPTX em memória nos temas acessíveis ajustados ao perfil WCAG e retorna os bytes."""
    perfil = obter_perfil_wcag(nivel_wcag)
    tema = obter_tema(tema_id, nivel=perfil.nivel)
    prs = Presentation()
    prs.slide_width = SLIDE_LARGURA
    prs.slide_height = SLIDE_ALTURA
    _preencher_core_properties(
        prs,
        title=titulo_apresentacao,
        subject=nome_materia or subtitulo_apresentacao,
        author=nome_professor,
        language="pt-BR",
    )

    _adicionar_capa(
        prs,
        titulo_apresentacao,
        subtitulo_apresentacao,
        tema,
        nome_materia=nome_materia,
        nome_professor=nome_professor,
        turma_codigo=turma_codigo,
    )

    secoes_pptx: list[tuple[str, list[int]]] = []
    if perfil.criar_secoes:
        secoes_pptx.append(("Abertura", [prs.slides[-1].slide_id]))

    slides_ativos = _deduplicar_slides_exportacao(slides)
    total_conteudo = len(slides_ativos) + (1 if incluir_slide_referencias else 0)
    rodape_ctx = " · ".join(
        p for p in [nome_materia.strip(), f"Prof. {nome_professor.strip()}" if nome_professor.strip() else ""] if p
    )

    tem_secao_explicita = any(
        str(s.get("secao") or s.get("unidade") or "").strip() for s in slides_ativos
    )
    secao_atual_nome: str | None = None
    secao_atual_ids: list[int] = []

    if perfil.criar_secoes and not tem_secao_explicita and slides_ativos:
        secao_atual_nome = "Conteúdo da Aula"
        if len(slides_ativos) >= 2:
            div_id = _adicionar_slide_divisor_secao(
                prs,
                secao_atual_nome,
                tema,
                subtitulo=nome_materia or titulo_apresentacao,
            )
            secao_atual_ids.append(div_id)

    num_corrente = 1
    numeros_slides_finais: list[int] = []
    for slide_dados in slides_ativos:
        if perfil.criar_secoes and tem_secao_explicita:
            nome_sec = str(slide_dados.get("secao") or slide_dados.get("unidade") or "Conteúdo da Aula").strip()
            if nome_sec != secao_atual_nome:
                if secao_atual_nome and secao_atual_ids:
                    secoes_pptx.append((secao_atual_nome, secao_atual_ids))
                secao_atual_nome = nome_sec
                secao_atual_ids = []
                div_id = _adicionar_slide_divisor_secao(prs, nome_sec, tema)
                secao_atual_ids.append(div_id)

        antes_count = len(prs.slides)
        numeros_slides_finais.append(num_corrente)
        criados = _adicionar_slide_conteudo(
            prs, num_corrente, total_conteudo, slide_dados, tema, rodape_contexto=rodape_ctx, perfil=perfil
        )
        if perfil.criar_secoes:
            for sl_novo in list(prs.slides)[antes_count:]:
                secao_atual_ids.append(sl_novo.slide_id)
        num_corrente += criados

    if perfil.criar_secoes and secao_atual_nome and secao_atual_ids:
        secoes_pptx.append((secao_atual_nome, secao_atual_ids))

    refs_unicas = (
        _coletar_referencias_unicas(slides_ativos, numeros_slides_finais)
        if incluir_slide_referencias
        else []
    )
    if refs_unicas:
        refs_ids: list[int] = []
        if perfil.criar_secoes and len(slides_ativos) >= 2:
            refs_ids.append(_adicionar_slide_divisor_secao(prs, "Referências", tema))
        antes_refs = len(prs.slides)
        _adicionar_slide_conteudo(
            prs,
            num_corrente,
            num_corrente,
            {
                "titulo": "Referências da Aula",
                "topicos": refs_unicas,
                "eh_referencias": True,
                "notas": "Referências consolidadas automaticamente a partir da Bibliografia do Plano de Ensino e fontes verificadas.",
            },
            tema,
            rodape_contexto=rodape_ctx,
            perfil=perfil,
        )
        if perfil.criar_secoes:
            for sl_r in list(prs.slides)[antes_refs:]:
                refs_ids.append(sl_r.slide_id)
            secoes_pptx.append(("Referências", refs_ids))

    if perfil.criar_secoes and secoes_pptx:
        _adicionar_secoes_pptx(prs, secoes_pptx)

    _atualizar_numeracao_rodapes(prs, pular_capa=True)
    for sl in prs.slides:
        _definir_idioma_runs(sl)
    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def _remover_slide_por_indice(prs: Presentation, idx: int) -> None:
    sldIdLst = prs.slides._sldIdLst
    sldId = list(sldIdLst)[idx]
    rId = sldId.rId
    prs.part.drop_rel(rId)
    sldIdLst.remove(sldId)


def _caixas_sobrepoem(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0


def _bbox_shape_in(shape) -> tuple[float, float, float, float]:
    left = shape.left / 914400.0
    top = shape.top / 914400.0
    width = shape.width / 914400.0
    height = shape.height / 914400.0
    return (left, top, left + width, top + height)


_PLACEHOLDERS_IGNORADOS_CORPO = {
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.SLIDE_NUMBER,
    PP_PLACEHOLDER.HEADER,
}


def _eh_placeholder_ignorado_corpo(shape) -> bool:
    try:
        if getattr(shape, "is_placeholder", False) and shape.placeholder_format is not None:
            return shape.placeholder_format.type in _PLACEHOLDERS_IGNORADOS_CORPO
    except Exception:
        pass
    return False


def _preencher_corpo_ou_criar_textbox(
    slide,
    topicos: list[str],
    *,
    slide_w: float,
    slide_h: float,
    tamanho_pt: int = 20,
    tem_imagem: bool = False,
) -> None:
    """Preenche o placeholder de corpo do slide; se o layout não tiver um (ex.: Title Only),
    cria uma caixa de texto abaixo do título para nunca descartar tópicos em silêncio."""
    if not topicos:
        return
    title_shape = slide.shapes.title
    alvo = None
    maior_area = -1.0
    for ph in slide.placeholders:
        if ph == title_shape or not ph.has_text_frame or _eh_placeholder_ignorado_corpo(ph):
            continue
        area = float(ph.width) * float(ph.height)
        if area > maior_area:
            maior_area = area
            alvo = ph

    if alvo is not None:
        if tem_imagem and (alvo.left + alvo.width) > Inches(7.45):
            alvo.width = Inches(max(3.5, 7.35 - (alvo.left / 914400.0)))
        tf = alvo.text_frame
    else:
        top_in = 1.65
        if title_shape is not None:
            try:
                top_in = max(1.4, (title_shape.top + title_shape.height) / 914400.0 + 0.25)
            except Exception:
                pass
        larg_in = max(3.5, (7.0 if tem_imagem else slide_w - 1.5))
        alt_in = max(1.8, slide_h - top_in - 0.65)
        tb = slide.shapes.add_textbox(Inches(0.75), Inches(top_in), Inches(larg_in), Inches(alt_in))
        tf = tb.text_frame

    tf.clear()
    tf.word_wrap = True
    for i, t in enumerate(topicos):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = t
        p.font.size = Pt(max(FONTE_MINIMA_ABSOLUTA, tamanho_pt))


def _inserir_slide_continuacao_mesmo_layout(
    prs: Presentation,
    slide_ref,
    titulo: str,
    topicos: list[str],
    notas: str,
    tamanho_pt: int,
) -> None:
    """Adiciona um slide de continuação usando o mesmo layout/template do slide de origem."""
    slide_w, slide_h = _dimensoes_slide_in(prs)
    layout = slide_ref.slide_layout
    novo = prs.slides.add_slide(layout)
    if novo.shapes.title and novo.shapes.title.has_text_frame:
        novo.shapes.title.text = formatar_titulo_parte(titulo, 2, 2)
    _preencher_corpo_ou_criar_textbox(
        novo, topicos, slide_w=slide_w, slide_h=slide_h, tamanho_pt=tamanho_pt
    )
    _clamp_formas_ao_slide(novo, slide_w, slide_h)
    _aplicar_notas(novo, notas)


def _renderizar_fundo_slide_png(prs: Presentation, slide, *, largura_px: int = 640) -> bytes:
    """Renderiza fundo e elementos gráficos/imagens do slide (sem texto) para amostragem real de contraste."""
    slide_w_in, slide_h_in = _dimensoes_slide_in(prs)
    px_per_in = largura_px / max(0.1, slide_w_in)
    altura_px = max(1, int(round(slide_h_in * px_per_in)))

    bg_rgb = (255, 255, 255)
    try:
        if slide.background.fill.type == 1 and slide.background.fill.fore_color.rgb:
            c = slide.background.fill.fore_color.rgb
            bg_rgb = (c[0], c[1], c[2])
    except Exception:
        pass

    canvas = Image.new("RGB", (largura_px, altura_px), bg_rgb)
    draw = ImageDraw.Draw(canvas)

    for sh in slide.shapes:
        try:
            x0 = int(round((sh.left / 914400.0) * px_per_in))
            y0 = int(round((sh.top / 914400.0) * px_per_in))
            w = max(1, int(round((sh.width / 914400.0) * px_per_in)))
            h = max(1, int(round((sh.height / 914400.0) * px_per_in)))
        except Exception:
            continue

        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            try:
                with Image.open(BytesIO(sh.image.blob)).convert("RGBA") as pic:
                    pic_r = pic.resize((w, h), Image.Resampling.LANCZOS)
                    canvas.paste(pic_r, (x0, y0), pic_r)
            except Exception:
                pass
            continue

        try:
            if sh.fill.type == 1 and sh.fill.fore_color.rgb:
                c = sh.fill.fore_color.rgb
                draw.rectangle([x0, y0, x0 + w, y0 + h], fill=(c[0], c[1], c[2]))
        except Exception:
            pass

    out = BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def _corrigir_cores_slide_original(
    prs: Presentation,
    slide_ppt,
    *,
    nivel_wcag: str = NIVEL_PADRAO,
    avisos_out: list[str] | None = None,
) -> None:
    """Corrige automaticamente cores de texto de baixo contraste no modo Manter design original,
    reaproveitando `amostrar_cor_e_contraste_regiao`."""
    slide_w_in, slide_h_in = _dimensoes_slide_in(prs)
    png_fundo = _renderizar_fundo_slide_png(prs, slide_ppt)

    for sh in slide_ppt.shapes:
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        try:
            left_f = max(0.0, min(0.98, (sh.left / 914400.0) / slide_w_in))
            top_f = max(0.0, min(0.98, (sh.top / 914400.0) / slide_h_in))
            w_f = max(0.02, min(1.0 - left_f, (sh.width / 914400.0) / slide_w_in))
            h_f = max(0.02, min(1.0 - top_f, (sh.height / 914400.0) / slide_h_in))
        except Exception:
            continue

        eh_titulo = sh == slide_ppt.shapes.title
        cor_atual = (24, 24, 27)
        tam_pt: float | None = None
        negrito = False
        for p in sh.text_frame.paragraphs:
            if p.font and p.font.size is not None and tam_pt is None:
                tam_pt = p.font.size.pt
            if p.font and p.font.bold:
                negrito = True
            try:
                if p.font and p.font.color and p.font.color.rgb:
                    c = p.font.color.rgb
                    cor_atual = (c[0], c[1], c[2])
                    break
            except Exception:
                pass
            for r in p.runs:
                if r.font and r.font.size is not None and tam_pt is None:
                    tam_pt = r.font.size.pt
                if r.font and r.font.bold:
                    negrito = True
                try:
                    if r.font and r.font.color and r.font.color.rgb:
                        c = r.font.color.rgb
                        cor_atual = (c[0], c[1], c[2])
                        break
                except Exception:
                    pass

        texto_grande = eh_titulo or (tam_pt is not None and (tam_pt >= 18.0 or (tam_pt >= 14.0 and negrito)))
        cor_nova, precisa_fundo, desc = amostrar_cor_e_contraste_regiao(
            png_fundo,
            left_f,
            top_f,
            w_f,
            h_f,
            cor_atual,
            texto_grande=texto_grande,
            nivel_wcag=nivel_wcag,
        )
        if cor_nova != cor_atual or precisa_fundo:
            if precisa_fundo:
                try:
                    sh.fill.solid()
                    sh.fill.fore_color.rgb = RGBColor(255, 255, 255)
                except Exception:
                    pass
            for p in sh.text_frame.paragraphs:
                p.font.color.rgb = _rgb(cor_nova)
                for r in p.runs:
                    r.font.color.rgb = _rgb(cor_nova)
            if desc and avisos_out is not None and desc not in avisos_out:
                avisos_out.append(desc)


def atualizar_pptx_preservando_design_bytes(
    caminho_original: str | Path,
    slides: list[dict],
    avisos_out: list[str] | None = None,
    *,
    corrigir_cores: bool = False,
    nivel_wcag: str = NIVEL_PADRAO,
) -> bytes:
    """Altera apenas caixas de texto existentes, mantém slides originais intactos, mapeia por ID
    (`^s(\\d+)$`), insere slides novos na posição da lista e preserva a ordem escolhida pelo professor."""
    prs = Presentation(str(caminho_original))
    orig_slides = list(prs.slides)
    orig_sld_ids = list(prs.slides._sldIdLst)
    total_originais = len(orig_slides)
    layout_conteudo = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]

    ordem_final_sld_ids: list[object] = []
    originais_usados: set[int] = set()

    def _criar_slide_novo_no_deck(ns: dict) -> object:
        slide_w, slide_h = _dimensoes_slide_in(prs)
        slide_novo = prs.slides.add_slide(layout_conteudo)
        if slide_novo.shapes.title:
            slide_novo.shapes.title.text = str(ns.get("titulo") or "Novo Slide")
        topicos_ns = [t.strip() for t in (ns.get("topicos") or []) if t and t.strip()]
        ns_img_path = ns.get("imagem_path")
        ns_img_bytes = ns.get("imagem_bytes")
        ns_tem_img = bool(ns_img_bytes or (ns_img_path and Path(str(ns_img_path)).is_file()))
        tam_ns = max(FONTE_MINIMA_ABSOLUTA, int(ns.get("tamanho_corpo_pt") or 20))
        _preencher_corpo_ou_criar_textbox(
            slide_novo, topicos_ns, slide_w=slide_w, slide_h=slide_h, tamanho_pt=tam_ns, tem_imagem=ns_tem_img
        )
        if ns_tem_img:
            origem = ns_img_bytes if ns_img_bytes else Path(str(ns_img_path))
            alt_text = str(ns.get("alt_text") or f"Ilustração do slide: {ns.get('titulo') or 'Novo Slide'}")
            _adicionar_imagem_com_alt_text(
                slide_novo, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )
        _clamp_formas_ao_slide(slide_novo, slide_w, slide_h)
        _aplicar_notas(slide_novo, _formatar_notas(ns))
        return prs.slides._sldIdLst[-1]

    for pos, slide_dados in enumerate(slides):
        decisao = slide_dados.get("decisao", "aprovado")
        if decisao == "descartado":
            continue

        idx_orig = _indice_pagina_pdf_do_slide(slide_dados, total_originais, pos)
        if idx_orig is None or idx_orig in originais_usados:
            ordem_final_sld_ids.append(_criar_slide_novo_no_deck(slide_dados))
            continue

        originais_usados.add(idx_orig)
        slide_ppt = orig_slides[idx_orig]
        ordem_final_sld_ids.append(orig_sld_ids[idx_orig])

        imagem_path = slide_dados.get("imagem_path")
        imagem_bytes = slide_dados.get("imagem_bytes")
        tem_img_nova = bool(
            slide_dados.get("imagem_adicionada")
            and (imagem_bytes or (imagem_path and Path(str(imagem_path)).is_file()))
        )

        # Slides mantidos originais sem imagem nova ficam 100% intactos (exceto se corrigir_cores=True)
        if decisao == "original" and not tem_img_nova:
            if corrigir_cores:
                _corrigir_cores_slide_original(prs, slide_ppt, nivel_wcag=nivel_wcag, avisos_out=avisos_out)
            continue

        if decisao == "original" and tem_img_nova:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Imagem do slide {idx_orig + 1}")
            _adicionar_imagem_com_alt_text(
                slide_ppt, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )
            if corrigir_cores:
                _corrigir_cores_slide_original(prs, slide_ppt, nivel_wcag=nivel_wcag, avisos_out=avisos_out)
            continue

        titulo = str(slide_dados.get("titulo") or "")
        topicos = [t.strip() for t in (slide_dados.get("topicos") or []) if t and t.strip()]
        tam_corpo_desejado = max(FONTE_MINIMA_ABSOLUTA, int(slide_dados.get("tamanho_corpo_pt") or 20))

        # Mapeia imagens existentes para nunca alterar/sobrepor nada sobre elas
        bboxes_imagens = [
            _bbox_shape_in(sh) for sh in slide_ppt.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE
        ]

        title_shape = slide_ppt.shapes.title
        if title_shape is not None and title_shape.has_text_frame and titulo:
            p0 = title_shape.text_frame.paragraphs[0]
            if p0.runs:
                p0.runs[0].text = titulo
                for r in p0.runs[1:]:
                    r.text = ""
            else:
                p0.text = titulo

        # 2.2: Ignora FOOTER/DATE/SLIDE_NUMBER e escolhe a caixa de texto livre de MAIOR área
        caixa_corpo = None
        maior_area_corpo = -1.0
        for shape in slide_ppt.shapes:
            if shape == title_shape or not shape.has_text_frame or _eh_placeholder_ignorado_corpo(shape):
                continue
            bbox_sh = _bbox_shape_in(shape)
            if any(_caixas_sobrepoem(bbox_sh, img_bb) for img_bb in bboxes_imagens):
                continue
            area_sh = max(0.0, bbox_sh[2] - bbox_sh[0]) * max(0.0, bbox_sh[3] - bbox_sh[1])
            if area_sh > maior_area_corpo:
                maior_area_corpo = area_sh
                caixa_corpo = shape

        sobram: list[str] = []
        tam_usar = tam_corpo_desejado
        if caixa_corpo is not None and topicos:
            if tem_img_nova:
                left_corpo_in = caixa_corpo.left / 914400.0
                right_corpo_in = (caixa_corpo.left + caixa_corpo.width) / 914400.0
                if left_corpo_in < 6.0 and right_corpo_in > 7.45:
                    caixa_corpo.width = Inches(max(3.5, 7.35 - left_corpo_in))

            largura_in = max(2.5, caixa_corpo.width / 914400.0)
            altura_in = max(1.2, caixa_corpo.height / 914400.0)
            tf = caixa_corpo.text_frame
            estilo_ref = tf.paragraphs[0].font if tf.paragraphs else None
            tam_orig_pt = int(estilo_ref.size.pt) if (estilo_ref and estilo_ref.size is not None) else tam_corpo_desejado
            tam_usar = max(FONTE_MINIMA_ABSOLUTA, min(tam_orig_pt, tam_corpo_desejado))

            # Calcula o que cabe na caixa existente sem cortar nem forçar abaixo de 18pt
            cabem, sobram = dividir_topicos_para_caixa(topicos, largura_in, altura_in, tam_usar)
            if sobram and tam_usar > FONTE_MINIMA_ABSOLUTA:
                for cand in range(tam_usar - 1, FONTE_MINIMA_ABSOLUTA - 1, -1):
                    c_try, s_try = dividir_topicos_para_caixa(topicos, largura_in, altura_in, cand)
                    if not s_try:
                        cabem, sobram, tam_usar = c_try, s_try, cand
                        break

            tf.clear()
            tf.word_wrap = True
            for i, topico in enumerate(cabem):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = topico
                p.font.size = Pt(tam_usar)
                if estilo_ref and estilo_ref.name:
                    p.font.name = estilo_ref.name

            if sobram:
                _inserir_slide_continuacao_mesmo_layout(
                    prs, slide_ppt, titulo or f"Slide {idx_orig + 1}", sobram, _formatar_notas(slide_dados), tam_usar
                )
                ordem_final_sld_ids.append(prs.slides._sldIdLst[-1])
                if avisos_out is not None:
                    avisos_out.append(
                        f"Slide {idx_orig + 1}: conteúdo excedeu a caixa original; criado slide de continuação no mesmo layout."
                    )
        elif topicos and avisos_out is not None:
            avisos_out.append(
                f"Slide {idx_orig + 1}: nenhuma caixa de texto livre sem sobreposição de imagem encontrada; layout original preservado."
            )

        if tem_img_nova:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo or idx_orig + 1}")
            _adicionar_imagem_com_alt_text(
                slide_ppt, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )

        if corrigir_cores:
            _corrigir_cores_slide_original(prs, slide_ppt, nivel_wcag=nivel_wcag, avisos_out=avisos_out)

        _aplicar_notas(slide_ppt, _formatar_notas(slide_dados))

    # Remove slides originais descartados ou ausentes da lista final
    sld_id_lst = prs.slides._sldIdLst
    for idx_o, sld_id in enumerate(orig_sld_ids):
        if idx_o not in originais_usados:
            prs.part.drop_rel(sld_id.rId)
            sld_id_lst.remove(sld_id)

    # Reordena _sldIdLst na ordem exata da lista do professor (incluindo novos e continuações)
    for sld_id in ordem_final_sld_ids:
        if sld_id in sld_id_lst:
            sld_id_lst.remove(sld_id)
        sld_id_lst.append(sld_id)

    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def _encontrar_area_livre_pptx(slide_ppt) -> tuple[float, float, float, float, str | None]:
    """Detecta imagens/logos existentes no slide e devolve a maior área livre (left, top, width, height, aviso)."""
    imgs = []
    for sh in slide_ppt.shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            left = sh.left / 914400.0
            top = sh.top / 914400.0
            width = sh.width / 914400.0
            height = sh.height / 914400.0
            imgs.append((left, top, left + width, top + height))

    if not imgs:
        return (0.8, 1.8, 11.4, 4.7, None)

    # Verifica se há imagem grande ocupando o lado direito ou esquerdo
    ocupa_direita = any(x1 > 6.8 and (x1 - x0) > 2.0 for x0, y0, x1, y1 in imgs)
    ocupa_esquerda = any(x0 < 5.5 and (x1 - x0) > 2.0 for x0, y0, x1, y1 in imgs)

    if ocupa_direita and not ocupa_esquerda:
        return (0.75, 1.8, 5.8, 4.7, "Texto posicionado à esquerda para não cobrir a imagem original.")
    if ocupa_esquerda and not ocupa_direita:
        return (6.9, 1.8, 5.6, 4.7, "Texto posicionado à direita para não cobrir a imagem original.")
    return (0.8, 1.8, 11.4, 3.2, "Texto posicionado na faixa livre superior para evitar sobreposição com imagens.")


def _analisar_variancia_e_cor_regiao(
    png_bytes: bytes,
    left_frac: float,
    top_frac: float,
    width_frac: float,
    height_frac: float,
) -> tuple[tuple[int, int, int], float]:
    """Retorna (cor_media_rgb, desvio_padrao_medio) dos pixels reais na região."""
    with Image.open(BytesIO(png_bytes)).convert("RGB") as im:
        w, h = im.size
        x0 = max(0, min(w - 1, int(left_frac * w)))
        y0 = max(0, min(h - 1, int(top_frac * h)))
        x1 = max(x0 + 1, min(w, int((left_frac + width_frac) * w)))
        y1 = max(y0 + 1, min(h, int((top_frac + height_frac) * h)))
        recorte = im.crop((x0, y0, x1, y1)).resize((28, 28))
        pixels = list(recorte.get_flattened_data() if hasattr(recorte, "get_flattened_data") else recorte.getdata())
        n = max(1, len(pixels))
        mr = sum(p[0] for p in pixels) / n
        mg = sum(p[1] for p in pixels) / n
        mb = sum(p[2] for p in pixels) / n
        var = sum(((p[0] - mr) ** 2 + (p[1] - mg) ** 2 + (p[2] - mb) ** 2) / 3.0 for p in pixels) / n
        return (round(mr), round(mg), round(mb)), (var ** 0.5)


def amostrar_cor_e_contraste_regiao(
    png_bytes: bytes,
    left_frac: float,
    top_frac: float,
    width_frac: float,
    height_frac: float,
    cor_texto_rgb: tuple[int, int, int],
    *,
    texto_grande: bool = False,
    nivel_wcag: str | None = None,
) -> tuple[tuple[int, int, int], bool, str | None]:
    """Amostra pixels reais do fundo na região do texto e garante contraste WCAG conforme o nível.

    Retorna (cor_texto_final, precisa_fundo_apoio, descricao_ajuste).
    """
    if nivel_wcag is not None:
        perfil = obter_perfil_wcag(nivel_wcag)
        min_contraste = perfil.contraste_grande if texto_grande else perfil.contraste_normal
    else:
        min_contraste = 3.0 if texto_grande else 4.5
    media_bg, desvio = _analisar_variancia_e_cor_regiao(
        png_bytes, left_frac, top_frac, width_frac, height_frac
    )

    # Se a região tem alta variância visual (foto/diagrama complexo), exige painel sólido de apoio
    if desvio > 42.0:
        return (24, 24, 27), True, "Região sobre imagem/foto complexa: adicionado fundo de apoio para leitura."

    contraste_atual = razao_contraste(cor_texto_rgb, media_bg)
    if contraste_atual >= min_contraste:
        return cor_texto_rgb, False, None

    escuro = (24, 24, 27)
    claro = (255, 255, 255)
    c_escuro = razao_contraste(escuro, media_bg)
    c_claro = razao_contraste(claro, media_bg)

    if c_claro >= c_escuro and c_claro >= min_contraste:
        return claro, False, f"Cor do texto ajustada para branco (contraste {c_claro:.1f}:1 sobre o fundo real)."
    if c_escuro >= min_contraste:
        return escuro, False, f"Cor do texto ajustada para escuro (contraste {c_escuro:.1f}:1 sobre o fundo real)."

    return escuro, True, "Adicionado fundo sólido de apoio atrás do texto para garantir contraste mínimo WCAG."


def _calcular_fracao_area_imagens_pdf(page) -> float:
    """Calcula a maior fração (0..1) da página ocupada por uma imagem/diagrama (ou união aproximada)."""
    rect = page.rect
    area_page = max(1.0, rect.width * rect.height)
    maior = 0.0
    soma = 0.0
    try:
        for im in page.get_image_info(xrefs=True):
            bb = im.get("bbox")
            if not bb:
                continue
            ix0 = max(0.0, min(rect.width, float(bb[0])))
            iy0 = max(0.0, min(rect.height, float(bb[1])))
            ix1 = max(ix0, min(rect.width, float(bb[2])))
            iy1 = max(iy0, min(rect.height, float(bb[3])))
            frac = ((ix1 - ix0) * (iy1 - iy0)) / area_page
            if frac > maior:
                maior = frac
            # Ignora micro-ícones/logos (< 5% da página)
            if frac >= 0.05:
                soma += frac
    except Exception:
        return 0.0
    return min(1.0, max(maior, soma))


def _pagina_pdf_eh_diagrama_ou_imagem_cheia(
    png_limpo: bytes,
    bbox_geral: tuple[float, float, float, float] | None,
    qtd_palavras_nativas: int,
    *,
    frac_area_imagens: float = 0.0,
) -> bool:
    """Detecta se a página é essencialmente um diagrama/imagem:
    - Quando imagens/diagramas ocupam >= 60% da área do slide (ex.: Scrum ocupando 71%-85%)
      e a área livre de texto restante é pequena (< 32% da altura da página);
    - Ou quando há < 4 palavras nativas / alta variância visual sobre toda a área de texto.
    """
    if bbox_geral is None or qtd_palavras_nativas < 4:
        return True
    bx, by, bw, bh = bbox_geral
    # Regra 1: Imagem/diagrama ocupa >= 60% da área e a faixa de texto livre é estreita (< 32% da altura)
    if frac_area_imagens >= 0.60 and bh < 0.32:
        return True
    _, desvio = _analisar_variancia_e_cor_regiao(png_limpo, bx, by, bw, bh)
    if desvio <= 38.0:
        return False
    # Verifica se a metade inferior do bbox é uma faixa sólida uniforme (ex.: foto em cima + faixa preta embaixo)
    _, desvio_inf = _analisar_variancia_e_cor_regiao(png_limpo, bx, by + bh * 0.45, bw, max(0.08, bh * 0.55))
    if desvio_inf <= 25.0 and frac_area_imagens < 0.60:
        return False
    # Alta variância em toda a área de texto indica diagrama/infográfico/foto cheia
    return True


def _indice_pagina_pdf_do_slide(slide_dados: dict, total_paginas: int, fallback_idx: int) -> int | None:
    """Mapeia um slide para sua página original no PDF pelo ID (ex.: 's10' -> índice 9).

    Slides novos, manuais ou divididos ('s-novo', 's-blank', 's-div', 'manual-', novo_slide=True)
    NUNCA são associados à página de outro slide (evita escrever sobre diagramas!).
    """
    sid = str(slide_dados.get("id") or "").strip()
    if slide_dados.get("novo_slide") or slide_dados.get("eh_novo"):
        return None
    if sid.startswith(("s-novo", "s5-novo", "s-blank", "s-div", "manual-")):
        return None
    m = re.fullmatch(r"s(\d+)", sid, re.IGNORECASE)
    if m:
        idx_pdf = int(m.group(1)) - 1
        return idx_pdf if 0 <= idx_pdf < total_paginas else None
    # Compatibilidade com chamadas de teste sem ID explícito
    if not sid and 0 <= fallback_idx < total_paginas:
        return fallback_idx
    return None


def gerar_pptx_pdf_preservando_fundo_bytes(
    caminho_pdf: str | Path,
    slides: list[dict],
    tema_id: str = TEMA_PADRAO,
    ajustes_out: list[str] | None = None,
    *,
    nome_materia: str = "",
    nome_professor: str = "",
    turma_codigo: str = "",
) -> bytes:
    """Converte PDF em PPTX preservando rigorosamente o design original e dimensões da página:
    - Tamanho do slide = tamanho real da página do PDF (4:3, 16:9 ou personalizado), com imagem em contain.
    - Mapeamento exato por ID do slide (slides novos/divididos nunca escrevem sobre diagramas de outras páginas).
    - Contraste real medido por pixels (4.5:1 corpo, 3:1 título); se o título ficar sobre foto clara acima
      de uma faixa escura uniforme, move o título para dentro da faixa escura.
    - Deduplicação final, títulos '(1/2)'/'(2/2)' sem sufixo acumulado e rodapé completo em todos os slides.
    """
    tema = obter_tema(tema_id)
    rodape_ctx = " · ".join(
        p for p in [nome_materia.strip(), f"Prof. {nome_professor.strip()}" if nome_professor.strip() else ""] if p
    )

    paginas_info: list[dict] = []
    slide_w_in = 13.333
    slide_h_in = 7.5
    with pymupdf.open(str(caminho_pdf)) as doc:
        if len(doc) > 0:
            r0 = doc[0].rect
            if r0.width > 0 and r0.height > 0:
                slide_w_in = round(r0.width / 72.0, 3)
                slide_h_in = round(r0.height / 72.0, 3)
        for page in doc:
            rect = page.rect
            frac_imgs = _calcular_fracao_area_imagens_pdf(page)
            png_original = page.get_pixmap(dpi=150).tobytes("png")
            blocos_texto = [b for b in page.get_text("blocks") if b[6] == 0 and str(b[4]).strip()]
            qtd_palavras = sum(len(str(b[4]).split()) for b in blocos_texto)
            bbox_geral = None
            if blocos_texto:
                x0 = min(b[0] for b in blocos_texto)
                y0 = min(b[1] for b in blocos_texto)
                x1 = max(b[2] for b in blocos_texto)
                y1 = max(b[3] for b in blocos_texto)
                bbox_geral = (
                    max(0.02, x0 / rect.width),
                    max(0.02, y0 / rect.height),
                    max(0.15, min(0.96, (x1 - x0) / rect.width)),
                    max(0.04, min(0.94, (y1 - y0) / rect.height)),
                )
                for b in blocos_texto:
                    page.add_redact_annot(pymupdf.Rect(b[0], b[1], b[2], b[3]), fill=False)
                page.apply_redactions(images=0, graphics=0)
            png_limpo = page.get_pixmap(dpi=150).tobytes("png")
            eh_diagrama = _pagina_pdf_eh_diagrama_ou_imagem_cheia(
                png_limpo, bbox_geral, qtd_palavras, frac_area_imagens=frac_imgs
            )
            paginas_info.append(
                {
                    "png_original": png_original,
                    "png_limpo": png_limpo,
                    "bbox": bbox_geral,
                    "eh_diagrama": eh_diagrama,
                    "frac_imgs": frac_imgs,
                }
            )

    prs = Presentation()
    prs.slide_width = Inches(slide_w_in)
    prs.slide_height = Inches(slide_h_in)
    _preencher_core_properties(
        prs,
        title=Path(str(caminho_pdf)).stem,
        subject=nome_materia,
        author=nome_professor,
        language="pt-BR",
    )

    slides_unicos = _deduplicar_slides_exportacao(slides)
    total_est = max(1, len(slides_unicos))
    num_corrente = 1

    for idx, slide_dados in enumerate(slides_unicos):
        idx_pdf = _indice_pagina_pdf_do_slide(slide_dados, len(paginas_info), idx)
        info = paginas_info[idx_pdf] if idx_pdf is not None else None
        titulo = limpar_sufixo_parte(str(slide_dados.get("titulo") or f"Slide {idx + 1}"))
        itens = [str(t).strip() for t in (slide_dados.get("topicos") or []) if str(t).strip()]
        img_path_pdf = slide_dados.get("imagem_path")
        img_bytes_pdf = slide_dados.get("imagem_bytes")
        tem_img_nova_pdf = bool(
            slide_dados.get("imagem_adicionada")
            and (img_bytes_pdf or (img_path_pdf and Path(str(img_path_pdf)).is_file()))
        )

        # Slide novo/dividido sem página própria no PDF -> usa layout limpo com dimensões reais e rodapé completo
        if info is None:
            criados = _adicionar_slide_conteudo(
                prs, num_corrente, total_est, slide_dados, tema, rodape_contexto=rodape_ctx
            )
            num_corrente += criados
            continue

        # Slide de diagrama/imagem cheia ou mantido original -> preserva 100% intacto com contain!
        if info["eh_diagrama"] or slide_dados.get("decisao") == "original":
            slide_img = prs.slides.add_slide(prs.slide_layouts[6])
            _adicionar_imagem_contain(slide_img, info["png_original"], slide_w_in, slide_h_in)
            if tem_img_nova_pdf and not info["eh_diagrama"]:
                origem = img_bytes_pdf if img_bytes_pdf else Path(str(img_path_pdf))
                alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo}")
                img_w_orig = min(4.6, slide_w_in * 0.35)
                img_l_orig = max(0.3, slide_w_in - img_w_orig - 0.45)
                _adicionar_imagem_com_alt_text(
                    slide_img,
                    origem,
                    alt_text,
                    left=Inches(img_l_orig),
                    top=Inches(min(2.0, slide_h_in * 0.25)),
                    width=Inches(img_w_orig),
                    max_height=Inches(min(4.6, slide_h_in * 0.62)),
                )
            _clamp_formas_ao_slide(slide_img, slide_w_in, slide_h_in)
            _aplicar_notas(slide_img, _formatar_notas(slide_dados))
            num_corrente += 1

            # Se era diagrama mas tinha conteúdo atualizado aprovado, coloca o conteúdo em slide limpo separado
            if info["eh_diagrama"] and slide_dados.get("decisao") == "aprovado" and (itens or tem_img_nova_pdf):
                criados = _adicionar_slide_conteudo(
                    prs, num_corrente, total_est + 1, slide_dados, tema, rodape_contexto=rodape_ctx
                )
                num_corrente += criados
                if ajustes_out is not None:
                    ajustes_out.append(
                        f"Slide '{titulo}': identificado como diagrama/imagem cheia; slide original preservado intacto e conteúdo atualizado colocado no slide seguinte."
                    )
            continue

        if not info["bbox"]:
            criados = _adicionar_slide_conteudo(
                prs, num_corrente, total_est, slide_dados, tema, rodape_contexto=rodape_ctx
            )
            num_corrente += criados
            continue

        bx, by, bw, bh = info["bbox"]
        pad_x = min(0.22, bw * slide_w_in * 0.05)
        pad_y = min(0.18, bh * slide_h_in * 0.05)
        left_in = max(0.30, bx * slide_w_in + pad_x)
        top_in = max(0.30, by * slide_h_in + pad_y)
        espaco_abaixo = slide_h_in - top_in - 0.30
        width_in = max(2.8, min(slide_w_in - left_in - 0.30, bw * slide_w_in - 2 * pad_x))
        height_in_bbox = min(espaco_abaixo, bh * slide_h_in - 2 * pad_y)

        # Regra 1.2: Se há imagem grande (>=45%) ou se o espaço real até a borda inferior não comporta
        # título + corpo (>= 1.55 in), preserva o slide original intacto e cria slide novo!
        tem_img_grande = info.get("frac_imgs", 0.0) >= 0.45
        altura_minima_util = 1.55 if itens else 0.75
        if (tem_img_grande and height_in_bbox < altura_minima_util) or espaco_abaixo < altura_minima_util:
            slide_img = prs.slides.add_slide(prs.slide_layouts[6])
            _adicionar_imagem_contain(slide_img, info["png_original"], slide_w_in, slide_h_in)
            _clamp_formas_ao_slide(slide_img, slide_w_in, slide_h_in)
            _aplicar_notas(slide_img, _formatar_notas(slide_dados))
            num_corrente += 1
            if slide_dados.get("decisao") == "aprovado" and itens:
                criados = _adicionar_slide_conteudo(
                    prs, num_corrente, total_est + 1, slide_dados, tema, rodape_contexto=rodape_ctx
                )
                num_corrente += criados
                if ajustes_out is not None:
                    ajustes_out.append(
                        f"Slide '{titulo}': área livre insuficiente ({height_in_bbox:.2f} in); slide original preservado intacto e conteúdo movido para um slide novo."
                    )
            continue

        height_in = max(1.6, min(espaco_abaixo, height_in_bbox)) if not tem_img_grande else height_in_bbox

        img_box_pdf: tuple[float, float, float, float] | None = None
        if tem_img_nova_pdf:
            if width_in >= 6.2:
                img_w_in = min(4.2, width_in * 0.42)
                width_in = max(3.2, width_in - img_w_in - 0.25)
                img_box_pdf = (left_in + width_in + 0.25, top_in + 0.15, img_w_in, max(2.0, height_in - 0.25))
            else:
                img_left_alt = 8.1 if left_in < 4.5 else 0.55
                img_box_pdf = (img_left_alt, top_in + 0.15, 4.4, max(2.0, min(4.6, height_in)))

        slide = _criar_slide_com_titulo(prs)
        pic_fundo = _adicionar_imagem_contain(slide, info["png_limpo"], slide_w_in, slide_h_in)
        _marcar_decorativo(pic_fundo)

        # Amostra região do título e do corpo separadamente
        alt_tit_faixa = min(0.95, max(0.55, height_in * 0.28))
        bg_tit, desvio_tit = _analisar_variancia_e_cor_regiao(
            info["png_limpo"], left_in / slide_w_in, top_in / slide_h_in, width_in / slide_w_in, alt_tit_faixa / slide_h_in
        )
        top_corpo_est = min(slide_h_in - 0.6, top_in + alt_tit_faixa + 0.05)
        alt_corpo_est = max(0.55, height_in - alt_tit_faixa - 0.05)
        bg_corp, desvio_corp = _analisar_variancia_e_cor_regiao(
            info["png_limpo"], left_in / slide_w_in, top_corpo_est / slide_h_in, width_in / slide_w_in, alt_corpo_est / slide_h_in
        )

        # Caso "Objetivos da Aula 02": título caiu sobre foto clara/complexa logo acima de uma faixa sólida escura
        # -> move o título para dentro da faixa sólida junto com o corpo!
        if desvio_tit > 34.0 and desvio_corp <= 28.0:
            # Desce top_in até encontrar a borda da faixa uniforme do corpo
            novo_top = top_corpo_est
            passo = max(0.08, alt_tit_faixa / 4.0)
            y_probe = top_in
            while y_probe < top_corpo_est:
                _, d_p = _analisar_variancia_e_cor_regiao(
                    info["png_limpo"], left_in / slide_w_in, y_probe / slide_h_in, width_in / slide_w_in, 0.25 / slide_h_in
                )
                if d_p <= 28.0:
                    novo_top = y_probe
                    break
                y_probe += passo
            delta_y = max(0.0, novo_top - top_in)
            top_in = novo_top
            height_in = max(1.15, height_in - delta_y)
            if ajustes_out is not None:
                ajustes_out.append(
                    f"Slide '{titulo}': título movido para dentro da faixa uniforme para garantir contraste."
                )

        alt_tit_in = min(0.95, max(0.50, height_in * 0.30))
        alt_corpo_in = max(0.70, height_in - alt_tit_in - 0.08)

        cor_tit, p_tit, msg_t = amostrar_cor_e_contraste_regiao(
            info["png_limpo"], left_in / slide_w_in, top_in / slide_h_in, width_in / slide_w_in, alt_tit_in / slide_h_in,
            tema.cor_titulo, texto_grande=True,
        )
        cor_corpo, p_corp, msg_c = amostrar_cor_e_contraste_regiao(
            info["png_limpo"], left_in / slide_w_in, (top_in + alt_tit_in) / slide_h_in, width_in / slide_w_in, alt_corpo_in / slide_h_in,
            (24, 24, 27), texto_grande=False,
        )
        if ajustes_out is not None:
            for m in (msg_t, msg_c):
                if m and m not in ajustes_out:
                    ajustes_out.append(m)

        if p_tit or p_corp:
            painel = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(max(0.15, left_in - 0.12)),
                Inches(max(0.15, top_in - 0.10)),
                Inches(min(slide_w_in - 0.30, width_in + 0.24)),
                Inches(min(slide_h_in - 0.30, height_in + 0.20)),
            )
            painel.fill.solid()
            painel.fill.fore_color.rgb = RGBColor(255, 255, 255)
            painel.line.color.rgb = _rgb(tema.cor_borda)
            _marcar_decorativo(painel)
            cor_tit = tema.cor_titulo
            cor_corpo = (24, 24, 27)

        tam_tit_req = min(28, max(20, int(slide_dados.get("tamanho_titulo_pt") or 26)))
        tit_aj, tam_tit, _, alt_tit_real = ajustar_titulo_para_area(titulo, width_in - 0.1, tam_tit_req, min_pt=20, max_linhas=2)
        alt_tit_in = max(alt_tit_real + 0.08, 0.48)
        top_corpo_in = top_in + alt_tit_in + 0.12
        alt_corpo_in = slide_h_in - 0.30 - top_corpo_in
        if alt_corpo_in < 0.70 and itens:
            # Mesmo após ajustar o título, não sobrou altura real para o corpo -> preserva imagem intacta e cria slide novo!
            slide_img = prs.slides.add_slide(prs.slide_layouts[6])
            _adicionar_imagem_contain(slide_img, info["png_original"], slide_w_in, slide_h_in)
            _clamp_formas_ao_slide(slide_img, slide_w_in, slide_h_in)
            _aplicar_notas(slide_img, _formatar_notas(slide_dados))
            num_corrente += 1
            if slide_dados.get("decisao") == "aprovado":
                criados = _adicionar_slide_conteudo(
                    prs, num_corrente, total_est + 1, slide_dados, tema, rodape_contexto=rodape_ctx
                )
                num_corrente += criados
            continue

        tam_corpo_req = max(FONTE_MINIMA_ABSOLUTA, int(slide_dados.get("tamanho_corpo_pt") or 20))
        blocos_corpo, tam_corpo = dividir_topicos_equilibrado(itens, width_in - 0.2, alt_corpo_in, tam_corpo_req)
        cabem = blocos_corpo[0] if blocos_corpo else []
        sobram = [item for bloco in blocos_corpo[1:] for item in bloco]

        tit_parte1 = formatar_titulo_parte(tit_aj, 1, 2) if sobram else tit_aj

        tb_tit = _configurar_placeholder_titulo(
            slide, Inches(left_in), Inches(top_in), Inches(width_in), Inches(alt_tit_in)
        )
        tf_tit = tb_tit.text_frame
        tf_tit.clear()
        tf_tit.word_wrap = True
        tf_tit.auto_size = MSO_AUTO_SIZE.NONE
        tf_tit.margin_top = 0
        tf_tit.margin_bottom = 0
        p_tit_el = tf_tit.paragraphs[0]
        p_tit_el.text = tit_parte1
        p_tit_el.font.name = tema.fonte_titulo
        p_tit_el.font.size = Pt(tam_tit)
        p_tit_el.font.bold = True
        p_tit_el.font.color.rgb = _rgb(cor_tit)

        tb_corpo = slide.shapes.add_textbox(
            Inches(left_in), Inches(top_corpo_in), Inches(width_in), Inches(alt_corpo_in)
        )
        _preencher_paragrafos_limpos(tb_corpo.text_frame, cabem, tema, tam_corpo, _rgb(cor_corpo))
        imgs_pdf = []
        if img_box_pdf is not None:
            origem = img_bytes_pdf if img_bytes_pdf else Path(str(img_path_pdf))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo}")
            pic_pdf = _adicionar_imagem_com_alt_text(
                slide,
                origem,
                alt_text,
                left=Inches(img_box_pdf[0]),
                top=Inches(img_box_pdf[1]),
                width=Inches(img_box_pdf[2]),
                max_height=Inches(img_box_pdf[3]),
            )
            imgs_pdf.append(pic_pdf)
        _clamp_formas_ao_slide(slide, slide_w_in, slide_h_in)
        _aplicar_notas(slide, _formatar_notas(slide_dados))
        _reordenar_sp_tree(slide, titulo=tb_tit, corpo=tb_corpo, imagens=imgs_pdf)
        _definir_idioma_runs(slide)
        num_corrente += 1

        if sobram:
            cont_dados = dict(slide_dados)
            cont_dados["titulo"] = formatar_titulo_parte(titulo, 2, 2)
            cont_dados["topicos"] = sobram
            criados = _adicionar_slide_conteudo(
                prs, num_corrente, total_est + 1, cont_dados, tema, rodape_contexto=rodape_ctx
            )
            num_corrente += criados
            if ajustes_out is not None:
                ajustes_out.append(
                    f"Slide '{titulo}': parte do conteúdo movida para slide de continuação para respeitar a área original."
                )

    _atualizar_numeracao_rodapes(prs, pular_capa=False)
    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def renderizar_slide_prs_png(prs: Presentation, slide_idx: int, *, largura_px: int = 1280) -> bytes:
    """Renderiza um slide de uma Presentation já aberta em PNG respeitando slide_width x slide_height."""
    slide = prs.slides[slide_idx]
    slide_w_in, slide_h_in = _dimensoes_slide_in(prs)
    px_per_in = largura_px / slide_w_in
    altura_px = max(1, int(round(slide_h_in * px_per_in)))

    bg_rgb = (255, 255, 255)
    try:
        if slide.background.fill.type is not None and slide.background.fill.fore_color.rgb:
            c = slide.background.fill.fore_color.rgb
            bg_rgb = (c[0], c[1], c[2])
    except Exception:
        pass

    canvas = Image.new("RGB", (largura_px, altura_px), bg_rgb)
    draw = ImageDraw.Draw(canvas)

    def _carregar_fonte(pt: int, bold: bool = False):
        px = max(10, int(round((pt / 72.0) * px_per_in)))
        candidatos = (
            ["C:/Windows/Fonts/calibrib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
            if bold
            else ["C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/arial.ttf"]
        )
        for c in candidatos:
            if Path(c).is_file():
                try:
                    return ImageFont.truetype(c, px)
                except Exception:
                    pass
        return ImageFont.load_default()

    for sh in slide.shapes:
        x0 = int(round((sh.left / 914400.0) * px_per_in))
        y0 = int(round((sh.top / 914400.0) * px_per_in))
        w = max(1, int(round((sh.width / 914400.0) * px_per_in)))
        h = max(1, int(round((sh.height / 914400.0) * px_per_in)))

        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            try:
                with Image.open(BytesIO(sh.image.blob)).convert("RGBA") as pic:
                    pic_r = pic.resize((w, h), Image.Resampling.LANCZOS)
                    canvas.paste(pic_r, (x0, y0), pic_r)
            except Exception:
                pass
            continue

        # Forma preenchida (retângulo, card arredondado, linha decorativa)
        fill_rgb = None
        outline_rgb = None
        try:
            if sh.fill.type == 1 and sh.fill.fore_color.rgb:
                c = sh.fill.fore_color.rgb
                fill_rgb = (c[0], c[1], c[2])
        except Exception:
            pass
        try:
            if sh.line and sh.line.fill.type == 1 and sh.line.color.rgb:
                c = sh.line.color.rgb
                outline_rgb = (c[0], c[1], c[2])
        except Exception:
            pass

        if fill_rgb or outline_rgb:
            radius = min(22, h // 4) if getattr(sh, "auto_shape_type", None) == MSO_SHAPE.ROUNDED_RECTANGLE else 0
            if radius > 0:
                draw.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=radius, fill=fill_rgb, outline=outline_rgb, width=1)
            else:
                draw.rectangle([x0, y0, x0 + w, y0 + h], fill=fill_rgb, outline=outline_rgb)

        if sh.has_text_frame and sh.text_frame.text.strip():
            cy = y0 + 4
            for p in sh.text_frame.paragraphs:
                txt = p.text.strip()
                if not txt:
                    continue
                pt = int(p.font.size.pt) if p.font.size else 20
                bold = bool(p.font.bold)
                cor = (24, 24, 27)
                try:
                    if p.font.color and p.font.color.rgb:
                        c = p.font.color.rgb
                        cor = (c[0], c[1], c[2])
                except Exception:
                    pass
                fonte = _carregar_fonte(pt, bold=bold)
                # Word wrap real por largura em pixels
                palavras = txt.split()
                linhas: list[str] = []
                atual = ""
                for pal in palavras:
                    cand = f"{atual} {pal}".strip()
                    if draw.textlength(cand, font=fonte) <= max(40, w - 12) or not atual:
                        atual = cand
                    else:
                        linhas.append(atual)
                        atual = pal
                if atual:
                    linhas.append(atual)
                lh = int(round((pt / 72.0) * px_per_in * 1.24))
                for lin in linhas:
                    draw.text((x0 + 6, cy), lin, fill=cor, font=fonte)
                    cy += lh
                cy += int(round((10.0 / 72.0) * px_per_in))

    out = BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def renderizar_pptx_slide_png(pptx_bytes: bytes, slide_idx: int, *, largura_px: int = 1280) -> bytes:
    """Renderiza um slide de um arquivo PPTX em PNG respeitando exatamente slide_width x slide_height."""
    prs = Presentation(BytesIO(pptx_bytes))
    return renderizar_slide_prs_png(prs, slide_idx, largura_px=largura_px)
