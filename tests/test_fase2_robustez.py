"""Testes automatizados da FASE 2 (itens 2.1 a 2.4 — robustez)."""

from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches, Pt

from app import gerador_pptx, server
from app.gerador_pptx import atualizar_pptx_preservando_design_bytes

client = TestClient(server.app)


def test_2_1_continuacao_title_only_fica_logo_apos_origem_sem_perder_topicos(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # Slide 1: layout Title Only (sem placeholder de corpo!) com caixa pequena manual
    layout_title_only = prs.slide_layouts[5]
    s1 = prs.slides.add_slide(layout_title_only)
    s1.shapes.title.text = "Slide Origem"
    tb = s1.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(5.0), Inches(1.6))
    tb.text_frame.paragraphs[0].text = "Antigo"
    tb.text_frame.paragraphs[0].font.size = Pt(20)

    # Slide 2: slide seguinte do deck
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Slide Seguinte"
    s2.placeholders[1].text_frame.paragraphs[0].text = "Mantido"

    orig = tmp_path / "title_only.pptx"
    prs.save(str(orig))

    topicos_longos = [
        f"Tópico exclusivo {i}: explicação completa para forçar continuação sem perder nenhum texto."
        for i in range(1, 7)
    ]
    out_bytes = atualizar_pptx_preservando_design_bytes(
        orig,
        [
            {"id": "s1", "decisao": "aprovado", "titulo": "Slide Origem", "topicos": topicos_longos, "tamanho_corpo_pt": 20},
            {"id": "s2", "decisao": "original", "titulo": "Slide Seguinte", "topicos": ["Mantido"]},
        ],
    )
    prs_out = Presentation(io.BytesIO(out_bytes))
    assert len(prs_out.slides) == 3

    # A continuação deve estar no índice 1 (logo após s1) e NÃO no fim (após s2)!
    txt_s1 = " ".join(sh.text_frame.text for sh in prs_out.slides[0].shapes if sh.has_text_frame)
    txt_cont = " ".join(sh.text_frame.text for sh in prs_out.slides[1].shapes if sh.has_text_frame)
    txt_s2 = " ".join(sh.text_frame.text for sh in prs_out.slides[2].shapes if sh.has_text_frame)

    assert "(2/2)" in txt_cont
    assert "Slide Seguinte" in txt_s2
    # Nenhum tópico foi perdido entre s1 e sua continuação
    combinado = txt_s1 + "\n" + txt_cont
    for i in range(1, 7):
        assert f"Tópico exclusivo {i}" in combinado


def test_2_2_ignora_rodape_e_escolhe_caixa_de_maior_area(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    sl = prs.slides.add_slide(prs.slide_layouts[5])  # Title Only
    sl.shapes.title.text = "Título Original"

    # Rodapé/legenda pequena criada ANTES do corpo!
    rodape = sl.shapes.add_textbox(Inches(0.5), Inches(6.9), Inches(4.0), Inches(0.4))
    rodape.text_frame.paragraphs[0].text = "Rodapé PUCPR 2026"

    # Corpo principal (maior área) criado DEPOIS
    corpo = sl.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(10.5), Inches(4.2))
    corpo.text_frame.paragraphs[0].text = "Conteúdo antigo"

    orig = tmp_path / "rodape_antes.pptx"
    prs.save(str(orig))

    out_bytes = atualizar_pptx_preservando_design_bytes(
        orig,
        [{"id": "s1", "decisao": "aprovado", "titulo": "Título Novo", "topicos": ["Novo conteúdo principal"]}],
    )
    prs_out = Presentation(io.BytesIO(out_bytes))
    sl_out = prs_out.slides[0]

    # Rodapé permanece intacto e o texto novo foi para a caixa de maior área
    textos_por_altura = sorted(
        [(sh.height, sh.text_frame.text) for sh in sl_out.shapes if sh.has_text_frame and sh != sl_out.shapes.title],
        key=lambda x: x[0],
    )
    assert "Rodapé PUCPR 2026" in textos_por_altura[0][1]
    assert "Novo conteúdo principal" in textos_por_altura[-1][1]


def test_2_3_analisar_iniciar_rejeita_extensao_invalida_sem_criar_job():
    antes = set(server._JOBS_ANALISE.keys())
    r = client.post(
        "/api/analisar/iniciar",
        files={"decks": ("x.ppt", b"conteudo invalido", "application/vnd.ms-powerpoint")},
    )
    assert r.status_code == 400
    assert set(server._JOBS_ANALISE.keys()) == antes


def test_2_4_salvar_pptx_removida():
    assert not hasattr(gerador_pptx, "salvar_pptx")
