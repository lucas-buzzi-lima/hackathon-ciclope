"""Bateria exaustiva de testes simulando comportamentos racionais, irracionais e adversariais.

Cobre:
1. Autenticação, sessão, SQL injection, IDOR (isolamento entre professores) e turmas/revisões
2. Uploads e parsers (arquivos 0 bytes, corrompidos, extensões falsas, path traversal, PPTX 0 slides, PDFs extremos)
3. Exportação PPTX e múltiplos decks (fontes 0/negativas, nomes maliciosos/unicode/CRLF, traversal, leitura arbitrária de arquivos)
4. Relatório HTML/Markdown (XSS, javascript: URLs, dados vazios/extremos)
5. Layout, divisão de slides e Link Checker (ZeroDivisionError, SSRF, limites)
6. Blindagem anti-alucinação, acessibilidade, ETA e exposição de arquivos estáticos (/saida/atualizaaula.db)

Todas as chamadas ao Gemini são mockadas para não consumir créditos do hackathon.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from app import acessibilidade, analisador, db, extrator, ia, ilustrador, link_checker, server
from app.schemas import AnaliseResponse, DeckAnalise, Fonte, SlideAnalise, SlideConteudo

client = TestClient(server.app, raise_server_exceptions=False)


# --------------------------------------------------------------------------- fixtures e helpers


@pytest.fixture(autouse=True)
def db_isolado(tmp_path: Path, monkeypatch):
    """Isola o SQLite em um arquivo temporário por teste."""
    db_file = tmp_path / "test_bateria.db"
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(db_file))
    db.inicializar_db(db_file)
    return db_file


def _pptx_bytes(slides_spec: list[tuple[str, list[str]]] | None = None) -> bytes:
    """Cria um PPTX em memória. Se slides_spec == [], cria um PPTX válido com 0 slides."""
    prs = Presentation()
    if slides_spec is None:
        slides_spec = [("Slide 1", ["Tópico A", "Tópico B"])]
    for titulo, topicos in slides_spec:
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        if sl.shapes.title:
            sl.shapes.title.text = titulo
        if len(sl.placeholders) > 1:
            tf = sl.placeholders[1].text_frame
            tf.clear()
            for i, t in enumerate(topicos):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = t
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _pdf_bytes(paginas: list[str] | None = None) -> bytes:
    """Cria um PDF em memória com o texto de cada página."""
    doc = pymupdf.open()
    if paginas is None:
        paginas = ["Slide 1\nConteúdo de exemplo"]
    for txt in paginas:
        page = doc.new_page(width=720, height=405)
        if txt:
            page.insert_text((50, 80), txt, fontsize=20)
    data = doc.tobytes()
    doc.close()
    return data


def _png_bytes(w: int = 32, h: int = 32) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 40, 60)).save(buf, format="PNG")
    return buf.getvalue()


def _mock_analisar_materiais(monkeypatch):
    def fake_analisar(decks_entrada, plano_ensino=None, sessao_id=None, escopo_analise="aula_unica", on_progress=None, **kw):
        decks_out = []
        for deck_id, nome, slides in decks_entrada:
            s_out = [
                SlideAnalise(
                    id=s.id,
                    numero=s.numero,
                    eh_novo=False,
                    status_analise="ok",
                    original=s.to_slide_conteudo(),
                    sugerido=s.to_slide_conteudo(),
                    justificativa="Mock ok",
                )
                for s in slides
            ]
            decks_out.append(
                DeckAnalise(
                    deck_id=deck_id,
                    nome_arquivo=nome,
                    resumo_geral="Resumo mock",
                    score_acessibilidade_antes=90,
                    slides=s_out,
                )
            )
        return AnaliseResponse(
            sessao_id=sessao_id or "mock1234",
            tem_plano_ensino=bool(plano_ensino),
            cobertura_plano=None,
            decks=decks_out,
        )

    monkeypatch.setattr(analisador, "analisar_materiais", fake_analisar)


def _registrar_e_logar(email: str, senha: str = "senha123", nome: str = "Prof Teste") -> tuple[str, dict]:
    r = client.post("/api/auth/registrar", json={"nome": nome, "email": email, "senha": senha})
    assert r.status_code == 200, r.text
    data = r.json()
    return data["token"], data["professor"]


# ===========================================================================
# 1. AUTENTICAÇÃO, SESSÃO, SQL INJECTION E ISOLAMENTO MULTI-USUÁRIO (IDOR)
# ===========================================================================


class TestAuthESeguranca:
    def test_fluxo_racional_auth_completo(self):
        token, prof = _registrar_e_logar("maria@pucpr.edu.br", "segura2026", "Prof. Maria")
        assert prof["email"] == "maria@pucpr.edu.br"

        r_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r_me.status_code == 200
        assert r_me.json()["professor"]["email"] == "maria@pucpr.edu.br"

        r_out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert r_out.status_code == 200

        # Token revogado não pode mais acessar
        r_me2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r_me2.status_code == 401

    @pytest.mark.parametrize(
        "payload",
        [
            {"nome": "   ", "email": "ok@pucpr.br", "senha": "1234"},
            {"nome": "A", "email": "ok@pucpr.br", "senha": "1234"},
            {"nome": "Prof", "email": "sem-arroba", "senha": "1234"},
            {"nome": "Prof", "email": "ok@pucpr.br", "senha": "123"},
            {"nome": "Prof", "email": "@", "senha": "1234"},
            {"nome": "Prof", "email": "a@", "senha": "1234"},
            {"nome": "Prof", "email": "@b", "senha": "1234"},
            {"nome": "Prof", "email": "ok@pucpr.br", "senha": "    "},
        ],
    )
    def test_registro_com_dados_irracionais_rejeitado(self, payload):
        r = client.post("/api/auth/registrar", json=payload)
        assert r.status_code == 400, f"Aceitou cadastro inválido {payload}: {r.status_code} {r.text}"

    def test_registro_email_duplicado_case_e_espacos(self):
        _registrar_e_logar("joao@pucpr.edu.br")
        r = client.post(
            "/api/auth/registrar",
            json={"nome": "Outro Joao", "email": "  JOAO@PUCPR.EDU.BR  ", "senha": "outra"},
        )
        assert r.status_code == 409

    def test_sql_injection_em_login_e_registro(self):
        _registrar_e_logar("vitima@pucpr.edu.br", "segredo999")
        sqli_emails = [
            "' OR '1'='1",
            "vitima@pucpr.edu.br' --",
            "'; DROP TABLE professores; --",
        ]
        for e in sqli_emails:
            r = client.post("/api/auth/login", json={"email": e, "senha": "' OR '1'='1"})
            assert r.status_code == 401

        # Tabela continua íntegra e login real funciona
        r_ok = client.post("/api/auth/login", json={"email": "vitima@pucpr.edu.br", "senha": "segredo999"})
        assert r_ok.status_code == 200

    @pytest.mark.parametrize(
        "header",
        [
            {},
            {"Authorization": ""},
            {"Authorization": "Bearer "},
            {"Authorization": "Basic dXNlcjpwYXNz"},
            {"Authorization": "Bearer token-totalmente-falso"},
            {"Authorization": "Bearer ' OR '1'='1"},
        ],
    )
    def test_rotas_protegidas_bloqueiam_tokens_invalidos(self, header):
        r = client.get("/api/turmas", headers=header)
        assert r.status_code == 401

    def test_idor_professor_b_nao_acessa_nem_altera_dados_do_professor_a(self):
        tok_a, _ = _registrar_e_logar("prof_a@pucpr.edu.br")
        tok_b, _ = _registrar_e_logar("prof_b@pucpr.edu.br")

        # Prof A cria turma e salva revisão
        r_t = client.post("/api/turmas", json={"materia": "Cálculo I"}, headers={"Authorization": f"Bearer {tok_a}"})
        assert r_t.status_code == 200
        turma_id = r_t.json()["turma"]["id"]

        r_rev = client.post(
            "/api/revisoes",
            json={
                "turma_id": turma_id,
                "sessao_id": "sess-a1",
                "nome_arquivo": "aula1.pptx",
                "analise": {"decks": []},
                "decisoes": {},
                "edicoes": {},
            },
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert r_rev.status_code == 200
        rev_id = r_rev.json()["revisao"]["id"]

        # Prof B tenta alterar plano da turma de A
        r_put = client.put(
            f"/api/turmas/{turma_id}/plano",
            data={"plano_texto": "HACKEADO"},
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert r_put.status_code == 404

        # Prof B tenta listar revisões da turma de A
        r_list = client.get(f"/api/turmas/{turma_id}/revisoes", headers={"Authorization": f"Bearer {tok_b}"})
        assert r_list.status_code == 200
        assert r_list.json()["revisoes"] == []

        # Prof B tenta abrir revisão de A
        r_get = client.get(f"/api/revisoes/{rev_id}", headers={"Authorization": f"Bearer {tok_b}"})
        assert r_get.status_code == 404

        # Prof B tenta sobrescrever revisão na turma de A
        r_save = client.post(
            "/api/revisoes",
            json={
                "turma_id": turma_id,
                "revisao_id": rev_id,
                "sessao_id": "sess-a1",
                "nome_arquivo": "hack.pptx",
                "analise": {},
                "decisoes": {},
                "edicoes": {},
            },
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert r_save.status_code == 404

    def test_criar_turma_materia_vazia_e_ids_invalidos(self):
        tok, _ = _registrar_e_logar("turma_edge@pucpr.edu.br")
        h = {"Authorization": f"Bearer {tok}"}

        r_vazia = client.post("/api/turmas", json={"materia": "   "}, headers=h)
        assert r_vazia.status_code == 400

        r_inex = client.get("/api/revisoes/999999", headers=h)
        assert r_inex.status_code == 404

        r_str = client.get("/api/revisoes/nao-eh-int", headers=h)
        assert r_str.status_code == 422


# ===========================================================================
# 2. UPLOADS, PARSERS E ARQUIVOS CORROMPIDOS / VAZIOS / FALSOS
# ===========================================================================


class TestUploadsEParsers:
    @pytest.mark.parametrize(
        "filename,content",
        [
            ("vazio.pptx", b""),
            ("corrompido.pptx", b"isso nao e um pptx de verdade"),
            ("vazio.pdf", b""),
            ("corrompido.pdf", b"%PDF-1.4 lixo total corrompido"),
            ("malware.exe", b"MZ\x90\x00"),
            ("pagina.html", b"<html><body>oi</body></html>"),
            ("sem_extensao", b"qualquer coisa"),
        ],
    )
    def test_analisar_arquivos_invalidos_retorna_400_nunca_500(self, filename, content, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        r = client.post("/api/analisar", files=[("decks", (filename, content, "application/octet-stream"))])
        assert r.status_code == 400, f"Arquivo '{filename}' retornou {r.status_code}: {r.text}"

    @pytest.mark.parametrize(
        "filename,content",
        [
            ("plano_vazio.pdf", b""),
            ("plano_lixo.pdf", b"nao e pdf"),
            ("plano_lixo.docx", b"nao e docx"),
            ("plano_proibido.exe", b"MZ"),
        ],
    )
    def test_analisar_plano_invalido_retorna_400_nunca_500(self, filename, content, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        r = client.post(
            "/api/analisar",
            files=[
                ("decks", ("ok.pptx", _pptx_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
                ("plano_arquivo", (filename, content, "application/octet-stream")),
            ],
        )
        assert r.status_code == 400, f"Plano '{filename}' retornou {r.status_code}: {r.text}"

    def test_analisar_pptx_com_zero_slides(self, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        r = client.post(
            "/api/analisar",
            files=[("decks", ("zero.pptx", _pptx_bytes([]), "application/vnd.openxmlformats-officedocument.presentationml.presentation"))],
        )
        # Deve aceitar limpo (200) ou rejeitar com 400 — nunca 500
        assert r.status_code in (200, 400), f"PPTX 0 slides deu {r.status_code}: {r.text}"

    def test_analisar_pptx_slide_vazio_e_unicode_extremo(self, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        conteudo = _pptx_bytes([
            ("", []),
            ("Título 🚀 日本語 العربية <script>alert(1)</script>", ["• • • " + "A" * 1500, "Tópico normal"]),
        ])
        r = client.post(
            "/api/analisar",
            files=[("decks", ("../../traversal_tentativa.pptx", conteudo, "application/octet-stream"))],
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["decks"][0]["nome_arquivo"] == "traversal_tentativa.pptx"
        assert len(data["decks"][0]["slides"]) == 2

    def test_analisar_pdf_50_paginas_respeita_limite_40(self, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        pdf50 = _pdf_bytes([f"Slide {i}\nTexto da pagina {i}" for i in range(1, 51)])
        r = client.post("/api/analisar", files=[("decks", ("grande.pdf", pdf50, "application/pdf"))])
        assert r.status_code == 200, r.text
        assert len(r.json()["decks"][0]["slides"]) == 40

    def test_analisar_pdf_pagina_em_branco(self, monkeypatch):
        _mock_analisar_materiais(monkeypatch)
        pdf_branco = _pdf_bytes([""])
        r = client.post("/api/analisar", files=[("decks", ("branco.pdf", pdf_branco, "application/pdf"))])
        assert r.status_code == 200, r.text
        assert len(r.json()["decks"][0]["slides"]) == 1

    def test_estimar_analise_com_arquivos_corrompidos_e_validos(self):
        r = client.post(
            "/api/estimar-analise",
            files=[
                ("decks", ("lixo.pptx", b"corrompido", "application/octet-stream")),
                ("decks", ("ok.pdf", _pdf_bytes(["P1", "P2"]), "application/pdf")),
            ],
            data={"tem_plano": "true"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["total_slides"] >= 2
        assert body["estimativa_segundos"] >= 5

    def test_upload_imagem_extensao_invalida_e_imagem_falsa(self):
        # Extensão proibida -> 400
        r_ext = client.post(
            "/api/upload-imagem",
            data={"sessao_id": "sess-1", "slide_id": "s1"},
            files={"imagem": ("script.svg", b"<svg onload=alert(1)/>", "image/svg+xml")},
        )
        assert r_ext.status_code == 400

        # Conteúdo NÃO-imagem disfarçado de .png -> deveria ser rejeitado com 400
        r_fake = client.post(
            "/api/upload-imagem",
            data={"sessao_id": "../../escape", "slide_id": "../../s1"},
            files={"imagem": ("falsa.png", b"isto nao e um png valido", "image/png")},
        )
        assert r_fake.status_code == 400, f"Aceitou PNG falso sem validar imagem: {r_fake.status_code} {r_fake.text}"

    def test_upload_imagem_vazia_0_bytes(self):
        r = client.post(
            "/api/upload-imagem",
            data={"sessao_id": "sess-1", "slide_id": "s1"},
            files={"imagem": ("vazia.png", b"", "image/png")},
        )
        assert r.status_code == 400, f"Aceitou imagem 0 bytes: {r.status_code} {r.text}"

    def test_gerar_apresentacao_entradas_invalidas_retorna_400_nunca_500(self):
        # Tema vazio
        r1 = client.post("/api/gerar-apresentacao", data={"tema_aula": "   ", "plano_texto": "Unidade 1"})
        assert r1.status_code == 400

        # Sem plano
        r2 = client.post("/api/gerar-apresentacao", data={"tema_aula": "Aula 1", "plano_texto": "   "})
        assert r2.status_code == 400

        # Plano com extensão inválida (.exe)
        r3 = client.post(
            "/api/gerar-apresentacao",
            data={"tema_aula": "Aula 1"},
            files={"plano_arquivo": ("virus.exe", b"MZ", "application/octet-stream")},
        )
        assert r3.status_code == 400, f"Plano .exe em /api/gerar-apresentacao deu {r3.status_code}: {r3.text}"

        # Plano PDF corrompido
        r4 = client.post(
            "/api/gerar-apresentacao",
            data={"tema_aula": "Aula 1"},
            files={"plano_arquivo": ("lixo.pdf", b"nao e pdf", "application/pdf")},
        )
        assert r4.status_code == 400, f"Plano PDF corrompido deu {r4.status_code}: {r4.text}"

    def test_salvar_plano_turma_arquivo_corrompido_retorna_400(self):
        tok, _ = _registrar_e_logar("plano_corrompido@pucpr.edu.br")
        h = {"Authorization": f"Bearer {tok}"}
        tid = client.post("/api/turmas", json={"materia": "BD"}, headers=h).json()["turma"]["id"]

        r = client.put(
            f"/api/turmas/{tid}/plano",
            files={"plano_arquivo": ("quebrado.docx", b"nao e docx", "application/octet-stream")},
            headers=h,
        )
        assert r.status_code == 400, f"DOCX corrompido em turma deu {r.status_code}: {r.text}"

    def test_job_status_inexistente_e_job_com_arquivo_corrompido(self):
        r404 = client.get("/api/analisar/status/job-que-nao-existe")
        assert r404.status_code == 404

        r_start = client.post(
            "/api/analisar/iniciar",
            files=[("decks", ("ruim.pptx", b"lixo", "application/octet-stream"))],
        )
        assert r_start.status_code == 200
        job_id = r_start.json()["job_id"]

        # Aguarda o thread de background terminar com status 'erro'
        final = None
        for _ in range(30):
            st = client.get(f"/api/analisar/status/{job_id}").json()
            if st["status"] in ("erro", "concluido"):
                final = st
                break
            time.sleep(0.05)
        assert final is not None
        assert final["status"] == "erro"
        assert final["erro"]


# ===========================================================================
# 3. EXPORTAÇÃO PPTX, MÚLTIPLOS DECKS, HEADERS, PATH TRAVERSAL E FONTES EXTREMAS
# ===========================================================================


class TestExportacaoPptx:
    def _slide_base(self, **overrides):
        base = {
            "id": "s1",
            "decisao": "aprovado",
            "titulo": "Título de Teste",
            "topicos": ["Tópico 1", "Tópico 2"],
            "notas": "Notas do apresentador",
        }
        base.update(overrides)
        return base

    def test_exportar_lista_vazia_e_todos_descartados(self):
        for slides in ([], [self._slide_base(decisao="descartado")]):
            r = client.post(
                "/api/exportar",
                json={
                    "sessao_id": "sess-vazia",
                    "deck_id": "deck-1",
                    "nome_arquivo": "aula.pptx",
                    "tema": "pucpr",
                    "slides": slides,
                },
            )
            assert r.status_code == 200, r.text
            prs = Presentation(io.BytesIO(r.content))
            assert len(prs.slides) >= 1  # Ao menos a capa

    @pytest.mark.parametrize("tit_pt,corp_pt", [(0, 24), (-10, 24), (36, 0), (36, -5), (500, 300)])
    def test_exportar_tamanhos_fonte_irracionais_nao_da_500(self, tit_pt, corp_pt):
        r = client.post(
            "/api/exportar",
            json={
                "sessao_id": "sess-fonte",
                "deck_id": "deck-1",
                "nome_arquivo": "aula.pptx",
                "tema": "pucpr",
                "slides": [self._slide_base(tamanho_titulo_pt=tit_pt, tamanho_corpo_pt=corp_pt)],
            },
        )
        assert r.status_code in (200, 400, 422), f"Fonte ({tit_pt}, {corp_pt}) deu {r.status_code}: {r.text}"

    @pytest.mark.parametrize(
        "nome_arquivo",
        [
            "Aula 🚀 Introdução à IA 日本語.pptx",
            'aula"\r\nX-Injected: hacked.pptx',
            "../../../etc/passwd.pptx",
            "",
            "...",
            "A" * 300 + ".pptx",
        ],
    )
    def test_exportar_nome_arquivo_malicioso_ou_unicode(self, nome_arquivo):
        r = client.post(
            "/api/exportar",
            json={
                "sessao_id": "sess-nome",
                "deck_id": "deck-1",
                "nome_arquivo": nome_arquivo,
                "tema": "moderno_claro",
                "slides": [self._slide_base()],
            },
        )
        assert r.status_code == 200, f"nome_arquivo={nome_arquivo!r} falhou com {r.status_code}: {r.text}"
        cd = r.headers.get("content-disposition", "")
        assert "\r" not in cd and "\n" not in cd
        assert "X-Injected" not in r.headers

    def test_exportar_bloqueia_leitura_arbitraria_via_imagens_originais_caminho(self):
        """Um atacante não pode passar um caminho local fora de saida/ (ex.: logo/pucpr_cor.png) em imagens_originais.caminho."""
        arquivo_fora_saida = str((server.BASE_DIR / "logo" / "pucpr_cor.png").resolve())
        assert Path(arquivo_fora_saida).is_file()

        slide = self._slide_base(
            imagens_originais=[{"id": "img-evil", "alt": "roubada", "caminho": arquivo_fora_saida, "url": None}]
        )
        r = client.post(
            "/api/exportar",
            json={
                "sessao_id": "sess-lfi",
                "deck_id": "deck-1",
                "nome_arquivo": "aula.pptx",
                "tema": "pucpr",
                "slides": [slide],
            },
        )
        assert r.status_code == 200
        # Verifica se a imagem fora de saida/ foi embutida indevidamente no slide de conteúdo (índice 1)
        prs = Presentation(io.BytesIO(r.content))
        slide_conteudo = prs.slides[1]
        descrs = []
        for sh in slide_conteudo.shapes:
            try:
                d = sh._element._nvXxPr.cNvPr.get("descr") or ""
                descrs.append(d)
            except Exception:
                pass
        assert "roubada" not in descrs, "VULNERABILIDADE: imagens_originais.caminho permitiu ler arquivo fora de saida/!"

    def test_exportar_path_traversal_em_sessao_id_e_ilustracao_url(self):
        r = client.post(
            "/api/exportar",
            json={
                "sessao_id": "../../..",
                "deck_id": "../server",
                "nome_arquivo": "aula.pptx",
                "tema": "pucpr",
                "preservar_design": True,
                "slides": [
                    self._slide_base(
                        ilustracao_url="/saida/../../logo/pucpr_cor.png",
                        ilustracao_alt="traversal",
                    )
                ],
            },
        )
        assert r.status_code == 200
        prs = Presentation(io.BytesIO(r.content))
        assert len(prs.slides) >= 2

    def test_exportar_multiplos_decks_vazios_colisao_nome_e_consolidado(self):
        # Lista vazia -> 400
        r_vazio = client.post(
            "/api/exportar/multiplos",
            json={"sessao_id": "s1", "modo": "zip", "decks": []},
        )
        assert r_vazio.status_code == 400

        # Dois decks com mesmo nome no modo zip -> não pode colidir
        decks = [
            {"deck_id": "deck-1", "nome_arquivo": "aula.pptx", "slides": [self._slide_base(titulo="D1")]},
            {"deck_id": "deck-2", "nome_arquivo": "aula.pptx", "slides": [self._slide_base(titulo="D2")]},
        ]
        r_zip = client.post(
            "/api/exportar/multiplos",
            json={"sessao_id": "s1", "modo": "zip", "decks": decks},
        )
        assert r_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
            nomes = zf.namelist()
            assert len(nomes) == 2
            assert len(set(nomes)) == 2

        # Modo consolidado
        r_cons = client.post(
            "/api/exportar/multiplos",
            json={"sessao_id": "s1", "modo": "consolidado", "tema": "alto_contraste", "decks": decks},
        )
        assert r_cons.status_code == 200
        prs = Presentation(io.BytesIO(r_cons.content))
        assert len(prs.slides) >= 5  # capa + 2 divisores + 2 slides

    def test_exportar_rota_legada_inputs_estranhos(self):
        # Tema inválido -> 400
        r_tema = client.post("/api/exportar/pptx", json={"slides": [{}], "tema_id": "tema_inexistente"})
        assert r_tema.status_code == 400

        # Dicts vazios e topicos como string
        r_ok = client.post(
            "/api/exportar/pptx",
            json={"slides": [{}, {"titulo": "Só string", "topicos": "Linha 1\nLinha 2"}], "tema_id": "pucpr"},
        )
        assert r_ok.status_code == 200


# ===========================================================================
# 4. RELATÓRIO HTML/MARKDOWN — XSS, JAVASCRIPT: URLS E DADOS EXTREMOS
# ===========================================================================


class TestRelatorio:
    def test_relatorio_html_escapa_xss_e_bloqueia_javascript_href(self):
        payload = {
            "sessao_id": "s-xss",
            "deck_id": "deck-1",
            "nome_arquivo": "<script>alert('nome')</script>.pptx",
            "formato": "html",
            "score_acessibilidade_antes": 50,
            "slides": [
                {
                    "id": "s1",
                    "decisao": "aprovado",
                    "titulo": "<img src=x onerror=alert(1)>",
                    "topicos": ["<b>negrito</b>"],
                    "alteracoes": [
                        {
                            "id": "a1",
                            "categoria": "desatualizado",
                            "o_que_muda": "<script>de()</script>",
                            "para_o_que_muda": "<script>para()</script>",
                            "motivo": "<svg onload=alert(2)>",
                            "referencias": [
                                {
                                    "titulo": "Link malicioso",
                                    "url": "javascript:alert(document.cookie)",
                                    "tipo": "web_verificada",
                                }
                            ],
                            "verificada": True,
                        }
                    ],
                }
            ],
        }
        r = client.post("/api/relatorio", json=payload)
        assert r.status_code == 200
        html = r.text
        assert "<script>" not in html
        assert "<img src=x" not in html
        assert "<svg onload=" not in html
        assert "href='javascript:" not in html.lower(), "VULNERABILIDADE XSS: relatorio HTML permite href='javascript:...'!"
        assert 'href="javascript:' not in html.lower()

    def test_relatorio_validacoes_extremos(self):
        # Score fora do intervalo 0-100 -> 422
        r_score = client.post(
            "/api/relatorio",
            json={
                "sessao_id": "s1",
                "deck_id": "d1",
                "nome_arquivo": "a.pptx",
                "formato": "html",
                "score_acessibilidade_antes": 150,
                "slides": [],
            },
        )
        assert r_score.status_code == 422

        # Formato inválido em /api/exportar/relatorio -> 400
        r_fmt = client.post("/api/exportar/relatorio", json={"dados": {}, "formato": "docx"})
        assert r_fmt.status_code == 400

        # Dados completamente vazios em HTML e MD
        for fmt in ("html", "md"):
            r = client.post("/api/exportar/relatorio", json={"dados": {}, "formato": fmt})
            assert r.status_code == 200


# ===========================================================================
# 5. LAYOUT, DIVIDIR SLIDE E LINK CHECKER (ZERO DIVISION, SSRF, LIMITES)
# ===========================================================================


class TestLayoutDividirELinks:
    @pytest.mark.parametrize("tit_pt,corp_pt", [(0, 24), (-12, 24), (36, 0), (36, -8), (1, 1), (500, 500)])
    def test_verificar_layout_fontes_zero_negativas_ou_gigantes(self, tit_pt, corp_pt):
        r = client.post(
            "/api/verificar-layout",
            json={
                "titulo": "Título qualquer",
                "topicos": ["Item 1", "Item 2"],
                "tamanho_titulo_pt": tit_pt,
                "tamanho_corpo_pt": corp_pt,
                "tem_imagem": False,
            },
        )
        assert r.status_code in (200, 400, 422), f"verificar-layout ({tit_pt}, {corp_pt}) deu {r.status_code}: {r.text}"

    def test_verificar_layout_palavra_gigante_e_vazio(self):
        r1 = client.post("/api/verificar-layout", json={"titulo": "", "topicos": ["", "   ", "• • •"]})
        assert r1.status_code == 200
        assert r1.json()["transborda"] is False

        r2 = client.post("/api/verificar-layout", json={"titulo": "Teste", "topicos": ["A" * 300]})
        assert r2.status_code == 200
        assert r2.json()["transborda_horizontal"] is True

    def test_dividir_slide_fallback_deterministico_todos_casos(self, monkeypatch):
        # Força falha do cliente Gemini para testar o fallback determinístico sem gastar créditos
        monkeypatch.setattr(ia, "cliente", lambda: (_ for _ in ()).throw(RuntimeError("mock offline")))

        for titulo, topicos in [
            ("", []),
            ("Só um curto", ["Único tópico sem pontuação"]),
            ("Uma frase longa", ["Primeira frase importante. Segunda frase complementar. Terceira frase final."]),
            ("Muitos itens", [f"Tópico {i}" for i in range(1, 11)]),
        ]:
            r = client.post("/api/slides/dividir", json={"titulo": titulo, "topicos": topicos, "notas": "Nota"})
            assert r.status_code == 200, r.text
            data = r.json()
            assert data["usou_ia"] is False
            assert len(data["parte_1"]["topicos"]) >= 1
            assert len(data["parte_2"]["topicos"]) >= 1

    def test_links_verificar_esquemas_invalidos_limite_e_ssrf(self, monkeypatch):
        # Mocka urlopen para capturar se o servidor tenta conectar em alvos internos (SSRF)
        alvos_chamados: list[str] = []

        def fake_urlopen(req, timeout=3.5):
            alvos_chamados.append(req.full_url)
            raise RuntimeError("bloqueado pelo mock")

        monkeypatch.setattr(link_checker.urllib.request, "urlopen", fake_urlopen)

        # Esquemas inválidos não devem sequer chamar urlopen
        r_inv = client.post(
            "/api/links/verificar",
            json={"urls": ["file:///etc/passwd", "ftp://example.com/a", "javascript:alert(1)", "nao-eh-url"]},
        )
        assert r_inv.status_code == 200
        assert all(not item["ok"] for item in r_inv.json()["resultados"])
        assert alvos_chamados == []

        # Limite de 15 URLs
        muitas = [f"https://example.com/p{i}" for i in range(30)]
        r_lim = client.post("/api/links/verificar", json={"urls": muitas})
        assert r_lim.status_code == 200
        assert len(r_lim.json()["resultados"]) == 15

        # SSRF: IPs locais/privados/metadata NÃO devem ser consultados via urlopen
        alvos_chamados.clear()
        r_ssrf = client.post(
            "/api/links/verificar",
            json={
                "urls": [
                    "http://127.0.0.1:8000/api/exemplo",
                    "http://localhost:8000/api/exemplo",
                    "http://169.254.169.254/latest/meta-data/",
                ]
            },
        )
        assert r_ssrf.status_code == 200
        assert alvos_chamados == [], f"VULNERABILIDADE SSRF: Link Checker tentou acessar alvos internos: {alvos_chamados}"


# ===========================================================================
# 6. BLINDAGEM ANTI-ALUCINAÇÃO, ACESSIBILIDADE, ETA, ROTAS MISC E EXPOSIÇÃO /SAIDA
# ===========================================================================


class TestBlindagemAcessibilidadeESegurancaInfra:
    def test_blindar_fontes_rejeita_esquemas_nao_http_e_urls_fabricadas(self):
        fontes = [
            Fonte(titulo="Real", url="https://owasp.org/top10", tipo="web_verificada"),
            Fonte(titulo="Inventada", url="https://falsa.com/404", tipo="web_verificada"),
            Fonte(titulo="XSS", url="javascript:alert(1)", tipo="web_verificada"),
            Fonte(titulo="Plano", url="https://plano.pucpr.br", tipo="plano_ensino"),
        ]
        res = analisador.blindar_fontes(
            fontes,
            urls_grounding={"https://owasp.org/top10": "OWASP"},
            urls_plano={"https://plano.pucpr.br"},
            texto_plano="Plano de Ensino PUCPR https://plano.pucpr.br",
        )
        assert res[0].tipo == "web_verificada" and res[0].url == "https://owasp.org/top10"
        assert res[1].tipo == "verificacao_manual" and res[1].url is None
        assert res[2].tipo == "verificacao_manual" and res[2].url is None
        assert res[3].tipo == "plano_ensino" and res[3].url == "https://plano.pucpr.br"

    def test_extrair_json_varios_formatos_e_lixo(self):
        assert analisador._extrair_json('{"a": 1}') == {"a": 1}
        assert analisador._extrair_json('```json\n{"a": 2}\n```') == {"a": 2}
        assert analisador._extrair_json('Texto antes {"a": 3} texto depois') == {"a": 3}
        with pytest.raises(json.JSONDecodeError):
            analisador._extrair_json("isso nao tem json nenhum")

    def test_acessibilidade_extremos(self):
        mapa, score = acessibilidade.auditar_deck([])
        assert mapa == {} and score == 100

        # Slide com todos os problemas possíveis -> score nunca negativo (mínimo 0)
        s = extrator.SlideExtraido(
            id="s1",
            numero=1,
            origem="pptx",
            titulo="",
            topicos=["palavra " * 100],
            imagens=[extrator.ImagemExtraida(id="i1", alt="")],
            menor_fonte_pt=8.0,
            pares_cores=[((200, 200, 200), (255, 255, 255))],
            total_palavras=100,
            tem_titulo=False,
        )
        _, score_ruim = acessibilidade.auditar_deck([s])
        assert 0 <= score_ruim <= 100

    def test_eta_suavizado_extremos(self):
        job = {
            "status": "rodando",
            "inicio": 1000.0,
            "slides_processados": 0,
            "total_slides": 0,
            "estimativa_inicial": 0,
            "tem_plano": False,
            "em_cobertura": False,
        }
        # Clock skew (agora < inicio) não deve quebrar
        calc, eta, txt, ultra = server.atualizar_eta_suavizado(job, 995.0)
        assert isinstance(txt, str)
        assert eta >= 0

    def test_perguntar_vazio_e_gigante(self, monkeypatch):
        r_vazio = client.post("/api/perguntar", json={"texto": "   "})
        assert r_vazio.status_code == 400

        capturado = {}

        def fake_gerar(txt):
            capturado["len"] = len(txt)
            return "ok"

        monkeypatch.setattr(ia, "gerar_texto", fake_gerar)
        r_big = client.post("/api/perguntar", json={"texto": "X" * 10000})
        assert r_big.status_code == 200
        assert capturado["len"] == 2000

    def test_upload_imagem_bloqueia_path_traversal_em_sessao_e_slide_id(self):
        buf = io.BytesIO()
        Image.new("RGB", (24, 24), color=(138, 21, 56)).save(buf, format="PNG")
        r = client.post(
            "/api/upload-imagem",
            data={"sessao_id": "../../evil", "slide_id": "../../s1", "alt_text": "Teste seguro"},
            files={"imagem": ("ok.png", buf.getvalue(), "image/png")},
        )
        assert r.status_code == 200
        url = r.json()["ilustracao_url"]
        assert ".." not in url
        assert url.startswith("/saida/sessoes/")
        resolvido = ilustrador.resolver_caminho_ilustracao(url)
        assert resolvido is not None
        assert resolvido.resolve().is_relative_to((server.SAIDA_DIR / "sessoes").resolve())

    def test_banco_sqlite_nao_exposto_em_saida(self):
        """CRÍTICO: /saida não pode permitir download público de atualizaaula.db (senhas/tokens)."""
        # Garante que o arquivo existe no diretório real saida/ (como em produção)
        db_real = server.SAIDA_DIR / "atualizaaula.db"
        if db_real.is_file():
            r = client.get("/saida/atualizaaula.db")
            assert r.status_code in (403, 404), (
                f"VULNERABILIDADE CRÍTICA: GET /saida/atualizaaula.db retornou {r.status_code} "
                f"({len(r.content)} bytes), expondo o banco SQLite com hashes de senhas e tokens!"
            )

    def test_nenhum_modulo_cria_cliente_gemini_fora_de_ia_py(self):
        """Verifica contrato do hackathon (AGENTS.md): apenas app/ia.py cria genai.Client."""
        app_dir = server.BASE_DIR / "app"
        for py in app_dir.glob("*.py"):
            if py.name == "ia.py":
                continue
            conteudo = py.read_text(encoding="utf-8")
            assert "genai.Client(" not in conteudo, f"{py.name} instanciou genai.Client fora de app/ia.py!"
            assert "api_key=" not in conteudo, f"{py.name} usa api_key= (proibido pelas regras)!"
