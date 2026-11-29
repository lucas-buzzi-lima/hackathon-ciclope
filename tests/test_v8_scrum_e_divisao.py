"""Testes automatizados da rodada v8:
1. Slide do diagrama Scrum (~71% a 85% imagem + faixa estreita embaixo) mantido 100% intacto,
   conteúdo movido para slide novo limpo logo depois, e detecção de colisão texto×texto.
2. Divisão automática ao criar apresentação do zero (sem slide base) nos 3 templates
   (Acadêmico PUCPR, Moderno claro, Alto contraste), sem depender de autofit do PowerPoint.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches

from app import analisador
from app.gerador_pptx import (
    gerar_pptx_bytes,
    gerar_pptx_pdf_preservando_fundo_bytes,
    verificar_colisoes_slide,
)


def _criar_pdf_diagrama_85pct_faixa_estreita(destino: Path) -> Path:
    """Simula o slide real do diagrama Scrum: imagem ocupando ~85% + faixa branca estreita embaixo."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)

    # Cria imagem PNG real embutida ocupando ~82% da página (x=20..700, y=15..460)
    img_buf = BytesIO()
    im = Image.new("RGB", (680, 445), (240, 246, 255))
    im.save(img_buf, format="PNG")
    page.insert_image(pymupdf.Rect(20, 15, 700, 460), stream=img_buf.getvalue())

    # Apenas uma legenda estreita embaixo (y=470..488 = 18pt de altura!)
    page.insert_text(
        (90, 482),
        "Método Ágil SCRUM. Fonte: http://exemplo.edu.br/scrum",
        fontsize=11,
        color=(0, 0, 0),
    )
    doc.save(str(destino))
    doc.close()
    return destino


def test_item_1_scrum_85pct_imagem_preservado_intacto_e_conteudo_em_slide_novo(tmp_path: Path):
    pdf_path = _criar_pdf_diagrama_85pct_faixa_estreita(tmp_path / "scrum_85.pdf")
    ajustes: list[str] = []
    pptx_bytes = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Visão Geral do Framework Scrum",
                "topicos": [
                    "Backlog e Planejamento: priorização de valor pelo Product Owner e Sprint Planning com a equipe",
                    "Execução em Sprints curtas com Daily Scrum e entrega de incremento pronto",
                ],
            }
        ],
        tema_id="academico_pucpr",
        ajustes_out=ajustes,
        nome_materia="Eng. De Requisitos",
        nome_professor="Arthur Medeiros",
    )
    prs = Presentation(BytesIO(pptx_bytes))

    # Deve gerar 2 slides: Slide 1 = diagrama original 100% intacto (0 textboxes), Slide 2 = conteúdo limpo!
    assert len(prs.slides) == 2

    textboxes_slide_diagrama = [
        sh for sh in prs.slides[0].shapes if sh.has_text_frame and sh.text_frame.text.strip()
    ]
    assert textboxes_slide_diagrama == [], "Nunca pode escrever texto sobre o slide de imagem/diagrama!"

    # Slide 2 tem o título de ligação, os bullets, rodapé completo e ZERO colisões (incluindo texto×texto!)
    slide_novo = prs.slides[1]
    txt_novo = " ".join(sh.text_frame.text for sh in slide_novo.shapes if sh.has_text_frame)
    assert "Visão Geral do Framework Scrum" in txt_novo
    assert "Backlog e Planejamento" in txt_novo
    assert "Eng. De Requisitos" in txt_novo
    assert "Arthur Medeiros" in txt_novo

    colisoes = verificar_colisoes_slide(
        slide_novo, prs.slide_width / 914400.0, prs.slide_height / 914400.0
    )
    assert colisoes == [], f"Colisões encontradas no slide novo: {colisoes}"


def test_item_1_colisao_texto_x_texto_detectada():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb1 = sl.shapes.add_textbox(Inches(1.0), Inches(5.0), Inches(8.0), Inches(0.8))
    tb1.text_frame.paragraphs[0].text = "Visão Geral do Framework Scrum"
    tb2 = sl.shapes.add_textbox(Inches(1.0), Inches(5.2), Inches(8.0), Inches(0.8))
    tb2.text_frame.paragraphs[0].text = "Backlog e Planejamento sobreposto ao título"

    colisoes = verificar_colisoes_slide(sl, 13.333, 7.5)
    assert any("texto×texto" in c for c in colisoes)


def test_item_2_criar_apresentacao_do_zero_divide_automaticamente_nos_3_templates():
    """Gera um deck do zero com um slide denso (6 tópicos) e valida nos 3 templates:
    - Slide denso dividido automaticamente em 2 slides equilibrados (3 + 3), sem aprovação manual;
    - Aviso discreto 'Dividido automaticamente em 2 slides' presente na revisão;
    - ZERO colisões, ZERO formas fora da caixa, autofit desativado e rodapé completo nos 3 templates.
    """
    fake_json = """{
      "resumo_geral": "Apresentação criada do zero para Requisitos",
      "slides": [
        {
          "titulo": "Técnicas de Elicitação de Requisitos no Projeto",
          "topicos": [
            "Entrevistas estruturadas com stakeholders para mapear objetivos de negócio, restrições técnicas e critérios de sucesso.",
            "Workshops JAD reunindo usuários finais, analistas e patrocinadores para resolver conflitos de prioridade rapidamente.",
            "Prototipação evolutiva de baixa e média fidelidade para validar fluxos críticos antes da implementação.",
            "Observação etnográfica no ambiente real de trabalho para descobrir requisitos tácitos não verbalizados.",
            "Análise documental de sistemas legados, normas regulatórias e contratos institucionais vigentes.",
            "Questionários quantitativos aplicados a grandes grupos de usuários para priorizar funcionalidades."
          ],
          "notas": "Discutir vantagens e limitações de cada técnica segundo Sommerville e Wiegers.",
          "referencias": []
        }
      ]
    }"""

    with patch("app.analisador._chamar_gemini_com_grounding", return_value=(fake_json, {})):
        resp = analisador.gerar_apresentacao_do_plano(
            tema_aula="Técnicas de Elicitação",
            plano_ensino="TE2: Técnicas de Elicitação\nRA2: Aplicar técnicas de elicitação",
            nome_materia="Engenharia de Requisitos",
        )

    slides_rev = resp.decks[0].slides
    assert len(slides_rev) == 2, f"Esperava divisão automática em 2 slides, obteve {len(slides_rev)}"
    assert slides_rev[0].sugerido.titulo == "Técnicas de Elicitação de Requisitos no Projeto (1/2)"
    assert slides_rev[1].sugerido.titulo == "Técnicas de Elicitação de Requisitos no Projeto (2/2)"
    assert len(slides_rev[0].sugerido.topicos) == 3
    assert len(slides_rev[1].sugerido.topicos) == 3
    assert "Dividido automaticamente em 2 slides" in slides_rev[0].justificativa
    assert "Dividido automaticamente em 2 slides" in slides_rev[1].justificativa

    slides_export = [
        {
            "id": s.id,
            "titulo": s.sugerido.titulo,
            "topicos": s.sugerido.topicos,
            "notas": s.sugerido.notas,
            "decisao": "aprovado",
        }
        for s in slides_rev
    ]

    for tema_id in ("academico_pucpr", "moderno_claro", "alto_contraste"):
        pptx_bytes = gerar_pptx_bytes(
            slides=slides_export,
            tema_id=tema_id,
            titulo_apresentacao="Técnicas de Elicitação",
            nome_materia="Eng. De Requisitos",
            nome_professor="Arthur Medeiros",
            incluir_slide_referencias=False,
        )
        prs = Presentation(BytesIO(pptx_bytes))
        # Capa + 2 slides divididos (não cria 3º nem duplica!)
        assert len(prs.slides) == 3, f"Template {tema_id}: esperava 3 slides, obteve {len(prs.slides)}"

        w_in = prs.slide_width / 914400.0
        h_in = prs.slide_height / 914400.0
        for idx_s in (1, 2):
            sl = prs.slides[idx_s]
            # Nenhuma forma fora do slide
            for sh in sl.shapes:
                assert sh.left >= 0 and sh.top >= 0
                assert (sh.left + sh.width) <= prs.slide_width + 5000
                assert (sh.top + sh.height) <= prs.slide_height + 5000
            # Zero colisões (incluindo texto×texto e título×linha)
            cols = verificar_colisoes_slide(sl, w_in, h_in)
            assert cols == [], f"Template {tema_id} slide {idx_s}: colisões {cols}"
            # Rodapé completo + padrão (1/2) e (2/2) sem '(continuação)'
            textos = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
            assert f"({idx_s}/2)" in textos
            assert "(continuação)" not in textos
            assert "Eng. De Requisitos" in textos
            assert "Arthur Medeiros" in textos
            # Autofit desativado nas caixas de corpo
            for sh in sl.shapes:
                if sh.has_text_frame and "•" in sh.text_frame.text:
                    assert sh.text_frame.auto_size == MSO_AUTO_SIZE.NONE
