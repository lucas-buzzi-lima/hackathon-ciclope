"""Extração de conteúdo e metadados de acessibilidade de PPTX, PDF e Plano de Ensino.

Responsabilidade da Pessoa 1 (Arthur — Task 1.1).
Alimenta `app/acessibilidade.py` (Task 1.2) e `app/analisador.py` (Tasks 1.3/1.4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import docx
import pymupdf
from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import PP_ALIGN

from app.schemas import ImagemSlide, SlideConteudo

RGB = tuple[int, int, int]

_PLACEHOLDERS_TITULO = {
    PP_PLACEHOLDER.TITLE,
    PP_PLACEHOLDER.CENTER_TITLE,
    PP_PLACEHOLDER.VERTICAL_TITLE,
}


@dataclass
class ImagemExtraida:
    id: str
    alt: str = ""
    caminho: str | None = None
    mime_type: str = "image/png"

    def to_schema(self, url: str | None = None) -> ImagemSlide:
        return ImagemSlide(id=self.id, alt=self.alt, caminho=self.caminho, url=url)


@dataclass
class SlideExtraido:
    id: str
    numero: int
    origem: Literal["pptx", "pdf"]
    titulo: str = ""
    topicos: list[str] = field(default_factory=list)
    notas: str = ""
    imagens: list[ImagemExtraida] = field(default_factory=list)
    pagina_imagem_caminho: str | None = None
    menor_fonte_pt: float | None = None
    pares_cores: list[tuple] = field(default_factory=list)
    total_palavras: int = 0
    tem_titulo: bool = False
    entrelinhas: list[float] = field(default_factory=list)
    tem_texto_justificado: bool = False
    max_chars_linha_estimado: int | None = None
    espacos_paragrafo: list[float] = field(default_factory=list)
    urls_cruas: list[str] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)
    possivel_imagem_de_texto: bool = False
    entrelinha_implicita: bool = False
    espaco_paragrafo_implicito: bool = False

    def to_slide_conteudo(self) -> SlideConteudo:
        return SlideConteudo(
            titulo=self.titulo or f"Slide {self.numero} (sem título)",
            topicos=list(self.topicos),
            notas=self.notas,
            imagens=[img.to_schema() for img in self.imagens],
        )


# --------------------------------------------------------------------------- helpers internos


def _limpar_texto(texto: str) -> str:
    texto = texto.replace("\x0b", "\n").replace("\r\n", "\n").replace("\r", "\n")
    linhas = [re.sub(r"[ \t]+", " ", linha).strip() for linha in texto.split("\n")]
    return "\n".join(linha for linha in linhas if linha)


def _contar_palavras(titulo: str, topicos: list[str]) -> int:
    tudo = " ".join([titulo, *topicos]).strip()
    return len(re.findall(r"\S+", tudo))


def _rgb_de_cor_pptx(color_format) -> RGB | None:
    try:
        if color_format is None or color_format.type is None:
            return None
        rgb = color_format.rgb
        if rgb is None:
            return None
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
    except Exception:
        return None


def _cor_fundo_fill(fill) -> RGB | None:
    try:
        if fill is None or fill.type != MSO_FILL.SOLID:
            return None
        return _rgb_de_cor_pptx(fill.fore_color)
    except Exception:
        return None


_ALT_GENERICO_RE = re.compile(
    r"^(?:"
    r"(?:picture|imagem|image|graphic|grafico|figura|img)\s*\d*"
    r"|[^\s/\\]+\.(?:png|jpe?g|gif|webp|bmp|svg|tiff?|emf|wmf)"
    r")$",
    re.IGNORECASE,
)


def _alt_eh_valido(texto: str) -> bool:
    t = texto.strip()
    if not t:
        return False
    return not bool(_ALT_GENERICO_RE.match(t))


def _extrair_alt_text_shape(shape) -> str:
    try:
        el = shape._element
        nv_pic = getattr(el, "nvPicPr", None)
        if nv_pic is not None and getattr(nv_pic, "cNvPr", None) is not None:
            cnv = nv_pic.cNvPr
            descr = (cnv.get("descr") or "").strip()
            if _alt_eh_valido(descr):
                return descr
            title = (cnv.get("title") or "").strip()
            if _alt_eh_valido(title):
                return title
    except Exception:
        pass
    return ""


def _iterar_shapes(shapes):
    """Itera shapes de um slide, expandindo grupos recursivamente."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iterar_shapes(shape.shapes)
        else:
            yield shape


def _eh_shape_titulo(shape, title_shape) -> bool:
    if title_shape is not None and shape == title_shape:
        return True
    try:
        if shape.is_placeholder and shape.placeholder_format.type in _PLACEHOLDERS_TITULO:
            return True
    except Exception:
        pass
    return False


def _rgb_de_int_pdf(cor_int: int | None) -> RGB | None:
    if cor_int is None:
        return None
    r = (cor_int >> 16) & 0xFF
    g = (cor_int >> 8) & 0xFF
    b = cor_int & 0xFF
    return (r, g, b)


_URL_CRUA_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'\]\)]+", re.IGNORECASE)

_ALINHAMENTOS_JUSTIFICADOS = {
    a
    for nome in ("JUSTIFY", "JUSTIFY_LOW", "DISTRIBUTE", "THAI_DISTRIBUTE")
    if (a := getattr(PP_ALIGN, nome, None)) is not None
}


def _largura_media_char_in(tamanho_pt: float) -> float:
    """Fórmula copiada de app/verificador_layout.py (_largura_media_char_in) sem editar o arquivo do Dev A."""
    pt = max(1.0, float(tamanho_pt))
    return (pt / 72.0) * 0.56


def _extrair_urls_cruas_texto(texto: str, destino: list[str]) -> None:
    for match in _URL_CRUA_RE.findall(texto or ""):
        limpa = match.rstrip(".,;:!?)")
        if limpa and limpa not in destino:
            destino.append(limpa)


# --------------------------------------------------------------------------- extração de PPTX


def extrair_pptx(
    caminho: str | Path,
    pasta_imagens: str | Path | None = None,
) -> list[SlideExtraido]:
    """Extrai slides, textos, notas, tamanhos de fonte, cores e imagens (+ alt-text) de um PPTX."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo PPTX não encontrado: {caminho}")

    pasta_img = Path(pasta_imagens) if pasta_imagens else None
    if pasta_img:
        pasta_img.mkdir(parents=True, exist_ok=True)

    prs = Presentation(str(caminho))
    area_slide_emu = max(1.0, float(prs.slide_width or 1) * float(prs.slide_height or 1))
    slides_out: list[SlideExtraido] = []

    for idx, slide in enumerate(prs.slides, start=1):
        slide_id = f"s{idx}"
        fundo_slide: RGB = _cor_fundo_fill(slide.background.fill) or (255, 255, 255)
        title_shape = slide.shapes.title

        titulo = ""
        topicos: list[str] = []
        imagens: list[ImagemExtraida] = []
        tamanhos_pt: list[float] = []
        pares_cores: list[tuple[RGB, RGB]] = []
        entrelinhas: list[float] = []
        espacos_paragrafo: list[float] = []
        urls_cruas: list[str] = []
        links: list[tuple[str, str]] = []
        tem_texto_justificado = False
        max_chars_linha_estimado: int | None = None
        tem_imagem_grande = False
        entrelinha_implicita = False
        espaco_paragrafo_implicito = False
        img_seq = 0

        for shape in _iterar_shapes(slide.shapes):
            # Imagens
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                img_seq += 1
                img_id = f"img-{slide_id}-{img_seq}"
                alt = _extrair_alt_text_shape(shape)
                try:
                    area_img = max(0, int(shape.width)) * max(0, int(shape.height))
                    if (area_img / area_slide_emu) >= 0.35:
                        tem_imagem_grande = True
                except Exception:
                    pass
                caminho_salvo: str | None = None
                mime = "image/png"
                try:
                    ext = (shape.image.ext or "png").lstrip(".")
                    mime = shape.image.content_type or f"image/{ext}"
                    if pasta_img:
                        destino = pasta_img / f"{img_id}.{ext}"
                        destino.write_bytes(shape.image.blob)
                        caminho_salvo = str(destino)
                except Exception:
                    pass
                imagens.append(
                    ImagemExtraida(id=img_id, alt=alt, caminho=caminho_salvo, mime_type=mime)
                )
                continue

            # Tabelas
            if shape.has_table:
                for row in shape.table.rows:
                    celulas = [_limpar_texto(c.text) for c in row.cells]
                    linha = " | ".join(c for c in celulas if c)
                    if linha:
                        topicos.append(linha)
                        _extrair_urls_cruas_texto(linha, urls_cruas)
                    for c in row.cells:
                        for p in c.text_frame.paragraphs:
                            if p.alignment in _ALINHAMENTOS_JUSTIFICADOS and p.text.strip():
                                tem_texto_justificado = True
                            if p.font.size is not None:
                                tamanhos_pt.append(round(p.font.size.pt, 1))
                            for run in p.runs:
                                if run.font.size is not None:
                                    tamanhos_pt.append(round(run.font.size.pt, 1))
                                try:
                                    addr = run.hyperlink.address if run.hyperlink else None
                                except Exception:
                                    addr = None
                                if addr:
                                    par_link = (_limpar_texto(run.text), addr.strip())
                                    if par_link not in links:
                                        links.append(par_link)
                continue

            # Textos
            if not shape.has_text_frame:
                continue

            fundo_shape = _cor_fundo_fill(getattr(shape, "fill", None)) or fundo_slide
            eh_tit = _eh_shape_titulo(shape, title_shape)
            try:
                largura_shape_in = float(shape.width) / 914400.0 if shape.width else 0.0
            except Exception:
                largura_shape_in = 0.0

            paragrafos_nao_vazios = [
                (p, _limpar_texto(p.text))
                for p in shape.text_frame.paragraphs
                if _limpar_texto(p.text)
            ]
            qtd_paragrafos_caixa = len(paragrafos_nao_vazios)

            for p_idx, (p, txt) in enumerate(paragrafos_nao_vazios):
                _extrair_urls_cruas_texto(txt, urls_cruas)
                if p.alignment in _ALINHAMENTOS_JUSTIFICADOS:
                    tem_texto_justificado = True

                tam_p = round(p.font.size.pt, 1) if p.font.size is not None else None
                bold_p = bool(p.font.bold)
                if tam_p is not None:
                    tamanhos_pt.append(tam_p)

                cor_p = _rgb_de_cor_pptx(p.font.color)
                if cor_p is not None:
                    pares_cores.append((cor_p, fundo_shape, tam_p, bold_p))

                tamanhos_paragrafo: list[float] = [tam_p] if tam_p is not None else []
                for run in p.runs:
                    if not run.text.strip():
                        continue
                    tam_r = round(run.font.size.pt, 1) if run.font.size is not None else tam_p
                    bold_r = bool(run.font.bold) if run.font.bold is not None else bold_p
                    if run.font.size is not None:
                        tam_run_pt = round(run.font.size.pt, 1)
                        tamanhos_pt.append(tam_run_pt)
                        tamanhos_paragrafo.append(tam_run_pt)
                    cor_r = _rgb_de_cor_pptx(run.font.color)
                    if cor_r is not None:
                        pares_cores.append((cor_r, fundo_shape, tam_r, bold_r))
                    elif fundo_shape != (255, 255, 255) and cor_p is None:
                        # Fundo colorido com cor de texto padrão (preto)
                        pares_cores.append(((0, 0, 0), fundo_shape, tam_r, bold_r))
                    try:
                        addr = run.hyperlink.address if run.hyperlink else None
                    except Exception:
                        addr = None
                    if addr:
                        par_link = (_limpar_texto(run.text), addr.strip())
                        if par_link not in links:
                            links.append(par_link)

                tam_efetivo = min(tamanhos_paragrafo) if tamanhos_paragrafo else None

                # Estimativa de caracteres por linha (ignora título; usa min(len real, capacidade da caixa))
                if not eh_tit and largura_shape_in > 0 and tam_efetivo is not None and tam_efetivo > 0:
                    capacidade = int(largura_shape_in / _largura_media_char_in(tam_efetivo))
                    chars_est = min(len(txt), capacidade)
                    if max_chars_linha_estimado is None or chars_est > max_chars_linha_estimado:
                        max_chars_linha_estimado = chars_est

                # Entrelinha e espaço entre parágrafos (apenas parágrafos de corpo; ignora título)
                if not eh_tit:
                    entrelinha_p: float | None = None
                    ls = p.line_spacing
                    if ls is None:
                        entrelinha_p = 1.0
                        entrelinha_implicita = True
                    elif hasattr(ls, "pt"):
                        if tam_efetivo and tam_efetivo > 0:
                            entrelinha_p = round(float(ls.pt) / tam_efetivo, 2)
                    elif isinstance(ls, (int, float)) and ls > 0:
                        val_ls = float(ls)
                        if val_ls > 100:
                            if tam_efetivo and tam_efetivo > 0:
                                entrelinha_p = round((val_ls / 12700.0) / tam_efetivo, 2)
                        else:
                            entrelinha_p = round(val_ls, 2)
                    if entrelinha_p is not None:
                        entrelinhas.append(entrelinha_p)

                    # Espaço entre parágrafos: apenas caixas com 2+ parágrafos, ignorando o último
                    if qtd_paragrafos_caixa >= 2 and p_idx < qtd_paragrafos_caixa - 1:
                        sp = p.space_after if p.space_after is not None else p.space_before
                        if sp is None:
                            espacos_paragrafo.append(0.0)
                            espaco_paragrafo_implicito = True
                        elif hasattr(sp, "pt"):
                            if float(sp.pt) == 0.0:
                                espacos_paragrafo.append(0.0)
                            elif tam_efetivo and tam_efetivo > 0:
                                altura_linha_pt = tam_efetivo * (entrelinha_p if entrelinha_p else 1.0)
                                espacos_paragrafo.append(round(float(sp.pt) / altura_linha_pt, 2))

                if eh_tit and not titulo:
                    titulo = txt.replace("\n", " ")
                else:
                    for sublinha in txt.split("\n"):
                        if sublinha:
                            topicos.append(sublinha)

        notas = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notas = _limpar_texto(slide.notes_slide.notes_text_frame.text)
        except Exception:
            notas = ""

        # Dedup mantendo ordem nos pares de cores
        pares_unicos = list(dict.fromkeys(pares_cores))
        total_palavras = _contar_palavras(titulo, topicos)

        slides_out.append(
            SlideExtraido(
                id=slide_id,
                numero=idx,
                origem="pptx",
                titulo=titulo,
                topicos=topicos,
                notas=notas,
                imagens=imagens,
                menor_fonte_pt=min(tamanhos_pt) if tamanhos_pt else None,
                pares_cores=pares_unicos,
                total_palavras=total_palavras,
                tem_titulo=bool(titulo.strip()),
                entrelinhas=entrelinhas,
                tem_texto_justificado=tem_texto_justificado,
                max_chars_linha_estimado=max_chars_linha_estimado,
                espacos_paragrafo=espacos_paragrafo,
                urls_cruas=urls_cruas,
                links=links,
                possivel_imagem_de_texto=bool(tem_imagem_grande and total_palavras == 0),
                entrelinha_implicita=entrelinha_implicita,
                espaco_paragrafo_implicito=espaco_paragrafo_implicito,
            )
        )

    return slides_out


# --------------------------------------------------------------------------- extração de PDF (slides)


def extrair_pdf_slides(
    caminho: str | Path,
    pasta_imagens: str | Path | None = None,
    *,
    max_paginas: int = 40,
    dpi: int = 120,
) -> list[SlideExtraido]:
    """Extrai texto, tamanhos de fonte, cores e miniaturas PNG de slides em PDF."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo PDF não encontrado: {caminho}")

    pasta_img = Path(pasta_imagens) if pasta_imagens else None
    if pasta_img:
        pasta_img.mkdir(parents=True, exist_ok=True)

    slides_out: list[SlideExtraido] = []

    with pymupdf.open(str(caminho)) as doc:
        total = min(len(doc), max_paginas)
        for idx in range(total):
            num = idx + 1
            slide_id = f"s{num}"
            page = doc[idx]
            dados = page.get_text("dict")

            linhas_com_fonte: list[tuple[str, float]] = []
            tamanhos_pt: list[float] = []
            pares_cores: list[tuple[RGB, RGB]] = []
            urls_cruas: list[str] = []
            links: list[tuple[str, str]] = []
            max_chars_linha_estimado: int | None = None
            area_imgs_pdf = 0.0
            area_pagina_pdf = max(1.0, float(page.rect.width) * float(page.rect.height))
            fundo_padrao: RGB = (255, 255, 255)

            for bloco in dados.get("blocks", []):
                if bloco.get("type") == 1:
                    bbox = bloco.get("bbox")
                    if bbox and len(bbox) == 4:
                        area_imgs_pdf += max(0.0, float(bbox[2]) - float(bbox[0])) * max(
                            0.0, float(bbox[3]) - float(bbox[1])
                        )
                    continue
                if bloco.get("type") != 0:
                    continue
                bbox_txt = bloco.get("bbox")
                largura_bloco_in = (
                    max(0.0, float(bbox_txt[2]) - float(bbox_txt[0])) / 72.0
                    if bbox_txt and len(bbox_txt) == 4
                    else 0.0
                )
                for linha in bloco.get("lines", []):
                    spans = linha.get("spans", [])
                    texto_linha = _limpar_texto("".join(s.get("text", "") for s in spans))
                    if not texto_linha:
                        continue
                    _extrair_urls_cruas_texto(texto_linha, urls_cruas)
                    maior_span = 0.0
                    menor_span_linha: float | None = None
                    for s in spans:
                        if not s.get("text", "").strip():
                            continue
                        sz = round(float(s.get("size", 0.0)), 1)
                        if sz > 0:
                            tamanhos_pt.append(sz)
                            maior_span = max(maior_span, sz)
                            menor_span_linha = sz if menor_span_linha is None else min(menor_span_linha, sz)
                        cor = _rgb_de_int_pdf(s.get("color"))
                        if cor is not None:
                            tam_span = round(float(sz), 1) if sz and sz > 0 else None
                            bold_span = bool(int(s.get("flags") or 0) & 16)
                            pares_cores.append((cor, fundo_padrao, tam_span, bold_span))
                    eh_primeira_titulo = len(linhas_com_fonte) == 0 and maior_span >= 16.0
                    if not eh_primeira_titulo and largura_bloco_in > 0 and menor_span_linha and menor_span_linha > 0:
                        capacidade = int(largura_bloco_in / _largura_media_char_in(menor_span_linha))
                        chars_est = min(len(texto_linha), capacidade)
                        if max_chars_linha_estimado is None or chars_est > max_chars_linha_estimado:
                            max_chars_linha_estimado = chars_est
                    linhas_com_fonte.append((texto_linha, maior_span))

            try:
                for lnk in page.get_links():
                    uri = (lnk.get("uri") or "").strip()
                    if not uri:
                        continue
                    rect_lnk = lnk.get("from")
                    txt_lnk = _limpar_texto(page.get_textbox(rect_lnk)) if rect_lnk else ""
                    par_lnk = (txt_lnk, uri)
                    if par_lnk not in links:
                        links.append(par_lnk)
            except Exception:
                pass

            titulo = ""
            topicos: list[str] = []
            if linhas_com_fonte:
                # Heurística: primeira linha com fonte >= 16pt (ou a maior fonte das 2 primeiras linhas)
                primeira_txt, primeira_sz = linhas_com_fonte[0]
                if primeira_sz >= 16.0 or len(linhas_com_fonte) == 1:
                    titulo = primeira_txt
                    topicos = [t for t, _ in linhas_com_fonte[1:]]
                else:
                    # Slide sem destaque claro de título
                    topicos = [t for t, _ in linhas_com_fonte]

            pagina_png: str | None = None
            if pasta_img:
                pix = page.get_pixmap(dpi=dpi)
                destino = pasta_img / f"pdf_{slide_id}.png"
                pix.save(str(destino))
                pagina_png = str(destino)

            total_palavras = _contar_palavras(titulo, topicos)
            cobertura_img_pdf = min(1.0, area_imgs_pdf / area_pagina_pdf)

            slides_out.append(
                SlideExtraido(
                    id=slide_id,
                    numero=num,
                    origem="pdf",
                    titulo=titulo,
                    topicos=topicos,
                    notas="",
                    imagens=[],
                    pagina_imagem_caminho=pagina_png,
                    menor_fonte_pt=min(tamanhos_pt) if tamanhos_pt else None,
                    pares_cores=list(dict.fromkeys(pares_cores)),
                    total_palavras=total_palavras,
                    tem_titulo=bool(titulo.strip()),
                    max_chars_linha_estimado=max_chars_linha_estimado,
                    urls_cruas=urls_cruas,
                    links=links,
                    possivel_imagem_de_texto=bool(cobertura_img_pdf > 0.60 and total_palavras < 15),
                )
            )

    return slides_out


def extrair_slides(
    caminho: str | Path,
    pasta_imagens: str | Path | None = None,
) -> list[SlideExtraido]:
    """Despacha automaticamente para extração de PPTX ou PDF conforme a extensão."""
    caminho = Path(caminho)
    ext = caminho.suffix.lower()
    if ext == ".pptx":
        return extrair_pptx(caminho, pasta_imagens=pasta_imagens)
    if ext == ".pdf":
        return extrair_pdf_slides(caminho, pasta_imagens=pasta_imagens)
    raise ValueError(f"Formato de slides não suportado: '{ext}'. Envie .pptx ou .pdf.")


# --------------------------------------------------------------------------- extração de Plano de Ensino


def extrair_plano_ensino(
    caminho: str | Path | None = None,
    texto_colado: str | None = None,
    *,
    max_chars: int = 15000,
) -> str:
    """Extrai texto limpo do Plano de Ensino a partir de PDF, DOCX, TXT ou texto colado."""
    partes: list[str] = []

    if caminho is not None:
        caminho = Path(caminho)
        if not caminho.exists():
            raise FileNotFoundError(f"Plano de Ensino não encontrado: {caminho}")
        ext = caminho.suffix.lower()

        if ext == ".pdf":
            with pymupdf.open(str(caminho)) as doc:
                texto_pdf = "\n".join(page.get_text("text") for page in doc)
            if texto_pdf.strip():
                partes.append(_limpar_texto(texto_pdf))

        elif ext == ".docx":
            doc_word = docx.Document(str(caminho))
            linhas: list[str] = []
            for p in doc_word.paragraphs:
                t = _limpar_texto(p.text)
                if t:
                    linhas.append(t)
            for tabela in doc_word.tables:
                for row in tabela.rows:
                    celulas = [_limpar_texto(c.text) for c in row.cells]
                    linha = " | ".join(c for c in celulas if c)
                    if linha:
                        linhas.append(linha)
            if linhas:
                partes.append("\n".join(linhas))

        elif ext in {".txt", ".md"}:
            partes.append(_limpar_texto(caminho.read_text(encoding="utf-8", errors="replace")))

        else:
            raise ValueError(
                f"Formato de Plano de Ensino não suportado: '{ext}'. Envie .pdf, .docx ou .txt."
            )

    if texto_colado and texto_colado.strip():
        partes.append(_limpar_texto(texto_colado))

    combinado = "\n\n".join(p for p in partes if p).strip()
    if len(combinado) > max_chars:
        biblio_completa = extrair_bibliografia_plano(combinado)
        combinado = combinado[:max_chars].rstrip() + "\n[... conteúdo truncado pelo limite de tamanho]"
        if biblio_completa:
            bloco_bib = "\n".join(f"- {b}" for b in biblio_completa)
            combinado += f"\n\nBibliografia (extraída do plano completo):\n{bloco_bib}"
    return combinado


_BIBLIO_HEADER_RE = re.compile(
    r"^\s*(?:bibliografia(?:\s+b[aá]sica|\s+complementar|\s*\([^)]*\))?|refer[eê]ncias(?:\s+bibliogr[aá]ficas)?)\s*:?\s*$",
    re.IGNORECASE,
)
_NOVA_SECAO_RE = re.compile(
    r"^\s*(?:cronograma|avalia[cç][aã]o|metodologia|observa[cç][oõ]es|ementa|objetivos|conte[uú]do\s+program[aá]tico)\s*:?\s*$",
    re.IGNORECASE,
)


def extrair_bibliografia_plano(plano_texto: str | None) -> list[str]:
    """Extrai obras da Bibliografia Básica/Complementar presentes no Plano de Ensino."""
    if not plano_texto or not plano_texto.strip():
        return []

    linhas = [_limpar_texto(l) for l in plano_texto.splitlines()]
    em_biblio = False
    obras: list[str] = []

    for linha in linhas:
        if not linha:
            continue
        if _BIBLIO_HEADER_RE.match(linha):
            em_biblio = True
            continue
        if em_biblio and _NOVA_SECAO_RE.match(linha):
            em_biblio = False
            continue
        if em_biblio:
            item = re.sub(r"^[\-\•\*\d\.\)\s]+", "", linha).strip()
            if len(item) >= 12 and item not in obras:
                obras.append(item)

    return obras[:25]


def resumir_plano_ensino(plano_texto: str | None) -> dict[str, int]:
    """Conta Temas de Estudo (TE), Resultados de Aprendizagem (RA) e referências bibliográficas."""
    if not plano_texto or not plano_texto.strip():
        return {"temas": 0, "ras": 0, "bibliografia": 0}
    temas = set(re.findall(r"\bTE\s*[-–:]?\s*\d+\b", plano_texto, flags=re.IGNORECASE))
    if not temas:
        temas = set(re.findall(r"\b(?:Unidade|Tema|M[oó]dulo)\s+\d+\b", plano_texto, flags=re.IGNORECASE))
    ras = set(re.findall(r"\bRA\s*[-–:]?\s*\d+\b", plano_texto, flags=re.IGNORECASE))
    biblio = extrair_bibliografia_plano(plano_texto)
    return {"temas": len(temas), "ras": len(ras), "bibliografia": len(biblio)}
