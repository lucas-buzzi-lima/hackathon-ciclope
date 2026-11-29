"""Testes de regressão para adição, resolução e exportação de imagens nos slides."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app import ilustrador, server
from app.gerador_pptx import (
    SLIDE_ALTURA,
    SLIDE_LARGURA,
    atualizar_pptx_preservando_design_bytes,
    gerar_pptx_pdf_preservando_fundo_bytes,
)

client = TestClient(server.app)


def _criar_imagem_bytes(formato: str = "PNG", tamanho: tuple[int, int] = (320, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", tamanho, color=(138, 21, 56)).save(buf, format=formato)
    return buf.getvalue()


def _descricoes_imagens(slide) -> list[str]:
    descrs: list[str] = []
    for sh in slide.shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            descr = sh._element._nvXxPr.cNvPr.get("descr") or ""
            descrs.append(descr)
    return descrs


def test_resolver_caminho_ilustracao_aceita_sessoes_e_bloqueia_traversal():
    # Cria arquivo real em saida/sessoes/teste-res/img.png
    pasta = ilustrador.SAIDA_DIR / "sessoes" / "teste-res"
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "img_teste.png"
    arq.write_bytes(_criar_imagem_bytes("PNG"))

    try:
        resolvido = ilustrador.resolver_caminho_ilustracao("/saida/sessoes/teste-res/img_teste.png")
        assert resolvido == arq.resolve()

        # Aceita query string
        resolvido_qs = ilustrador.resolver_caminho_ilustracao("/saida/sessoes/teste-res/img_teste.png?v=1")
        assert resolvido_qs == arq.resolve()

        # Bloqueia path traversal e caminhos fora de /saida/
        assert ilustrador.resolver_caminho_ilustracao("/saida/../PROJETO.md") is None
        assert ilustrador.resolver_caminho_ilustracao("/saida/sessoes/../../AGENTS.md") is None
        assert ilustrador.resolver_caminho_ilustracao("/etc/passwd") is None
        assert ilustrador.resolver_caminho_ilustracao(None) is None
    finally:
        arq.unlink(missing_ok=True)


def test_upload_png_e_exportar_pptx_insere_imagem_com_alt_text():
    resp_up = client.post(
        "/api/upload-imagem",
        data={
            "sessao_id": "sessao-png-test",
            "slide_id": "s1",
            "alt_text": "Diagrama de arquitetura do sistema",
        },
        files={"imagem": ("diagrama.png", _criar_imagem_bytes("PNG", (400, 260)), "image/png")},
    )
    assert resp_up.status_code == 200
    up = resp_up.json()
    assert up["ilustracao_url"].startswith("/saida/sessoes/sessao-png-test/custom_s1_")

    resp_exp = client.post(
        "/api/exportar",
        json={
            "sessao_id": "sessao-png-test",
            "deck_id": "deck-1",
            "nome_arquivo": "aula_teste.pptx",
            "tema": "pucpr",
            "preservar_design": False,
            "incluir_slide_referencias": False,
            "slides": [
                {
                    "id": "s1",
                    "decisao": "aprovado",
                    "titulo": "Arquitetura em Camadas",
                    "topicos": ["Camada de apresentação", "Camada de serviço", "Persistência"],
                    "notas": "",
                    "ilustracao_url": up["ilustracao_url"],
                    "ilustracao_alt": up["ilustracao_alt"],
                }
            ],
        },
    )
    assert resp_exp.status_code == 200
    prs = Presentation(io.BytesIO(resp_exp.content))
    # Slide 0 = capa, Slide 1 = conteúdo
    assert len(prs.slides) == 2
    slide_conteudo = prs.slides[1]
    descrs = _descricoes_imagens(slide_conteudo)
    assert "Diagrama de arquitetura do sistema" in descrs


def test_upload_webp_vertical_exporta_sem_erro_e_respeita_limites_slide():
    # Imagem vertical WEBP (200x700) — antes falhava no python-pptx e vazaria do slide
    resp_up = client.post(
        "/api/upload-imagem",
        data={
            "sessao_id": "sessao-webp-test",
            "slide_id": "s1",
            "alt_text": "Fluxograma vertical em WEBP",
        },
        files={"imagem": ("fluxo.webp", _criar_imagem_bytes("WEBP", (200, 700)), "image/webp")},
    )
    assert resp_up.status_code == 200
    up = resp_up.json()

    resp_exp = client.post(
        "/api/exportar",
        json={
            "sessao_id": "sessao-webp-test",
            "deck_id": "deck-1",
            "nome_arquivo": "aula_webp.pptx",
            "tema": "moderno_claro",
            "preservar_design": False,
            "incluir_slide_referencias": False,
            "slides": [
                {
                    "id": "s1",
                    "decisao": "aprovado",
                    "titulo": "Fluxo Vertical",
                    "topicos": ["Passo 1", "Passo 2"],
                    "ilustracao_url": up["ilustracao_url"],
                    "ilustracao_alt": up["ilustracao_alt"],
                }
            ],
        },
    )
    assert resp_exp.status_code == 200
    prs = Presentation(io.BytesIO(resp_exp.content))
    slide_conteudo = prs.slides[1]
    pics = [sh for sh in slide_conteudo.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE]
    alvo = [p for p in pics if p._element._nvXxPr.cNvPr.get("descr") == "Fluxograma vertical em WEBP"]
    assert len(alvo) == 1
    pic = alvo[0]
    assert pic.top + pic.height <= int(SLIDE_ALTURA)
    assert pic.left + pic.width <= int(SLIDE_LARGURA)


def test_preservar_design_pptx_insere_imagem_adicionada(tmp_path: Path):
    prs_orig = Presentation()
    prs_orig.slide_width = SLIDE_LARGURA
    prs_orig.slide_height = SLIDE_ALTURA
    s1 = prs_orig.slides.add_slide(prs_orig.slide_layouts[1])
    s1.shapes.title.text = "Slide Original"
    s1.placeholders[1].text_frame.paragraphs[0].text = "Conteúdo antigo"
    caminho_pptx = tmp_path / "orig.pptx"
    prs_orig.save(str(caminho_pptx))

    caminho_img = tmp_path / "nova_img.png"
    caminho_img.write_bytes(_criar_imagem_bytes("PNG", (300, 300)))

    pptx_bytes = atualizar_pptx_preservando_design_bytes(
        caminho_pptx,
        [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Slide Atualizado",
                "topicos": ["Tópico atualizado com imagem"],
                "imagem_path": str(caminho_img),
                "imagem_adicionada": True,
                "alt_text": "Imagem inserida no modo preservar design",
            },
            {
                "id": "s-novo-1",
                "decisao": "aprovado",
                "titulo": "Novo Slide com Imagem",
                "topicos": ["Tópico novo"],
                "imagem_path": str(caminho_img),
                "imagem_adicionada": True,
                "alt_text": "Imagem no novo slide",
            },
        ],
    )
    prs_res = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs_res.slides) == 2
    assert "Imagem inserida no modo preservar design" in _descricoes_imagens(prs_res.slides[0])
    assert "Imagem no novo slide" in _descricoes_imagens(prs_res.slides[1])


def test_preservar_design_pdf_insere_imagem_adicionada(tmp_path: Path):
    pdf_path = tmp_path / "orig.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((72, 90), "Titulo da Aula em PDF", fontsize=24)
    page.insert_text((72, 160), "Topico 1 do slide em PDF com texto suficiente", fontsize=14)
    page.insert_text((72, 200), "Topico 2 do slide em PDF para formar caixa", fontsize=14)
    doc.save(str(pdf_path))
    doc.close()

    caminho_img = tmp_path / "img_pdf.png"
    caminho_img.write_bytes(_criar_imagem_bytes("PNG", (320, 220)))

    pptx_bytes = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Título Atualizado PDF",
                "topicos": ["Novo tópico com imagem"],
                "imagem_path": str(caminho_img),
                "imagem_adicionada": True,
                "alt_text": "Imagem no PDF preservado",
            }
        ],
    )
    prs_res = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs_res.slides) >= 1
    todas_descrs = [d for sl in prs_res.slides for d in _descricoes_imagens(sl)]
    assert "Imagem no PDF preservado" in todas_descrs
