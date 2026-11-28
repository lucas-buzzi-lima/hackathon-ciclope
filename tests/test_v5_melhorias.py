"""Testes automatizados da v5: ETA suavizado (EMA + histerese), preservação rígida de design
com continuação automática, geração de deck novo do plano e fonte recomendada automática."""

from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt

from app import analisador, server
from app.gerador_pptx import atualizar_pptx_preservando_design_bytes
from app.verificador_layout import calcular_fonte_recomendada_slide

client = TestClient(server.app)


def test_item_3_eta_suavizado_ema_histerese_e_faixas():
    job = {
        "status": "rodando",
        "slides_processados": 0,
        "total_slides": 20,
        "inicio": 1000.0,
        "estimativa_inicial": 90.0,
        "tem_plano": True,
        "em_cobertura": False,
        "ema_seg_slide": None,
        "eta_exibido": None,
        "ultimo_tick_eta": 0.0,
    }

    # Antes de ter dados de ritmo real -> "Calculando tempo estimado…"
    calc, eta, txt, _ = server.atualizar_eta_suavizado(job, 1003.0)
    assert calc is True
    assert txt == "Calculando tempo estimado…"

    # Após 4 slides em 24s (6s/slide) -> 16 restantes * 6 + 6 = 102s ("cerca de 2 min")
    job["slides_processados"] = 4
    calc, eta1, txt1, _ = server.atualizar_eta_suavizado(job, 1024.0)
    assert calc is False
    assert txt1 == "cerca de 2 min"

    # Pequena oscilação (+10% apenas 1s depois) -> NÃO pisca nem sobe!
    job["slides_processados"] = 4
    _, eta2, txt2, _ = server.atualizar_eta_suavizado(job, 1025.0)
    assert eta2 == eta1

    # Ritmo melhora: 12 slides em 60s -> cai suavemente para ~"cerca de 1 min" ou "menos de 1 min"
    job["slides_processados"] = 12
    _, eta3, txt3, _ = server.atualizar_eta_suavizado(job, 1060.0)
    assert eta3 < eta1
    assert txt3 in {"cerca de 1 min", "menos de 1 min"}

    # Quase no fim: 19 slides em 90s -> "menos de 1 min"
    job["slides_processados"] = 19
    _, eta4, txt4, _ = server.atualizar_eta_suavizado(job, 1090.0)
    assert eta4 <= eta3
    assert txt4 == "menos de 1 min"


def test_item_4_preservacao_rigida_e_slide_continuacao(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # Slide 1: sem pendência (deve permanecer 100% intacto)
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Slide Intacto"
    s1.placeholders[1].text_frame.paragraphs[0].text = "Texto original intocado."

    # Slide 2: caixa pequena à esquerda + imagem à direita (texto excedente deve gerar continuação)
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Requisitos 2019"
    ph = s2.placeholders[1]
    ph.left = Inches(0.6)
    ph.top = Inches(1.8)
    ph.width = Inches(5.0)
    ph.height = Inches(2.2)
    ph.text_frame.paragraphs[0].text = "Conteúdo antigo"
    ph.text_frame.paragraphs[0].font.size = Pt(20)

    buf_img = io.BytesIO()
    Image.new("RGB", (100, 100), color=(138, 21, 56)).save(buf_img, format="PNG")
    s2.shapes.add_picture(io.BytesIO(buf_img.getvalue()), Inches(7.0), Inches(1.8), width=Inches(4.5))

    orig_path = tmp_path / "deck_orig.pptx"
    prs.save(str(orig_path))

    avisos: list[str] = []
    out_bytes = atualizar_pptx_preservando_design_bytes(
        orig_path,
        [
            {"id": "s1", "decisao": "original", "titulo": "Slide Intacto", "topicos": ["Texto original intocado."]},
            {
                "id": "s2",
                "decisao": "aprovado",
                "titulo": "Requisitos Atualizados 2026",
                "topicos": [
                    f"Tópico atualizado {i} com explicação detalhada para validar a capacidade exata da caixa."
                    for i in range(1, 7)
                ],
                "tamanho_corpo_pt": 20,
            },
        ],
        avisos_out=avisos,
    )

    prs_out = Presentation(io.BytesIO(out_bytes))
    # Slide 1 intacto + Slide 2 atualizado (sem criar caixa nova) + Slide 3 de continuação!
    assert len(prs_out.slides) == 3
    assert prs_out.slides[0].shapes.title.text == "Slide Intacto"
    assert prs_out.slides[1].shapes.title.text == "Requisitos Atualizados 2026"
    assert len(prs_out.slides[1].shapes) == len(prs.slides[1].shapes)  # nenhuma caixa nova criada!
    assert "(continuação)" in prs_out.slides[2].shapes.title.text
    assert any("continuação" in a for a in avisos)


def test_item_5_gerar_apresentacao_nova_do_plano(monkeypatch):
    def fake_gemini(conteudo, *, usar_grounding=True):
        return (
            json.dumps(
                {
                    "resumo_geral": "Apresentação criada para TE3 – Análise de Requisitos.",
                    "slides": [
                        {"titulo": "TE3 – Análise de Requisitos", "topicos": ["Engenharia de Requisitos · PUCPR"], "notas": "Capa", "referencias": []},
                        {"titulo": "Objetivos de Aprendizagem (RA2)", "topicos": ["Identificar e priorizar requisitos"], "notas": "Alinhado ao RA2", "referencias": [{"titulo": "SOMMERVILLE, Ian. Engenharia de Software.", "url": None, "tipo": "plano_ensino"}]},
                    ],
                },
                ensure_ascii=False,
            ),
            {},
        )

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini)

    resp = client.post(
        "/api/gerar-apresentacao",
        data={
            "tema_aula": "TE3 – Análise de Requisitos",
            "plano_texto": "RA2: Análise de Requisitos\nBibliografia Básica:\n- SOMMERVILLE, Ian. Engenharia de Software.",
            "nome_materia": "Engenharia de Requisitos",
        },
    )
    assert resp.status_code == 200
    d = resp.json()
    assert d["tem_plano_ensino"] is True
    assert len(d["decks"][0]["slides"]) == 2
    assert d["decks"][0]["slides"][0]["sugerido"]["titulo"] == "TE3 – Análise de Requisitos"


def test_item_9_fonte_recomendada_automatica():
    t1, c1 = calcular_fonte_recomendada_slide("Introdução", ["Ponto 1", "Ponto 2"])
    assert t1 >= 36
    assert c1 >= 24

    t2, c2 = calcular_fonte_recomendada_slide(
        "Slide denso",
        [f"Tópico {i} explicando o conceito com detalhes claros para a turma." for i in range(6)],
    )
    assert 18 <= c2 < c1
