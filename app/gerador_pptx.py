"""Gerador de apresentações PPTX modernas, acessíveis (com logo PUCPR) e preservação de design."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Inches, Pt

from app.acessibilidade import razao_contraste
from app.temas import TEMA_PADRAO, TemaSlide, obter_tema
from app.verificador_layout import (
    ALTURA_CORPO_IN,
    FONTE_MINIMA_ABSOLUTA,
    LARGURA_CORPO_COM_IMG_IN,
    LARGURA_CORPO_SEM_IMG_IN,
    dividir_topicos_para_caixa,
    limpar_marcador_e_nivel,
    verificar_transbordo_slide,
)

BASE_DIR = Path(__file__).resolve().parent.parent
LOGO_DIR = BASE_DIR / "logo"

SLIDE_LARGURA = Inches(13.333)
SLIDE_ALTURA = Inches(7.5)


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


def _inserir_logo(slide, tema: TemaSlide, *, left, top, height) -> None:
    logo = _obter_logo_pucpr(tema)
    if logo:
        pic = slide.shapes.add_picture(str(logo), left, top, height=height)
        pic._element._nvXxPr.cNvPr.set("descr", "Logo institucional da PUCPR")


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
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _aplicar_fundo(slide, tema)

    # Faixa lateral institucional
    faixa = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.55), SLIDE_ALTURA
    )
    faixa.fill.solid()
    faixa.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    faixa.line.fill.background()

    # Filete dourado decorativo
    filete = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(0), Inches(0.08), SLIDE_ALTURA
    )
    filete.fill.solid()
    filete.fill.fore_color.rgb = RGBColor(184, 138, 30) if tema.id == "academico_pucpr" else _rgb(tema.cor_borda)
    filete.line.fill.background()

    # Logo oficial da PUCPR no topo direito
    _inserir_logo(slide, tema, left=Inches(10.35), top=Inches(0.55), height=Inches(0.95))

    # Nome da matéria + turma no topo esquerdo
    etiqueta_materia = " · ".join(p for p in [nome_materia.strip(), turma_codigo.strip()] if p)
    if etiqueta_materia:
        caixa_mat = slide.shapes.add_textbox(Inches(1.2), Inches(1.25), Inches(8.8), Inches(0.5))
        p_mat = caixa_mat.text_frame.paragraphs[0]
        p_mat.text = etiqueta_materia.upper()
        p_mat.font.name = tema.fonte_corpo
        p_mat.font.size = Pt(14)
        p_mat.font.bold = True
        p_mat.font.color.rgb = _rgb(tema.cor_destaque)

    caixa_titulo = slide.shapes.add_textbox(Inches(1.2), Inches(1.95), Inches(10.8), Inches(2.6))
    tf_titulo = caixa_titulo.text_frame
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

    linhas_meta: list[str] = []
    if nome_professor.strip():
        linhas_meta.append(f"Prof. {nome_professor.strip()}")
    if subtitulo.strip():
        linhas_meta.append(subtitulo.strip())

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


def _formatar_notas(slide_dados: dict) -> str:
    linhas: list[str] = []
    notas = (slide_dados.get("notas") or "").strip()
    if notas:
        linhas.append(notas)

    motivo = (slide_dados.get("motivo") or "").strip()
    if motivo:
        linhas.append(f"Motivo da atualização: {motivo}")

    if slide_dados.get("verificacao_manual"):
        linhas.append("Atenção: este conteúdo requer verificação manual pelo professor.")

    referencias = slide_dados.get("referencias") or slide_dados.get("fontes") or []
    if referencias:
        linhas.append("Referências:")
        for ref in referencias:
            if isinstance(ref, dict):
                titulo = (ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
                url = (ref.get("url") or "").strip()
                linhas.append(f"- {titulo}: {url}" if url else f"- {titulo}")
            else:
                linhas.append(f"- {str(ref).strip()}")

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
) -> None:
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


def _preencher_paragrafos_limpos(tf, itens: list[str], tema: TemaSlide, tamanho_pt: int, cor_rgb: RGBColor) -> None:
    """Insere tópicos sem marcadores duplicados, aplicando recuo de nível 1 em subitens (Item 7)."""
    tf.clear()
    tf.word_wrap = True
    idx_p = 0
    for bruto in itens:
        texto, nivel = limpar_marcador_e_nivel(bruto)
        if not texto:
            continue
        p = tf.paragraphs[0] if idx_p == 0 else tf.add_paragraph()
        idx_p += 1
        p.level = nivel
        prefixo = "    ◦  " if nivel == 1 else "•  "
        p.text = f"{prefixo}{texto}"
        p.space_after = Pt(12 if nivel == 1 else 14)
        p.line_spacing = 1.2
        p.font.name = tema.fonte_corpo
        p.font.size = Pt(max(FONTE_MINIMA_ABSOLUTA, tamanho_pt - (1 if nivel == 1 else 0)))
        p.font.color.rgb = cor_rgb


def _adicionar_slide_conteudo(
    prs: Presentation,
    numero: int,
    total_slides: int,
    slide_dados: dict,
    tema: TemaSlide,
    *,
    rodape_contexto: str = "",
) -> int:
    """Adiciona 1 slide de conteúdo (ou 2 com continuação automática se exceder a caixa em 18pt)."""
    titulo_base = str(slide_dados.get("titulo") or f"Slide {numero}")
    topicos = slide_dados.get("topicos") or []
    if isinstance(topicos, str):
        topicos = [linha for linha in topicos.splitlines() if linha.strip()]
    itens_todos = [t for t in topicos if str(t).strip()]

    imagem_path = slide_dados.get("imagem_path")
    imagem_bytes = slide_dados.get("imagem_bytes")
    tem_imagem = bool(imagem_bytes or (imagem_path and Path(str(imagem_path)).is_file()))

    tamanho_tit = int(slide_dados.get("tamanho_titulo_pt") or tema.tamanho_titulo)
    tamanho_corp = int(slide_dados.get("tamanho_corpo_pt") or tema.tamanho_corpo)
    largura_util = LARGURA_CORPO_COM_IMG_IN if tem_imagem else LARGURA_CORPO_SEM_IMG_IN

    # Item 7: calcula fonte cabível (>= 18pt) e divide em continuação se ainda passar da caixa
    lay = verificar_transbordo_slide(
        titulo_base, itens_todos, tamanho_titulo_pt=tamanho_tit, tamanho_corpo_pt=tamanho_corp, tem_imagem=tem_imagem
    )
    tamanho_efetivo = lay.fonte_corpo_sugerida_pt if (lay.transborda and lay.fonte_corpo_sugerida_pt) else tamanho_corp

    blocos_slides: list[tuple[str, list[str], bool]] = []
    restante = list(itens_todos)
    parte = 0
    while True:
        cabem, sobram = dividir_topicos_para_caixa(restante, largura_util, ALTURA_CORPO_IN, tamanho_efetivo)
        tit_atual = titulo_base if parte == 0 else f"{titulo_base} (continuação)"
        blocos_slides.append((tit_atual, cabem, tem_imagem and parte == 0))
        if not sobram or parte >= 3:
            break
        restante = sobram
        parte += 1
        largura_util = LARGURA_CORPO_SEM_IMG_IN

    criados = 0
    for idx_b, (tit_b, itens_b, usa_img_b) in enumerate(blocos_slides):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _aplicar_fundo(slide, tema)

        topo = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_LARGURA, Inches(0.12)
        )
        topo.fill.solid()
        topo.fill.fore_color.rgb = _rgb(tema.cor_destaque)
        topo.line.fill.background()

        _inserir_logo(slide, tema, left=Inches(11.45), top=Inches(0.32), height=Inches(0.55))

        caixa_titulo = slide.shapes.add_textbox(Inches(0.75), Inches(0.36), Inches(10.4), Inches(1.05))
        tf_titulo = caixa_titulo.text_frame
        tf_titulo.word_wrap = True
        p_titulo = tf_titulo.paragraphs[0]
        p_titulo.text = tit_b
        p_titulo.font.name = tema.fonte_titulo
        p_titulo.font.size = Pt(tamanho_tit)
        p_titulo.font.bold = True
        p_titulo.font.color.rgb = _rgb(tema.cor_titulo)

        linha = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.75), Inches(1.44), Inches(2.2), Inches(0.06)
        )
        linha.fill.solid()
        linha.fill.fore_color.rgb = _rgb(tema.cor_destaque)
        linha.line.fill.background()

        largura_card = Inches(6.75) if usa_img_b else Inches(11.8)
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.75), Inches(1.75), largura_card, Inches(4.9)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = _cor_card(tema)
        card.line.color.rgb = _rgb(tema.cor_borda)
        card.line.width = Pt(1)

        caixa_corpo = slide.shapes.add_textbox(
            Inches(1.1), Inches(2.0), largura_card - Inches(0.7), Inches(4.35)
        )
        _preencher_paragrafos_limpos(caixa_corpo.text_frame, itens_b, tema, tamanho_efetivo, _rgb(tema.cor_texto))

        if usa_img_b:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {tit_b}")
            _adicionar_imagem_com_alt_text(slide, origem, alt_text)

        rodape = slide.shapes.add_textbox(Inches(0.75), Inches(6.92), Inches(11.8), Inches(0.4))
        p_rodape = rodape.text_frame.paragraphs[0]
        num_exib = numero + idx_b
        partes_rodape = [f"Slide {num_exib}/{max(total_slides, num_exib)}"]
        if rodape_contexto:
            partes_rodape.append(rodape_contexto)
        if slide_dados.get("novo_slide"):
            partes_rodape.append("Novo slide (Plano de Ensino)")
        p_rodape.text = " · ".join(partes_rodape)
        p_rodape.font.name = tema.fonte_corpo
        p_rodape.font.size = Pt(tema.tamanho_rodape)
        p_rodape.font.color.rgb = _rgb(tema.cor_texto) if tema.id == "alto_contraste" else RGBColor(110, 110, 120)

        _aplicar_notas(slide, _formatar_notas(slide_dados))
        criados += 1

    return criados


def _coletar_referencias_unicas(slides_ativos: list[dict]) -> list[str]:
    vistos: set[str] = set()
    lista: list[str] = []
    for s in slides_ativos:
        refs = s.get("referencias") or s.get("fontes") or []
        for r in refs:
            if isinstance(r, dict):
                titulo = (r.get("titulo") or r.get("fonte") or "").strip()
                url = (r.get("url") or "").strip()
                texto = f"{titulo} ({url})" if url else titulo
            else:
                texto = str(r).strip()
            chave = texto.lower()
            if texto and chave not in vistos:
                vistos.add(chave)
                lista.append(texto)
    return lista[:8]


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
) -> bytes:
    """Gera um arquivo PPTX em memória nos temas acessíveis e retorna os bytes."""
    tema = obter_tema(tema_id)
    prs = Presentation()
    prs.slide_width = SLIDE_LARGURA
    prs.slide_height = SLIDE_ALTURA

    _adicionar_capa(
        prs,
        titulo_apresentacao,
        subtitulo_apresentacao,
        tema,
        nome_materia=nome_materia,
        nome_professor=nome_professor,
        turma_codigo=turma_codigo,
    )

    slides_ativos = [s for s in slides if s.get("decisao") != "descartado"]
    refs_unicas = _coletar_referencias_unicas(slides_ativos) if incluir_slide_referencias else []
    total_conteudo = len(slides_ativos) + (1 if refs_unicas else 0)
    rodape_ctx = " · ".join(
        p for p in [nome_materia.strip(), f"Prof. {nome_professor.strip()}" if nome_professor.strip() else ""] if p
    )

    for idx, slide_dados in enumerate(slides_ativos, start=1):
        _adicionar_slide_conteudo(
            prs, idx, total_conteudo, slide_dados, tema, rodape_contexto=rodape_ctx
        )

    if refs_unicas:
        _adicionar_slide_conteudo(
            prs,
            total_conteudo,
            total_conteudo,
            {
                "titulo": "Referências da Aula",
                "topicos": refs_unicas,
                "notas": "Referências consolidadas automaticamente a partir da Bibliografia do Plano de Ensino e fontes verificadas.",
            },
            tema,
            rodape_contexto=rodape_ctx,
        )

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


def _inserir_slide_continuacao_mesmo_layout(
    prs: Presentation,
    slide_ref,
    titulo: str,
    topicos: list[str],
    notas: str,
    tamanho_pt: int,
) -> None:
    """Adiciona um slide de continuação usando o mesmo layout/template do deck original."""
    layout = slide_ref.slide_layout
    novo = prs.slides.add_slide(layout)
    if novo.shapes.title and novo.shapes.title.has_text_frame:
        novo.shapes.title.text = f"{titulo} (continuação)"
    for sh in novo.placeholders:
        if sh != novo.shapes.title and sh.has_text_frame:
            tf = sh.text_frame
            tf.clear()
            for i, t in enumerate(topicos):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = t
                p.font.size = Pt(max(FONTE_MINIMA_ABSOLUTA, tamanho_pt))
            break
    _aplicar_notas(novo, notas)


def atualizar_pptx_preservando_design_bytes(
    caminho_original: str | Path,
    slides: list[dict],
    avisos_out: list[str] | None = None,
) -> bytes:
    """Regra rígida (Item 4): altera apenas caixas de texto existentes, mantém slides sem pendência
    intactos, nunca cria caixas sobre imagens e gera slide de continuação se não couber."""
    prs = Presentation(str(caminho_original))

    indices_para_remover: list[int] = []
    continuacoes_para_adicionar: list[tuple[int, object, str, list[str], str, int]] = []
    novos_slides: list[dict] = []

    for pos, slide_dados in enumerate(slides):
        sid = str(slide_dados.get("id") or "")
        eh_novo = sid.startswith("s-novo") or sid.startswith("s5-novo") or bool(slide_dados.get("novo_slide"))
        decisao = slide_dados.get("decisao", "aprovado")

        if eh_novo or pos >= len(prs.slides):
            if decisao != "descartado":
                novos_slides.append(slide_dados)
            continue

        if decisao == "descartado":
            indices_para_remover.append(pos)
            continue

        imagem_path = slide_dados.get("imagem_path")
        imagem_bytes = slide_dados.get("imagem_bytes")
        tem_img_nova = bool(
            slide_dados.get("imagem_adicionada")
            and (imagem_bytes or (imagem_path and Path(str(imagem_path)).is_file()))
        )

        # Slides mantidos originais sem imagem nova ficam 100% intactos
        if decisao == "original" and not tem_img_nova:
            continue

        slide_ppt = prs.slides[pos]
        if decisao == "original" and tem_img_nova:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Imagem do slide {pos + 1}")
            _adicionar_imagem_com_alt_text(
                slide_ppt, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )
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

        # Procura APENAS caixas de texto existentes (sem criar caixas novas!) que não sobreponham imagens
        caixa_corpo = None
        for shape in slide_ppt.shapes:
            if shape == title_shape or not shape.has_text_frame:
                continue
            bbox_sh = _bbox_shape_in(shape)
            if any(_caixas_sobrepoem(bbox_sh, img_bb) for img_bb in bboxes_imagens):
                continue
            caixa_corpo = shape
            break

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
                # Tenta reduzir até 18pt antes de dividir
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
                continuacoes_para_adicionar.append(
                    (pos, slide_ppt, titulo or f"Slide {pos + 1}", sobram, _formatar_notas(slide_dados), tam_usar)
                )
                if avisos_out is not None:
                    avisos_out.append(
                        f"Slide {pos + 1}: conteúdo excedeu a caixa original; criado slide de continuação no mesmo layout."
                    )
        elif topicos and avisos_out is not None:
            avisos_out.append(
                f"Slide {pos + 1}: nenhuma caixa de texto livre sem sobreposição de imagem encontrada; layout original preservado."
            )

        if tem_img_nova:
            origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo or pos + 1}")
            _adicionar_imagem_com_alt_text(
                slide_ppt, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )

        _aplicar_notas(slide_ppt, _formatar_notas(slide_dados))

    for idx in sorted(indices_para_remover, reverse=True):
        _remover_slide_por_indice(prs, idx)

    # Adiciona slides de continuação gerados no mesmo layout do deck
    for _, slide_ref, tit_cont, top_cont, notas_cont, tam_cont in continuacoes_para_adicionar:
        _inserir_slide_continuacao_mesmo_layout(prs, slide_ref, tit_cont, top_cont, notas_cont, tam_cont)

    layout_conteudo = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]
    for ns in novos_slides:
        slide_novo = prs.slides.add_slide(layout_conteudo)
        if slide_novo.shapes.title:
            slide_novo.shapes.title.text = str(ns.get("titulo") or "Novo Slide")
        topicos = [t.strip() for t in (ns.get("topicos") or []) if t and t.strip()]
        ns_img_path = ns.get("imagem_path")
        ns_img_bytes = ns.get("imagem_bytes")
        ns_tem_img = bool(ns_img_bytes or (ns_img_path and Path(str(ns_img_path)).is_file()))
        for ph in slide_novo.placeholders:
            if ph != slide_novo.shapes.title and ph.has_text_frame:
                if ns_tem_img and (ph.left + ph.width) > Inches(7.45):
                    ph.width = Inches(max(3.5, 7.35 - (ph.left / 914400.0)))
                tf = ph.text_frame
                tf.clear()
                for i, t in enumerate(topicos):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.text = t
                break
        if ns_tem_img:
            origem = ns_img_bytes if ns_img_bytes else Path(str(ns_img_path))
            alt_text = str(ns.get("alt_text") or f"Ilustração do slide: {ns.get('titulo') or 'Novo Slide'}")
            _adicionar_imagem_com_alt_text(
                slide_novo, origem, alt_text, left=Inches(7.75), top=Inches(1.85), width=Inches(4.75), max_height=Inches(4.65)
            )
        _aplicar_notas(slide_novo, _formatar_notas(ns))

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
) -> tuple[tuple[int, int, int], bool, str | None]:
    """Amostra pixels reais do fundo na região do texto e garante contraste WCAG (4.5:1 ou 3:1).

    Retorna (cor_texto_final, precisa_fundo_apoio, descricao_ajuste).
    """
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


def _pagina_pdf_eh_diagrama_ou_imagem_cheia(
    png_limpo: bytes,
    bbox_geral: tuple[float, float, float, float] | None,
    qtd_palavras_nativas: int,
) -> bool:
    """Detecta se a página é essencialmente um diagrama/imagem sem área uniforme de texto."""
    if bbox_geral is None or qtd_palavras_nativas < 4:
        return True
    _, desvio = _analisar_variancia_e_cor_regiao(
        png_limpo, bbox_geral[0], bbox_geral[1], bbox_geral[2], bbox_geral[3]
    )
    # Alta variância sobre a área de texto indica diagrama/infográfico/foto cheia
    return desvio > 38.0


def gerar_pptx_pdf_preservando_fundo_bytes(
    caminho_pdf: str | Path,
    slides: list[dict],
    tema_id: str = TEMA_PADRAO,
    ajustes_out: list[str] | None = None,
) -> bytes:
    """Item 3: Converte PDF em PPTX preservando rigorosamente o design original:
    - Slides que são diagrama/imagem cheia ficam intactos e o conteúdo novo vai em slide separado logo depois.
    - Texto NUNCA ultrapassa a largura/altura da caixa/forma original (sem forçar 9.5in!).
    - Contraste real medido por pixels (4.5:1 corpo, 3:1 título), trocando cor ou adicionando apoio.
    - Excedente vai para slide de continuação no layout limpo do deck.
    """
    tema = obter_tema(tema_id)
    prs = Presentation()
    prs.slide_width = SLIDE_LARGURA
    prs.slide_height = SLIDE_ALTURA

    paginas_info: list[dict] = []
    with pymupdf.open(str(caminho_pdf)) as doc:
        for page in doc:
            rect = page.rect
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
                    max(0.15, min(0.94, (y1 - y0) / rect.height)),
                )
                for b in blocos_texto:
                    page.add_redact_annot(pymupdf.Rect(b[0], b[1], b[2], b[3]), fill=False)
                page.apply_redactions(images=0, graphics=0)
            png_limpo = page.get_pixmap(dpi=150).tobytes("png")
            eh_diagrama = _pagina_pdf_eh_diagrama_ou_imagem_cheia(png_limpo, bbox_geral, qtd_palavras)
            paginas_info.append(
                {
                    "png_original": png_original,
                    "png_limpo": png_limpo,
                    "bbox": bbox_geral,
                    "eh_diagrama": eh_diagrama,
                }
            )

    total_est = len([s for s in slides if s.get("decisao") != "descartado"])
    num_corrente = 1

    for idx, slide_dados in enumerate(slides):
        if slide_dados.get("decisao") == "descartado":
            continue

        info = paginas_info[idx] if idx < len(paginas_info) else None
        titulo = str(slide_dados.get("titulo") or f"Slide {idx + 1}")
        itens = [str(t).strip() for t in (slide_dados.get("topicos") or []) if str(t).strip()]
        img_path_pdf = slide_dados.get("imagem_path")
        img_bytes_pdf = slide_dados.get("imagem_bytes")
        tem_img_nova_pdf = bool(
            slide_dados.get("imagem_adicionada")
            and (img_bytes_pdf or (img_path_pdf and Path(str(img_path_pdf)).is_file()))
        )

        # Regra 3.3: Slide de diagrama/imagem cheia ou mantido original -> preserva 100% intacto!
        if info and (info["eh_diagrama"] or slide_dados.get("decisao") == "original"):
            slide_img = prs.slides.add_slide(prs.slide_layouts[6])
            slide_img.shapes.add_picture(BytesIO(info["png_original"]), Inches(0), Inches(0), width=SLIDE_LARGURA)
            if tem_img_nova_pdf and not info["eh_diagrama"]:
                origem = img_bytes_pdf if img_bytes_pdf else Path(str(img_path_pdf))
                alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo}")
                _adicionar_imagem_com_alt_text(
                    slide_img, origem, alt_text, left=Inches(8.1), top=Inches(2.0), width=Inches(4.6), max_height=Inches(4.6)
                )
            _aplicar_notas(slide_img, _formatar_notas(slide_dados))
            num_corrente += 1

            # Se era diagrama mas tinha conteúdo atualizado aprovado, coloca o conteúdo em slide separado logo depois!
            if info["eh_diagrama"] and slide_dados.get("decisao") == "aprovado" and (itens or tem_img_nova_pdf):
                criados = _adicionar_slide_conteudo(prs, num_corrente, total_est + 1, slide_dados, tema)
                num_corrente += criados
                if ajustes_out is not None:
                    ajustes_out.append(
                        f"Slide '{titulo}': identificado como diagrama/imagem cheia; slide original preservado intacto e conteúdo atualizado colocado no slide seguinte."
                    )
            continue

        # Regra 3.1 & 3.2: Usa EXATAMENTE a área útil do texto/forma original (com margem interna, NUNCA estoura!)
        if not info or not info["bbox"]:
            criados = _adicionar_slide_conteudo(prs, num_corrente, total_est, slide_dados, tema)
            num_corrente += criados
            continue

        bx, by, bw, bh = info["bbox"]
        # Margem interna de segurança (5% de cada lado) para nunca encostar ou vazar da forma
        pad_x = min(0.22, bw * 13.333 * 0.05)
        pad_y = min(0.18, bh * 7.5 * 0.05)
        left_in = max(0.35, bx * 13.333 + pad_x)
        top_in = max(0.35, by * 7.5 + pad_y)
        width_in = max(2.8, min(13.333 - left_in - 0.35, bw * 13.333 - 2 * pad_x))
        height_in = max(1.8, min(7.5 - top_in - 0.35, bh * 7.5 - 2 * pad_y))

        img_box_pdf: tuple[float, float, float, float] | None = None
        if tem_img_nova_pdf:
            if width_in >= 6.2:
                img_w_in = min(4.2, width_in * 0.42)
                width_in = max(3.2, width_in - img_w_in - 0.25)
                img_box_pdf = (left_in + width_in + 0.25, top_in + 0.15, img_w_in, max(2.0, height_in - 0.25))
            else:
                img_left_alt = 8.1 if left_in < 4.5 else 0.55
                img_box_pdf = (img_left_alt, top_in + 0.15, 4.4, max(2.0, min(4.6, height_in)))

        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_picture(BytesIO(info["png_limpo"]), Inches(0), Inches(0), width=SLIDE_LARGURA)

        # Regra 3.4: Contraste obrigatório medindo pixels reais da forma/fundo
        cor_tit, p_tit, msg_t = amostrar_cor_e_contraste_regiao(
            info["png_limpo"], left_in / 13.333, top_in / 7.5, width_in / 13.333, min(1.0, height_in * 0.25) / 7.5,
            tema.cor_titulo, texto_grande=True,
        )
        cor_corpo, p_corp, msg_c = amostrar_cor_e_contraste_regiao(
            info["png_limpo"], left_in / 13.333, (top_in + 0.9) / 7.5, width_in / 13.333, max(0.8, height_in - 0.9) / 7.5,
            (24, 24, 27), texto_grande=False,
        )
        if ajustes_out is not None:
            for m in (msg_t, msg_c):
                if m and m not in ajustes_out:
                    ajustes_out.append(m)

        if p_tit or p_corp:
            painel = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(left_in - 0.12),
                Inches(top_in - 0.1),
                Inches(width_in + 0.24),
                Inches(height_in + 0.2),
            )
            painel.fill.solid()
            painel.fill.fore_color.rgb = RGBColor(255, 255, 255)
            painel.line.color.rgb = _rgb(tema.cor_borda)
            cor_tit = tema.cor_titulo
            cor_corpo = (24, 24, 27)

        # Regra 3.2 & 3.5: Ajusta título e corpo dentro da caixa exata (mínimo 18pt); excedente vai para continuação
        tam_tit = min(28, max(20, int(slide_dados.get("tamanho_titulo_pt") or 26)))
        alt_tit_in = min(1.15, max(0.75, height_in * 0.26))
        alt_corpo_in = max(0.9, height_in - alt_tit_in - 0.15)

        tam_corpo = max(FONTE_MINIMA_ABSOLUTA, int(slide_dados.get("tamanho_corpo_pt") or 20))
        cabem, sobram = dividir_topicos_para_caixa(itens, width_in - 0.2, alt_corpo_in, tam_corpo)
        if sobram and tam_corpo > FONTE_MINIMA_ABSOLUTA:
            for cand in range(tam_corpo - 1, FONTE_MINIMA_ABSOLUTA - 1, -1):
                c_try, s_try = dividir_topicos_para_caixa(itens, width_in - 0.2, alt_corpo_in, cand)
                if not s_try:
                    cabem, sobram, tam_corpo = c_try, s_try, cand
                    break

        tb_tit = slide.shapes.add_textbox(Inches(left_in), Inches(top_in), Inches(width_in), Inches(alt_tit_in))
        tf_tit = tb_tit.text_frame
        tf_tit.word_wrap = True
        p_tit_el = tf_tit.paragraphs[0]
        p_tit_el.text = titulo
        p_tit_el.font.name = tema.fonte_titulo
        p_tit_el.font.size = Pt(tam_tit)
        p_tit_el.font.bold = True
        p_tit_el.font.color.rgb = _rgb(cor_tit)

        tb_corpo = slide.shapes.add_textbox(
            Inches(left_in), Inches(top_in + alt_tit_in + 0.08), Inches(width_in), Inches(alt_corpo_in)
        )
        _preencher_paragrafos_limpos(tb_corpo.text_frame, cabem, tema, tam_corpo, _rgb(cor_corpo))
        if img_box_pdf is not None:
            origem = img_bytes_pdf if img_bytes_pdf else Path(str(img_path_pdf))
            alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo}")
            _adicionar_imagem_com_alt_text(
                slide,
                origem,
                alt_text,
                left=Inches(img_box_pdf[0]),
                top=Inches(img_box_pdf[1]),
                width=Inches(img_box_pdf[2]),
                max_height=Inches(img_box_pdf[3]),
            )
        _aplicar_notas(slide, _formatar_notas(slide_dados))
        num_corrente += 1

        if sobram:
            cont_dados = dict(slide_dados)
            cont_dados["titulo"] = f"{titulo} (continuação)"
            cont_dados["topicos"] = sobram
            criados = _adicionar_slide_conteudo(prs, num_corrente, total_est + 1, cont_dados, tema)
            num_corrente += criados
            if ajustes_out is not None:
                ajustes_out.append(
                    f"Slide '{titulo}': parte do conteúdo movida para slide de continuação para respeitar a área original."
                )

    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def salvar_pptx(
    caminho_saida: str | Path,
    slides: list[dict],
    tema_id: str = TEMA_PADRAO,
    titulo_apresentacao: str = "Apresentação Atualizada",
    subtitulo_apresentacao: str = "",
) -> Path:
    """Gera e salva o arquivo PPTX no caminho informado."""
    destino = Path(caminho_saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = gerar_pptx_bytes(
        slides=slides,
        tema_id=tema_id,
        titulo_apresentacao=titulo_apresentacao,
        subtitulo_apresentacao=subtitulo_apresentacao,
    )
    destino.write_bytes(conteudo)
    return destino
