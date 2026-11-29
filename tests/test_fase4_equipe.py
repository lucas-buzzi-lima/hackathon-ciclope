"""Testes automatizados da FASE 4 — Pedidos da equipe (Meu perfil e referências detalhadas)."""

from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation

from app import db
from app.gerador_pptx import gerar_pptx_bytes
from app.server import app

client = TestClient(app)


# --------------------------------------------------------------------------- 4.2 Meu perfil


def test_4_2_meu_perfil_editar_senha_e_sair_todas(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(tmp_path / "t.db"))

    # Registra 2 professores para testar conflito de e-mail
    r1 = client.post(
        "/api/auth/registrar",
        json={"nome": "Prof. Maria", "email": "maria@pucpr.edu.br", "senha": "senha123"},
    )
    assert r1.status_code == 200
    token1 = r1.json()["token"]
    h1 = {"Authorization": f"Bearer {token1}"}

    r2 = client.post(
        "/api/auth/registrar",
        json={"nome": "Prof. João", "email": "joao@pucpr.edu.br", "senha": "senha456"},
    )
    assert r2.status_code == 200

    # Cria segunda sessão para Maria
    r_login2 = client.post(
        "/api/auth/login",
        json={"email": "maria@pucpr.edu.br", "senha": "senha123"},
    )
    assert r_login2.status_code == 200
    token1_b = r_login2.json()["token"]
    h1_b = {"Authorization": f"Bearer {token1_b}"}

    # Trocar só o nome sem senha -> 200 (B.4)
    r_so_nome = client.put(
        "/api/auth/perfil",
        headers=h1,
        json={"nome": "Profa. Maria", "email": "maria@pucpr.edu.br"},
    )
    assert r_so_nome.status_code == 200
    assert r_so_nome.json()["professor"]["nome"] == "Profa. Maria"

    # Trocar e-mail sem senha atual -> 400 (B.4)
    r_sem_senha = client.put(
        "/api/auth/perfil",
        headers=h1,
        json={"nome": "Profa. Maria Silva", "email": "maria.silva@pucpr.edu.br"},
    )
    assert r_sem_senha.status_code == 400

    # Atualizar nome e e-mail com senha atual correta -> 200 (B.4)
    r_up = client.put(
        "/api/auth/perfil",
        headers=h1,
        json={"nome": "Profa. Maria Silva", "email": "maria.silva@pucpr.edu.br", "senha_atual": "senha123"},
    )
    assert r_up.status_code == 200
    assert r_up.json()["professor"]["nome"] == "Profa. Maria Silva"
    assert r_up.json()["professor"]["email"] == "maria.silva@pucpr.edu.br"

    # E-mail duplicado -> 409
    r_dup = client.put(
        "/api/auth/perfil",
        headers=h1,
        json={"nome": "Profa. Maria Silva", "email": "joao@pucpr.edu.br", "senha_atual": "senha123"},
    )
    assert r_dup.status_code == 409

    # Validação compartilhada -> 400
    r_inv = client.put(
        "/api/auth/perfil",
        headers=h1,
        json={"nome": "A", "email": "invalido"},
    )
    assert r_inv.status_code == 400

    # Alterar senha: senha atual errada -> 400
    r_bad_pw = client.put(
        "/api/auth/senha",
        headers=h1,
        json={"senha_atual": "errada", "nova_senha": "novasenha"},
    )
    assert r_bad_pw.status_code == 400

    # Alterar senha com sucesso -> 200 e derruba outras sessões mantendo a atual (A.3)
    r_pw = client.put(
        "/api/auth/senha",
        headers=h1,
        json={"senha_atual": "senha123", "nova_senha": "novasenha"},
    )
    assert r_pw.status_code == 200
    assert client.get("/api/auth/me", headers=h1_b).status_code == 401
    assert client.get("/api/auth/me", headers=h1).status_code == 200
    assert (
        client.post("/api/auth/login", json={"email": "maria.silva@pucpr.edu.br", "senha": "senha123"}).status_code
        == 401
    )

    # Login com a nova senha funciona e gera uma nova sessão
    r_relogin = client.post(
        "/api/auth/login",
        json={"email": "maria.silva@pucpr.edu.br", "senha": "novasenha"},
    )
    assert r_relogin.status_code == 200
    h1_c = {"Authorization": f"Bearer {r_relogin.json()['token']}"}

    # Encerrar todas as sessões invalida ambos os tokens ativos
    r_sair = client.post("/api/auth/sair-todas", headers=h1)
    assert r_sair.status_code == 200
    assert r_sair.json()["sessoes_encerradas"] >= 2

    assert client.get("/api/auth/me", headers=h1).status_code == 401
    assert client.get("/api/auth/me", headers=h1_c).status_code == 401


def test_4_2_conta_demo_bloqueia_email_e_senha_mas_permite_nome(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(tmp_path / "t.db"))

    r_demo = client.post("/api/auth/demo")
    assert r_demo.status_code == 200
    h = {"Authorization": f"Bearer {r_demo.json()['token']}"}

    # Troca de nome permitida (200)
    r_nome = client.put(
        "/api/auth/perfil",
        headers=h,
        json={"nome": "Prof. Demo Editado", "email": "prof.demo@pucpr.edu.br"},
    )
    assert r_nome.status_code == 200
    assert r_nome.json()["professor"]["nome"] == "Prof. Demo Editado"

    # Troca de e-mail bloqueada (403)
    r_email = client.put(
        "/api/auth/perfil",
        headers=h,
        json={"nome": "Prof. Demo Editado", "email": "outro@pucpr.edu.br"},
    )
    assert r_email.status_code == 403

    # Troca de senha bloqueada (403)
    r_senha = client.put(
        "/api/auth/senha",
        headers=h,
        json={"senha_atual": "pucpr2026", "nova_senha": "outrasenha"},
    )
    assert r_senha.status_code == 403


def test_4_2_demo_retorna_503_se_autenticacao_falhar(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(db, "autenticar_professor", lambda *a, **k: None)

    r = client.post("/api/auth/demo")
    assert r.status_code == 503


# --------------------------------------------------------------------------- 4.3 Referências detalhadas


def test_4_3_pptx_referencias_compartilhadas_e_exclusao_manual():
    obra_compartilhada = {
        "titulo": "OWASP Top 10:2021",
        "url": "https://owasp.org/Top10/",
        "tipo": "web_verificada",
    }
    ref_manual = {
        "titulo": "Estatística sem fonte verificada",
        "url": None,
        "tipo": "verificacao_manual",
    }
    slides = [
        {
            "id": "s1",
            "decisao": "aprovado",
            "titulo": "Segurança Web",
            "topicos": ["A01: Broken Access Control"],
            "notas": "Nota original",
            "alteracoes": [
                {
                    "id": "a1",
                    "categoria": "desatualizado",
                    "o_que_muda": "OWASP 2017",
                    "para_o_que_muda": "OWASP 2021",
                    "motivo": "Atualizar lista OWASP",
                    "verificada": True,
                    "referencias": [obra_compartilhada],
                },
                {
                    "id": "a2",
                    "categoria": "clareza",
                    "o_que_muda": "Dado antigo",
                    "para_o_que_muda": "Dado novo",
                    "motivo": "Confirmar dado",
                    "verificada": False,
                    "referencias": [ref_manual],
                },
            ],
        },
        {
            "id": "s2",
            "decisao": "aprovado",
            "titulo": "Controles de Acesso",
            "topicos": ["Princípio do menor privilégio"],
            "notas": "",
            "alteracoes": [
                {
                    "id": "a3",
                    "categoria": "alinhamento_plano",
                    "o_que_muda": "Tópico genérico",
                    "para_o_que_muda": "Controle baseado em papéis",
                    "motivo": "Alinhar à Unidade 2",
                    "verificada": True,
                    "referencias": [obra_compartilhada],
                }
            ],
        },
    ]

    raw = gerar_pptx_bytes(slides, incluir_slide_referencias=True)
    prs = Presentation(io.BytesIO(raw))

    # Notas do slide 1 (índice 1 após capa) agrupam por alteração e separam "A conferir pelo professor:"
    notas_s1 = prs.slides[1].notes_slide.notes_text_frame.text
    assert "Alteração 1 (desatualizado)" in notas_s1
    assert "OWASP Top 10:2021" in notas_s1
    assert "A conferir pelo professor:" in notas_s1
    assert "Estatística sem fonte verificada" in notas_s1

    # Slide final de referências contém a obra compartilhada com "slides 1 e 2" e EXCLUI verificacao_manual
    textos_ref_slides = "\n".join(
        sh.text_frame.text
        for sl in list(prs.slides)[3:]
        for sh in sl.shapes
        if sh.has_text_frame
    )
    assert "Referências da Aula" in textos_ref_slides
    assert "OWASP Top 10:2021 (slides 1 e 2)" in textos_ref_slides
    hyperlinks_ref = [
        run.hyperlink.address
        for sl in list(prs.slides)[3:]
        for sh in sl.shapes
        if sh.has_text_frame
        for p in sh.text_frame.paragraphs
        for run in p.runs
        if run.hyperlink and run.hyperlink.address
    ]
    assert "https://owasp.org/Top10/" in hyperlinks_ref
    assert "Estatística sem fonte verificada" not in textos_ref_slides


def test_4_3_pptx_12_referencias_todas_aparecem_sem_corte_em_8():
    slides = [
        {
            "id": f"s{i}",
            "decisao": "aprovado",
            "titulo": f"Slide {i}",
            "topicos": [f"Tópico {i}"],
            "referencias": [
                {
                    "titulo": f"Obra Referencia Numero {i:02d}",
                    "url": f"https://exemplo.edu/obra-{i:02d}",
                    "tipo": "web_verificada",
                }
            ],
        }
        for i in range(1, 13)
    ]

    raw = gerar_pptx_bytes(slides, incluir_slide_referencias=True)
    prs = Presentation(io.BytesIO(raw))

    # Slides de referência vêm depois da capa (1) + 12 slides de conteúdo
    textos_refs = "\n".join(
        sh.text_frame.text
        for sl in list(prs.slides)[13:]
        for sh in sl.shapes
        if sh.has_text_frame
    )
    for i in range(1, 13):
        assert f"Obra Referencia Numero {i:02d}" in textos_refs


def test_4_3_relatorios_html_e_md_com_fontes_por_alteracao_indice_e_pendencias():
    payload_base = {
        "sessao_id": "s-43",
        "deck_id": "deck-1",
        "nome_arquivo": "aula_seguranca.pptx",
        "tema": "pucpr",
        "score_acessibilidade_antes": 75,
        "slides": [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Segurança Web",
                "topicos": ["OWASP 2021"],
                "alteracoes": [
                    {
                        "id": "a1",
                        "categoria": "desatualizado",
                        "o_que_muda": "OWASP 2017",
                        "para_o_que_muda": "OWASP 2021",
                        "motivo": "Atualizar versão",
                        "verificada": True,
                        "referencias": [
                            {
                                "titulo": "OWASP Top 10:2021",
                                "url": "https://owasp.org/Top10/",
                                "tipo": "web_verificada",
                            },
                            {
                                "titulo": "Link perigoso",
                                "url": "javascript:alert(1)",
                                "tipo": "web_verificada",
                            },
                        ],
                    },
                    {
                        "id": "a2",
                        "categoria": "clareza",
                        "o_que_muda": "Percentual antigo",
                        "para_o_que_muda": "Percentual novo",
                        "motivo": "Revisar estatística",
                        "verificada": False,
                        "referencias": [
                            {
                                "titulo": "Percentual sem fonte",
                                "url": None,
                                "tipo": "verificacao_manual",
                            }
                        ],
                    },
                ],
            },
            {
                "id": "s2",
                "decisao": "aprovado",
                "titulo": "Privacidade",
                "topicos": ["LGPD"],
                "alteracoes": [
                    {
                        "id": "a3",
                        "categoria": "alinhamento_plano",
                        "o_que_muda": "Sem referência",
                        "para_o_que_muda": "Com OWASP",
                        "motivo": "Unidade 2",
                        "verificada": True,
                        "referencias": [
                            {
                                "titulo": "OWASP Top 10:2021",
                                "url": "https://owasp.org/Top10/",
                                "tipo": "web_verificada",
                            }
                        ],
                    }
                ],
            },
        ],
    }

    r_md = client.post("/api/relatorio", json={**payload_base, "formato": "markdown"})
    assert r_md.status_code == 200
    md = r_md.text
    assert "## Índice de referências" in md
    assert "[OWASP Top 10:2021](https://owasp.org/Top10/) (slides 1 e 2)" in md
    assert "## Pendências de verificação manual" in md
    assert "Percentual sem fonte" in md
    assert "Referências desta alteração" in md

    r_html = client.post("/api/relatorio", json={**payload_base, "formato": "html"})
    assert r_html.status_code == 200
    html = r_html.text
    assert "<h2>Índice de referências</h2>" in html
    assert "<h2>Pendências de verificação manual</h2>" in html
    assert "slides 1 e 2" in html
    assert "Percentual sem fonte" in html
    assert "javascript:alert" not in html
