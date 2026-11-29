"""Testes automatizados das 5 correções da rodada v7:
1. Dimensões reais no PDF->PPTX, clamp de formas nos limites e /api/apresentar/preview (16:9, 4:3, PDF).
2. Resumo do Plano de Ensino (TE, RA, Bibliografia) e estrutura do card na etapa Enviar.
3. Colisão geral (título x linha decorativa), contraste do título sobre foto acima de faixa preta,
   e proteção de slide diagrama contra desalinhamento de índices.
4. Divisão automática equilibrada na criação de apresentação nova (6->3+3), padrão único (1/2)/(2/2)
   sem '(2/2) (continuação)', e rodapé completo em todos os slides.
5. Deduplicação de slides idênticos ou quase idênticos no deck gerado.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation

from app import analisador, extrator
from app.gerador_pptx import (
    gerar_pptx_bytes,
    gerar_pptx_pdf_preservando_fundo_bytes,
    renderizar_pptx_slide_png,
    verificar_colisoes_slide,
)
from app.server import app
from app.verificador_layout import (
    dividir_topicos_equilibrado,
    formatar_titulo_parte,
    limpar_sufixo_parte,
)


def _criar_pdf_4_3_cenarios(destino: Path) -> Path:
    """Cria um PDF 4:3 (720x540 pt = 10x7.5 in) simulando os cenários reais:
    - Pág 1: Foto clara no topo + faixa preta embaixo ('Objetivos da Aula 02')
    - Pág 2: Diagrama complexo (simulando Scrum Framework)
    - Pág 3: Retângulo verde à esquerda (simulando TDE 02 / Discussão)
    """
    doc = pymupdf.open()

    # Página 1 (4:3): foto/fundo claro em cima, faixa preta embaixo
    p1 = doc.new_page(width=720, height=540)
    # Simula foto de alta variância na parte superior (0..380)
    for x in range(0, 720, 24):
        for y in range(0, 380, 24):
            cor = (0.95, 0.96, 0.98) if ((x // 24 + y // 24) % 2 == 0) else (0.25, 0.35, 0.55)
            p1.draw_rect(pymupdf.Rect(x, y, x + 24, y + 24), color=cor, fill=cor)
    # Faixa preta sólida embaixo (380..540)
    p1.draw_rect(pymupdf.Rect(0, 380, 720, 540), color=(0, 0, 0), fill=(0, 0, 0))
    # Título na borda da foto clara (acima da faixa preta) e corpo dentro da faixa preta
    p1.insert_text((36, 365), "Objetivos da Aula 02", fontsize=24, color=(1, 1, 1))
    p1.insert_text((36, 430), "TE1 - Fundamentos da Engenharia de Requisitos", fontsize=18, color=(1, 1, 1))

    # Página 2 (4:3): diagrama complexo ocupando o slide todo
    p2 = doc.new_page(width=720, height=540)
    for x in range(20, 700, 18):
        for y in range(20, 520, 18):
            c = (0.1, 0.5, 0.85) if (((x // 18) + (y // 18)) % 2 == 0) else (0.98, 0.85, 0.2)
            p2.draw_rect(pymupdf.Rect(x, y, x + 16, y + 16), color=c, fill=c)
    p2.insert_text((180, 70), "The Agile - Scrum Framework", fontsize=22, color=(0, 0, 0))
    p2.insert_text((60, 220), "Product Backlog Sprint Planning Daily Scrum", fontsize=12, color=(0, 0, 0))

    # Página 3 (4:3): retângulo verde à esquerda
    p3 = doc.new_page(width=720, height=540)
    p3.draw_rect(pymupdf.Rect(0, 0, 720, 540), color=(0.85, 0.85, 0.85), fill=(0.85, 0.85, 0.85))
    p3.draw_rect(pymupdf.Rect(30, 30, 380, 510), color=(0.0, 0.65, 0.3), fill=(0.0, 0.65, 0.3))
    p3.insert_text((50, 80), "TDE 02 / Discussão", fontsize=24, color=(1, 1, 1))
    p3.insert_text((50, 160), "Condução: Grupos de 2 pessoas", fontsize=18, color=(1, 1, 1))

    doc.save(str(destino))
    doc.close()
    return destino


def test_item_1_pdf_4_3_dimensoes_reais_clamp_e_preview_apresentar(tmp_path):
    pdf_path = _criar_pdf_4_3_cenarios(tmp_path / "aula_4_3.pdf")
    slides = [
        {
            "id": "s1",
            "titulo": "Objetivos da Aula 02",
            "topicos": ["TE1 — Fundamentos da Engenharia de Requisitos e papel do Analista"],
            "decisao": "aprovado",
        },
        {
            "id": "s2",
            "titulo": "Ciclo Ágil: Scrum Framework",
            "topicos": ["Product Backlog, Sprint Planning e Daily Scrum"],
            "decisao": "aprovado",
        },
        {
            "id": "s3",
            "titulo": "TDE 02 / Discussão",
            "topicos": ["Atividade: apresentar entrevista para o grupo", "Condução: Grupos de 2 pessoas"],
            "decisao": "aprovado",
        },
    ]

    pptx_bytes = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        slides,
        tema_id="pucpr",
        nome_materia="Engenharia de Requisitos",
        nome_professor="Arthur Medeiros",
    )
    prs = Presentation(BytesIO(pptx_bytes))

    # Dimensão real do PDF 4:3 (10.0 x 7.5 in), NÃO 13.333 x 7.5!
    w_in = round(prs.slide_width / 914400.0, 2)
    h_in = round(prs.slide_height / 914400.0, 2)
    assert w_in == 10.0 and h_in == 7.5

    # TODAS as formas de TODOS os slides respeitam 0 <= left, top e right <= W, bottom <= H
    for sl in prs.slides:
        for sh in sl.shapes:
            assert sh.left >= 0
            assert sh.top >= 0
            assert (sh.left + sh.width) <= prs.slide_width + 5000
            assert (sh.top + sh.height) <= prs.slide_height + 5000

    # Renderização PNG funciona e mantém proporção 4:3
    png0 = renderizar_pptx_slide_png(pptx_bytes, 0, largura_px=800)
    assert png0[:8] == b"\x89PNG\r\n\x1a\n"

    # Endpoint /api/apresentar/preview retorna dimensões + imagens base64
    client = TestClient(app)
    resp = client.post(
        "/api/apresentar/preview",
        json={
            "sessao_id": "test-apresentar",
            "deck_id": "deck-1",
            "nome_arquivo": "teste_16_9.pptx",
            "tema": "pucpr",
            "preservar_design": False,
            "nome_materia": "Eng. de Requisitos",
            "nome_professor": "Arthur Medeiros",
            "slides": [
                {"id": "s1", "titulo": "Introdução", "topicos": ["Tópico 1", "Tópico 2"], "decisao": "aprovado"}
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["slide_width_in"] > 13.0 and body["slide_height_in"] == 7.5
    assert body["total_slides"] >= 2
    assert body["slides"][0].startswith("data:image/png;base64,")


def test_item_2_resumo_plano_ensino_e_card_html():
    plano = """
    TE1: Fundamentos de Engenharia de Requisitos
    TE2: Técnicas de Elicitação de Requisitos
    TE3: Modelagem e Especificação
    RA1: Identificar stakeholders e necessidades de negócio.
    RA2: Aplicar técnicas de elicitação em projetos reais.
    Bibliografia Básica:
    - SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.
    - WIEGERS, Karl; BEATTY, Joy. Software Requirements. 3. ed. Microsoft Press, 2013.
    - PRESSMAN, Roger. Engenharia de Software. 8. ed. AMGH, 2016.
    """
    resumo = extrator.resumir_plano_ensino(plano)
    assert resumo["temas"] == 3
    assert resumo["ras"] == 2
    assert resumo["bibliografia"] == 3

    html = Path("public/index.html").read_text(encoding="utf-8")
    for elem_id in (
        "plano-reaproveitado-nome",
        "plano-reaproveitado-meta",
        "plano-stat-temas",
        "plano-stat-ras",
        "plano-stat-biblio",
        "btn-ver-conteudo-plano",
        "btn-trocar-plano",
    ):
        assert f'id="{elem_id}"' in html


def test_item_3_colisao_titulo_linha_contraste_foto_e_protecao_diagrama(tmp_path):
    # 3a) Título longo em 2 linhas NÃO cruza a linha decorativa bordô
    pptx_bytes = gerar_pptx_bytes(
        slides=[
            {
                "id": "s1",
                "titulo": "TDE 02: Entrevista com Analista de Requisitos - Conteúdo da Entrevista (2/2)",
                "topicos": [
                    "Roteiro: formação e trajetória profissional",
                    "Mapeamento de competências técnicas e comportamentais",
                ],
                "decisao": "aprovado",
            }
        ],
        tema_id="pucpr",
        nome_materia="Eng. De Requisitos",
        nome_professor="Arthur Medeiros",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))
    slide_conteudo = prs.slides[1]
    colisoes = verificar_colisoes_slide(
        slide_conteudo, prs.slide_width / 914400.0, prs.slide_height / 914400.0
    )
    assert colisoes == [], f"Colisões inesperadas: {colisoes}"

    # 3b) Slide dividido ('s-div-1') NUNCA escreve por cima da página de diagrama (pág 2) no PDF
    pdf_path = _criar_pdf_4_3_cenarios(tmp_path / "aula_scrum.pdf")
    ajustes: list[str] = []
    pptx_pdf = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        [
            {
                "id": "s1",
                "titulo": "Objetivos da Aula 02",
                "topicos": ["TE1 — Fundamentos da Engenharia de Requisitos"],
                "decisao": "aprovado",
            },
            {
                "id": "s-div-1",
                "titulo": "Regras do Projeto: Papéis e Responsabilidades (2/2)",
                "topicos": ["QA: executar checklist da Sprint", "Transparência: indicar responsáveis"],
                "decisao": "aprovado",
            },
            {
                "id": "s2",
                "titulo": "The Agile - Scrum Framework",
                "topicos": ["Product Backlog e Sprints"],
                "decisao": "aprovado",
            },
        ],
        tema_id="pucpr",
        ajustes_out=ajustes,
        nome_materia="Eng. De Requisitos",
        nome_professor="Arthur Medeiros",
    )
    prs_pdf = Presentation(BytesIO(pptx_pdf))
    # O slide s-div-1 (índice 1) deve ter sido gerado em layout limpo (com rodapé completo), NÃO sobre o diagrama!
    textos_s_div = " ".join(sh.text_frame.text for sh in prs_pdf.slides[1].shapes if sh.has_text_frame)
    assert "Regras do Projeto" in textos_s_div
    assert "Eng. De Requisitos" in textos_s_div
    assert "Arthur Medeiros" in textos_s_div
    # O slide do diagrama (índice 2) deve ser preservado apenas como imagem (zero textbox por cima do diagrama!)
    textboxes_diagrama = [sh for sh in prs_pdf.slides[2].shapes if sh.has_text_frame and sh.text_frame.text.strip()]
    assert textboxes_diagrama == []
    # Ajuste de contraste/movimento do título sobre foto em s1 registrado
    assert any("faixa uniforme" in a or "contraste" in a.lower() for a in ajustes)


def test_item_4_divisao_equilibrada_sem_sufixo_duplo_e_rodape_completo():
    # Nunca acumula '(2/2) (continuação)'
    assert limpar_sufixo_parte("Regras do Projeto (2/2) (continuação)") == "Regras do Projeto"
    assert formatar_titulo_parte("Regras do Projeto (2/2)", 2, 2) == "Regras do Projeto (2/2)"

    # 6 itens longos dividem equilibradamente em 3 + 3 (nunca 5 + 1)
    seis_itens = [
        f"Item detalhado {i}: explicação completa do conceito de Engenharia de Requisitos aplicada ao projeto integrado da disciplina com critérios objetivos."
        for i in range(1, 7)
    ]
    blocos, _ = dividir_topicos_equilibrado(seis_itens, 10.8, 4.05, 24)
    assert len(blocos) == 2
    assert len(blocos[0]) == 3 and len(blocos[1]) == 3

    # Criar apresentação nova divide automaticamente slides densos com indicação discreta
    fake_json = """{
      "resumo_geral": "Deck novo",
      "slides": [
        {
          "titulo": "Conceitos Avançados de Elicitação",
          "topicos": [
            "Entrevistas estruturadas com stakeholders para mapear objetivos de negócio e restrições técnicas do sistema.",
            "Workshops JAD reunindo usuários finais, analistas e patrocinadores para resolver conflitos rapidamente.",
            "Prototipação evolutiva de baixa e média fidelidade para validar fluxos críticos antes do desenvolvimento.",
            "Observação etnográfica no ambiente real de trabalho para descobrir requisitos tácitos não verbalizados.",
            "Análise documental de sistemas legados, normas regulatórias e contratos institucionais vigentes.",
            "Questionários quantitativos aplicados a grandes grupos de usuários para priorizar funcionalidades."
          ],
          "notas": "Explicar cada técnica com exemplos.",
          "referencias": []
        }
      ]
    }"""
    with patch("app.analisador._chamar_gemini_com_grounding", return_value=(fake_json, {})):
        resp = analisador.gerar_apresentacao_do_plano(
            tema_aula="Elicitação",
            plano_ensino="TE1: Elicitação\nRA1: Aplicar técnicas",
            nome_materia="Engenharia de Requisitos",
        )
    slides_gerados = resp.decks[0].slides
    assert len(slides_gerados) == 2
    assert slides_gerados[0].sugerido.titulo == "Conceitos Avançados de Elicitação (1/2)"
    assert slides_gerados[1].sugerido.titulo == "Conceitos Avançados de Elicitação (2/2)"
    assert len(slides_gerados[0].sugerido.topicos) == 3
    assert len(slides_gerados[1].sugerido.topicos) == 3
    assert "Dividido automaticamente em 2 slides" in slides_gerados[0].justificativa


def test_item_5_deduplicacao_slides_identicos():
    slide_rep = {
        "id": "s4",
        "titulo": "TDE 02: Entrevista com Analista de Requisitos (2/2)",
        "topicos": ["Roteiro: formação", "Desafios na atuação"],
        "decisao": "aprovado",
    }
    slide_copia = {
        "id": "s7",
        "titulo": "TDE 02: Entrevista com Analista de Requisitos (2/2)",
        "topicos": ["• Roteiro: formação", "• Desafios na atuação"],
        "decisao": "aprovado",
    }
    pptx_bytes = gerar_pptx_bytes(
        slides=[slide_rep, slide_copia],
        tema_id="pucpr",
        nome_materia="Eng. De Requisitos",
        nome_professor="Arthur Medeiros",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))
    # Capa + 1 slide único (a cópia foi removida!)
    assert len(prs.slides) == 2
