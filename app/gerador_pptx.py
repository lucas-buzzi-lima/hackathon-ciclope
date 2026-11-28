"""Gerador de apresentações PPTX modernas e acessíveis."""

from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from app.temas import TEMA_PADRAO, TemaSlide, obter_tema

SLIDE_LARGURA = Inches(13.333)
SLIDE_ALTURA = Inches(7.5)


def _rgb(cor: tuple[int, int, int]) -> RGBColor:
    return RGBColor(cor[0], cor[1], cor[2])


def _aplicar_fundo(slide, tema: TemaSlide) -> None:
    fundo = slide.background
    preenchimento = fundo.fill
    preenchimento.solid()
    preenchimento.fore_color.rgb = _rgb(tema.cor_fundo)


def _adicionar_capa(prs: Presentation, titulo: str, subtitulo: str, tema: TemaSlide) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _aplicar_fundo(slide, tema)

    faixa = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.35), SLIDE_ALTURA
    )
    faixa.fill.solid()
    faixa.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    faixa.line.fill.background()

    caixa_titulo = slide.shapes.add_textbox(Inches(1.1), Inches(2.1), Inches(11.2), Inches(2.2))
    tf_titulo = caixa_titulo.text_frame
    tf_titulo.word_wrap = True
    p_titulo = tf_titulo.paragraphs[0]
    p_titulo.text = titulo or "Apresentação Atualizada"
    p_titulo.font.name = tema.fonte_titulo
    p_titulo.font.size = Pt(tema.tamanho_capa_titulo)
    p_titulo.font.bold = True
    p_titulo.font.color.rgb = _rgb(tema.cor_titulo)

    if subtitulo:
        caixa_sub = slide.shapes.add_textbox(Inches(1.1), Inches(4.4), Inches(11.2), Inches(1.2))
        tf_sub = caixa_sub.text_frame
        tf_sub.word_wrap = True
        p_sub = tf_sub.paragraphs[0]
        p_sub.text = subtitulo
        p_sub.font.name = tema.fonte_corpo
        p_sub.font.size = Pt(tema.tamanho_capa_subtitulo)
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


def _adicionar_imagem_com_alt_text(slide, imagem_origem: str | Path | bytes, alt_text: str) -> None:
    stream = BytesIO(imagem_origem) if isinstance(imagem_origem, (bytes, bytearray)) else str(imagem_origem)
    pic = slide.shapes.add_picture(stream, Inches(7.7), Inches(1.85), width=Inches(4.8))
    if alt_text:
        pic._element._nvXxPr.cNvPr.set("descr", alt_text)


def _adicionar_slide_conteudo(
    prs: Presentation,
    numero: int,
    slide_dados: dict,
    tema: TemaSlide,
) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _aplicar_fundo(slide, tema)

    titulo = str(slide_dados.get("titulo") or f"Slide {numero}")
    topicos = slide_dados.get("topicos") or []
    if isinstance(topicos, str):
        topicos = [linha for linha in topicos.splitlines() if linha.strip()]

    imagem_path = slide_dados.get("imagem_path")
    imagem_bytes = slide_dados.get("imagem_bytes")
    tem_imagem = bool(imagem_bytes or (imagem_path and Path(str(imagem_path)).is_file()))

    caixa_titulo = slide.shapes.add_textbox(Inches(0.8), Inches(0.45), Inches(11.7), Inches(1.0))
    tf_titulo = caixa_titulo.text_frame
    tf_titulo.word_wrap = True
    p_titulo = tf_titulo.paragraphs[0]
    p_titulo.text = titulo
    p_titulo.font.name = tema.fonte_titulo
    p_titulo.font.size = Pt(tema.tamanho_titulo)
    p_titulo.font.bold = True
    p_titulo.font.color.rgb = _rgb(tema.cor_titulo)

    linha = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.45), Inches(11.7), Inches(0.05)
    )
    linha.fill.solid()
    linha.fill.fore_color.rgb = _rgb(tema.cor_destaque)
    linha.line.fill.background()

    largura_corpo = Inches(6.6) if tem_imagem else Inches(11.7)
    caixa_corpo = slide.shapes.add_textbox(Inches(0.8), Inches(1.75), largura_corpo, Inches(4.8))
    tf_corpo = caixa_corpo.text_frame
    tf_corpo.word_wrap = True

    itens = [t.strip() for t in topicos if t and t.strip()]
    for idx, item in enumerate(itens):
        p = tf_corpo.paragraphs[0] if idx == 0 else tf_corpo.add_paragraph()
        p.text = f"• {item}"
        p.space_after = Pt(10)
        p.font.name = tema.fonte_corpo
        p.font.size = Pt(tema.tamanho_corpo)
        p.font.color.rgb = _rgb(tema.cor_texto)

    if tem_imagem:
        origem = imagem_bytes if imagem_bytes else Path(str(imagem_path))
        alt_text = str(slide_dados.get("alt_text") or f"Ilustração do slide: {titulo}")
        _adicionar_imagem_com_alt_text(slide, origem, alt_text)

    rodape = slide.shapes.add_textbox(Inches(0.8), Inches(6.9), Inches(11.7), Inches(0.4))
    p_rodape = rodape.text_frame.paragraphs[0]
    sufixo = " • Novo slide proposto (Plano de Ensino)" if slide_dados.get("novo_slide") else ""
    p_rodape.text = f"Slide {numero}{sufixo}"
    p_rodape.font.name = tema.fonte_corpo
    p_rodape.font.size = Pt(tema.tamanho_rodape)
    p_rodape.font.color.rgb = _rgb(tema.cor_borda)

    _aplicar_notas(slide, _formatar_notas(slide_dados))


def gerar_pptx_bytes(
    slides: list[dict],
    tema_id: str = TEMA_PADRAO,
    titulo_apresentacao: str = "Apresentação Atualizada",
    subtitulo_apresentacao: str = "",
) -> bytes:
    """Gera um arquivo PPTX em memória nos temas acessíveis e retorna os bytes."""
    tema = obter_tema(tema_id)
    prs = Presentation()
    prs.slide_width = SLIDE_LARGURA
    prs.slide_height = SLIDE_ALTURA

    _adicionar_capa(prs, titulo_apresentacao, subtitulo_apresentacao, tema)

    slides_ativos = [s for s in slides if s.get("decisao") != "descartado"]
    for idx, slide_dados in enumerate(slides_ativos, start=1):
        _adicionar_slide_conteudo(prs, idx, slide_dados, tema)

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
