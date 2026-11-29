"""Testes da v6: anti-marcador-duplo e anti-transbordo nos 3 templates (Item 7),
os 3 cenários reais do Item 3 (Brainstorming, Scrum/Diagrama, Think-Pair-Share)
e geração assíncrona de deck novo com tem_arquivo_base=False (Itens 4 e 5)."""

from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation

from app import analisador, server
from app.gerador_pptx import gerar_pptx_bytes, gerar_pptx_pdf_preservando_fundo_bytes
from app.verificador_layout import limpar_marcador_e_nivel

client = TestClient(server.app)

_MARCADOR_DUPLO_RE = re.compile(r"[•◦\-\*]\s+[•◦\-\*]")


def test_item_7_sem_marcador_duplo_e_sem_transbordo_nos_3_templates():
    # Valida limpeza de marcadores
    txt, nivel = limpar_marcador_e_nivel("• • Formação acadêmica, trajetória e tempo de experiência")
    assert txt == "Formação acadêmica, trajetória e tempo de experiência"
    assert nivel == 1

    slides_teste = [
        {
            "id": "s1",
            "decisao": "aprovado",
            "titulo": "TDE 02: Entrevista com Analista de Requisitos",
            "topicos": [
                "• Carga horária estimada: 6 horas | Entrega individual no Canvas",
                "Roteiro de investigação:",
                "• • Formação acadêmica, trajetória e tempo de experiência",
                "  - Atividades diárias, competências essenciais e tipos de projeto",
                "• • Principais desafios e dificuldades na rotina da função",
            ],
        },
        {
            "id": "s2",
            "decisao": "aprovado",
            "titulo": "Regras do Projeto: Papéis e Responsabilidades",
            "topicos": [
                f"• Item detalhado {i}: responsabilidade formal do membro da equipe durante as cerimônias da Sprint com evidências auditáveis no repositório."
                for i in range(1, 10)
            ],
        },
    ]

    for tema in ("academico_pucpr", "moderno_claro", "alto_contraste"):
        pptx_bytes = gerar_pptx_bytes(slides_teste, tema_id=tema, incluir_slide_referencias=False)
        prs = Presentation(io.BytesIO(pptx_bytes))

        # Slide 2 muito longo deve ter sido dividido em continuação (>= 4 slides: capa + s1 + s2 + s2 cont)
        assert len(prs.slides) >= 4
        titulos = [
            " ".join(sh.text for sh in sl.shapes if sh.has_text_frame)
            for sl in prs.slides
        ]
        assert any("(continuação)" in t for t in titulos)

        # Falha se existir QUALQUER marcador duplicado ("• •" ou "• -") em qualquer parágrafo!
        for sl in prs.slides:
            for sh in sl.shapes:
                if sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        assert not _MARCADOR_DUPLO_RE.search(p.text), f"Marcador duplo em {tema}: {p.text!r}"


def test_item_3_tres_cenarios_reais_pdf_preservando_design(tmp_path: Path):
    pdf_path = tmp_path / "aula_real_3_cenarios.pdf"
    doc = pymupdf.open()

    # 1) Brainstorming: retângulo azul-marinho central (x=180..620) sobre fundo claro
    p1 = doc.new_page(width=800, height=450)
    p1.draw_rect(pymupdf.Rect(180, 50, 620, 410), color=(0.04, 0.12, 0.32), fill=(0.04, 0.12, 0.32))
    p1.insert_text((200, 95), "Dinâmica Prática: Brainstorming", fontsize=20, color=(1, 1, 1))
    p1.insert_text((200, 150), "Objetivo: elicitar propostas de projeto nos eixos.", fontsize=14, color=(1, 1, 1))
    p1.insert_text((200, 190), "Organização: grupos de 5 integrantes em 20 minutos.", fontsize=14, color=(1, 1, 1))

    # 2) Ciclo Ágil / Scrum: página de diagrama (alta variância visual + pouco texto nativo)
    p2 = doc.new_page(width=800, height=450)
    for row in range(0, 450, 30):
        for col in range(0, 800, 40):
            cor = (0.1, 0.45, 0.8) if ((row // 30 + col // 40) % 2 == 0) else (0.95, 0.95, 0.95)
            p2.draw_rect(pymupdf.Rect(col, row, col + 40, row + 30), color=cor, fill=cor)
    p2.insert_text((60, 40), "Scrum", fontsize=18, color=(0, 0, 0))

    # 3) Think-Pair-Share: retângulo verde na metade esquerda (x=30..410), foto/branco à direita
    p3 = doc.new_page(width=800, height=450)
    p3.draw_rect(pymupdf.Rect(30, 30, 410, 420), color=(0.0, 0.68, 0.31), fill=(0.0, 0.68, 0.31))
    p3.insert_text((50, 80), "TDE 02: Think-Pair-Share", fontsize=18, color=(0, 0, 0))
    p3.insert_text((50, 140), "Dinâmica em duplas durante 10 minutos na sala.", fontsize=14, color=(0, 0, 0))
    p3.insert_text((50, 180), "Comparar trajetórias e escolher o melhor relato.", fontsize=14, color=(0, 0, 0))

    doc.save(str(pdf_path))
    doc.close()

    ajustes: list[str] = []
    pptx_bytes = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Dinâmica Prática: Brainstorming para Ideação",
                "topicos": ["Objetivo: elicitar propostas", "Duração: 20 minutos"],
            },
            {
                "id": "s2",
                "decisao": "aprovado",
                "titulo": "Ciclo Ágil: Framework Scrum no Projeto Integrado",
                "topicos": ["Product Backlog e Sprints", "Daily Scrum e Review"],
            },
            {
                "id": "s3",
                "decisao": "aprovado",
                "titulo": "TDE 02: Discussão em Duplas (Think-Pair-Share)",
                "topicos": ["Dinâmica em duplas (10 min)", "Comparar trajetórias"],
            },
        ],
        ajustes_out=ajustes,
    )

    prs = Presentation(io.BytesIO(pptx_bytes))
    # 4 slides: Brainstorming + Scrum (diagrama intacto!) + Scrum (conteúdo separado!) + Think-Pair-Share
    assert len(prs.slides) == 4

    # Slide 1 (Brainstorming): caixas de texto devem caber dentro da largura da forma azul (< 8.0 in)
    for sh in prs.slides[0].shapes:
        if sh.has_text_frame:
            assert (sh.width / 914400.0) < 8.0

    # Slide 2 (Scrum diagrama): preservado 100% intacto SEM nenhuma caixa de texto por cima!
    assert all(not sh.has_text_frame for sh in prs.slides[1].shapes)
    # Slide 3: conteúdo do Scrum movido para slide separado logo depois
    assert any("Scrum" in sh.text for sh in prs.slides[2].shapes if sh.has_text_frame)

    # Slide 4 (Think-Pair-Share): texto contido na metade esquerda verde (< 7.0 in de largura)
    for sh in prs.slides[3].shapes:
        if sh.has_text_frame:
            assert (sh.width / 914400.0) < 7.0


def test_itens_4_e_5_gerar_apresentacao_assincrona_sem_arquivo_base(monkeypatch):
    def fake_gemini(conteudo, *, usar_grounding=True):
        return (
            json.dumps(
                {
                    "resumo_geral": "Apresentação aprofundada para TE3.",
                    "slides": [
                        {"titulo": "TE3 – Análise de Requisitos", "topicos": ["Engenharia de Requisitos"], "notas": "Capa detalhada.", "referencias": []},
                        {"titulo": "Objetivos (RA2)", "topicos": ["Aplicar técnicas de análise"], "notas": "Explicação detalhada do RA2.", "referencias": []},
                    ],
                },
                ensure_ascii=False,
            ),
            {},
        )

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini)

    r_init = client.post(
        "/api/gerar-apresentacao/iniciar",
        data={
            "tema_aula": "TE3 – Análise de Requisitos",
            "plano_texto": "RA2: Análise de Requisitos\nBibliografia Básica:\n- SOMMERVILLE, Ian. Engenharia de Software.",
        },
    )
    assert r_init.status_code == 200
    job_id = r_init.json()["job_id"]

    final = None
    for _ in range(30):
        st = client.get(f"/api/analisar/status/{job_id}").json()
        if st["status"] == "concluido":
            final = st
            break
        time.sleep(0.1)

    assert final is not None
    assert final["progresso_pct"] == 100
    assert final["resultado"]["tem_arquivo_base"] is False


def test_exemplo_pronto_preserva_design_original():
    r_ex = client.get("/api/exemplo")
    assert r_ex.status_code == 200
    dados = r_ex.json()
    deck = dados["decks"][0]

    slides_export = []
    for s in deck["slides"]:
        slides_export.append(
            {
                "id": s["id"],
                "decisao": "aprovado",
                "titulo": s["sugerido"]["titulo"],
                "topicos": s["sugerido"]["topicos"],
                "notas": s["sugerido"]["notas"],
                "fontes": s["fontes"],
                "alteracoes": s["alteracoes"],
            }
        )

    r_exp = client.post(
        "/api/exportar",
        json={
            "sessao_id": dados["sessao_id"],
            "deck_id": deck["deck_id"],
            "nome_arquivo": deck["nome_arquivo"],
            "tema": "pucpr",
            "preservar_design": True,
            "slides": slides_export,
        },
    )
    assert r_exp.status_code == 200
    prs = Presentation(io.BytesIO(r_exp.content))
    # 4 slides originais preservados + 1 novo slide (s5-novo) = 5 slides (sem capa extra)
    assert len(prs.slides) == 5
    # Slide 1 preserva a barra superior azul-marinho do deck original de 2021
    cores_shapes_s1 = []
    for sh in prs.slides[0].shapes:
        try:
            if sh.fill.type is not None and sh.fill.fore_color.rgb is not None:
                cores_shapes_s1.append(str(sh.fill.fore_color.rgb))
        except Exception:
            pass
    assert "1C3862" in cores_shapes_s1
    # Slide 2 recebe conteúdo atualizado do OWASP Top 10
    textos_s2 = "\n".join(sh.text for sh in prs.slides[1].shapes if sh.has_text_frame)
    assert "OWASP Top 10 (Atualizado)" in textos_s2
    # Slide 5 é o novo slide de Governança de IA
    textos_s5 = "\n".join(sh.text for sh in prs.slides[4].shapes if sh.has_text_frame)
    assert "Governança de IA" in textos_s5
