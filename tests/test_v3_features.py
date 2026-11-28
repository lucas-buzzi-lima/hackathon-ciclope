"""Testes da evolução v3: Auth/SQLite, Turmas, Bibliografia do Plano, ETA, PDF->PPTX e Logo PUCPR."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation

from app.extrator import extrair_bibliografia_plano
from app.gerador_pptx import gerar_pptx_bytes, gerar_pptx_pdf_preservando_fundo_bytes
from app.server import app

client = TestClient(app)


def test_extrair_bibliografia_plano():
    plano = """
    Disciplina: Engenharia de Software
    Unidade 1: Arquitetura

    Bibliografia Básica:
    - SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.
    - VALENTE, Marco Tulio. Engenharia de Software Moderna. 2020.

    Bibliografia Complementar:
    1. OWASP Top Ten Web Application Security Risks.

    Cronograma:
    Semana 1: Introdução
    """
    obras = extrair_bibliografia_plano(plano)
    assert len(obras) == 3
    assert any("SOMMERVILLE" in o for o in obras)
    assert any("OWASP" in o for o in obras)
    assert not any("Semana 1" in o for o in obras)


def test_auth_turmas_plano_e_revisoes_sqlite(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(tmp_path / "teste.db"))

    # Login Demo 1-clique
    r_demo = client.post("/api/auth/demo")
    assert r_demo.status_code == 200
    token = r_demo.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Lista turmas iniciais da conta demo
    r_turmas = client.get("/api/turmas", headers=headers)
    assert r_turmas.status_code == 200
    turmas = r_turmas.json()["turmas"]
    assert len(turmas) >= 1
    assert len(turmas[0]["bibliografia"]) >= 3

    # Criar nova turma
    r_nova = client.post(
        "/api/turmas",
        headers=headers,
        json={"materia": "Banco de Dados", "codigo_turma": "Turma B", "semestre": "2026/1"},
    )
    assert r_nova.status_code == 200
    turma_id = r_nova.json()["turma"]["id"]

    # Salvar plano de ensino na turma e extrair bibliografia
    r_plano = client.put(
        f"/api/turmas/{turma_id}/plano",
        headers=headers,
        data={"plano_texto": "Unidade 1: SQL\nBibliografia Básica:\n- ELMASRI, Ramez. Sistemas de Banco de Dados. 7. ed."},
    )
    assert r_plano.status_code == 200
    assert any("ELMASRI" in b for b in r_plano.json()["turma"]["bibliografia"])

    # Salvar e reabrir revisão
    r_save = client.post(
        "/api/revisoes",
        headers=headers,
        json={
            "turma_id": turma_id,
            "sessao_id": "sess-bd-1",
            "nome_arquivo": "Aula01_SQL.pptx",
            "analise": {"sessao_id": "sess-bd-1", "tem_plano_ensino": True, "decks": []},
            "decisoes": {"deck-1:s1": "aprovado"},
            "edicoes": {"deck-1:s1": {"titulo": "SQL Moderno", "topicos": ["Joins"], "notas": ""}},
            "tema": "pucpr",
        },
    )
    assert r_save.status_code == 200
    rev_id = r_save.json()["revisao"]["id"]

    r_open = client.get(f"/api/revisoes/{rev_id}", headers=headers)
    assert r_open.status_code == 200
    assert r_open.json()["revisao"]["edicoes"]["deck-1:s1"]["titulo"] == "SQL Moderno"


def test_estimar_analise_pptx():
    prs = Presentation()
    for _ in range(4):
        prs.slides.add_slide(prs.slide_layouts[1])
    buf = io.BytesIO()
    prs.save(buf)

    resp = client.post(
        "/api/estimar-analise",
        data={"tem_plano": "true"},
        files=[("decks", ("aula.pptx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation"))],
    )
    assert resp.status_code == 200
    d = resp.json()
    assert d["total_slides"] == 4
    assert d["estimativa_segundos"] >= 10


def test_pptx_logo_pucpr_materia_professor_e_slide_referencias():
    pptx_bytes = gerar_pptx_bytes(
        slides=[
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Segurança Web",
                "topicos": ["OWASP Top 10 atualizado", "Privacy by Design"],
                "referencias": [
                    {"titulo": "SOMMERVILLE, Ian. Engenharia de Software.", "url": None},
                ],
            }
        ],
        tema_id="academico_pucpr",
        titulo_apresentacao="Aula 04 — Segurança",
        nome_materia="Engenharia de Software",
        nome_professor="Ana Paula",
        turma_codigo="Turma A · 2026/1",
        incluir_slide_referencias=True,
    )
    prs = Presentation(io.BytesIO(pptx_bytes))
    # Capa + 1 slide de conteúdo + 1 slide final "Referências da Aula"
    assert len(prs.slides) == 3

    textos_capa = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "ENGENHARIA DE SOFTWARE" in textos_capa
    assert "Prof. Ana Paula" in textos_capa

    textos_refs = "\n".join(s.text for s in prs.slides[2].shapes if s.has_text_frame)
    assert "Referências da Aula" in textos_refs
    assert "SOMMERVILLE" in textos_refs


def test_pdf_para_pptx_editavel_preservando_fundo(tmp_path: Path):
    pdf_path = tmp_path / "aula.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=450)
    page.draw_rect(pymupdf.Rect(0, 0, 800, 40), color=(0.54, 0.08, 0.22), fill=(0.54, 0.08, 0.22))
    page.insert_text((60, 100), "Título Antigo 2019", fontsize=24)
    page.insert_text((60, 160), "Conteúdo desatualizado", fontsize=16)
    doc.save(str(pdf_path))
    doc.close()

    pptx_bytes = gerar_pptx_pdf_preservando_fundo_bytes(
        pdf_path,
        [{"id": "s1", "decisao": "aprovado", "titulo": "Título Novo 2026", "topicos": ["Conteúdo atualizado"]}],
    )
    prs = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs.slides) == 1
    textos = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "Título Novo 2026" in textos
    assert "Conteúdo atualizado" in textos
