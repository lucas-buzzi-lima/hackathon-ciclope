"""Testes automatizados da FASE 1 (itens 1.1 a 1.8 — bugs críticos)."""

from __future__ import annotations

import io
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches

from app import analisador, extrator, link_checker, server
from app.extrator import SlideExtraido
from app.gerador_pptx import atualizar_pptx_preservando_design_bytes
from app.schemas import AlteracaoSugerida, Fonte

client = TestClient(server.app)


def _criar_pptx_3_marcas(destino: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for idx in (1, 2, 3):
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = f"Original {idx}"
        sl.placeholders[1].text_frame.paragraphs[0].text = f"Corpo original {idx}"
        tb = sl.shapes.add_textbox(Inches(9.5), Inches(6.5), Inches(3.0), Inches(0.6))
        tb.text_frame.paragraphs[0].text = f"marca-{idx}"
    prs.save(str(destino))
    return destino


def test_1_1_preservar_design_reordenacao_e_slide_dividido_por_id(tmp_path: Path):
    orig = _criar_pptx_3_marcas(tmp_path / "deck3.pptx")

    # (a) Reordenação [s3, s1, s2]: cada slide mantém sua marca original
    out_a = atualizar_pptx_preservando_design_bytes(
        orig,
        [
            {"id": "s3", "decisao": "aprovado", "titulo": "Novo 3", "topicos": ["T3"]},
            {"id": "s1", "decisao": "aprovado", "titulo": "Novo 1", "topicos": ["T1"]},
            {"id": "s2", "decisao": "aprovado", "titulo": "Novo 2", "topicos": ["T2"]},
        ],
    )
    prs_a = Presentation(io.BytesIO(out_a))
    assert len(prs_a.slides) == 3
    textos_a = [
        " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
        for sl in prs_a.slides
    ]
    assert "Novo 3" in textos_a[0] and "marca-3" in textos_a[0]
    assert "Novo 1" in textos_a[1] and "marca-1" in textos_a[1]
    assert "Novo 2" in textos_a[2] and "marca-2" in textos_a[2]

    # (b) Slide dividido s1-p2-ab12 entre s1 e s2: slide 2 da saída é novo e slide 3 mantém marca-2
    out_b = atualizar_pptx_preservando_design_bytes(
        orig,
        [
            {"id": "s1", "decisao": "original", "titulo": "Original 1", "topicos": ["Corpo original 1"]},
            {"id": "s1-p2-ab12", "decisao": "aprovado", "titulo": "Parte 2 do 1", "topicos": ["Extra"]},
            {"id": "s2", "decisao": "aprovado", "titulo": "Novo 2", "topicos": ["T2"]},
            {"id": "s3", "decisao": "aprovado", "titulo": "Novo 3", "topicos": ["T3"]},
        ],
    )
    prs_b = Presentation(io.BytesIO(out_b))
    assert len(prs_b.slides) == 4
    textos_b = [
        " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
        for sl in prs_b.slides
    ]
    assert "marca-1" in textos_b[0]
    assert "Parte 2 do 1" in textos_b[1] and "marca-" not in textos_b[1]
    assert "Novo 2" in textos_b[2] and "marca-2" in textos_b[2]
    assert "Novo 3" in textos_b[3] and "marca-3" in textos_b[3]


def test_1_3_grounding_resolve_redirect_e_bloqueia_url_inventada_mesmo_dominio(monkeypatch):
    redirect_uri = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE12345"
    monkeypatch.setattr(
        link_checker,
        "resolver_redirecionamento",
        lambda u, timeout=3.0: "https://www.OWASP.org/www-project-top-ten/#sec" if u == redirect_uri else None,
    )
    fake_resp = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=SimpleNamespace(
                    grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri=redirect_uri, title="owasp.org"))]
                )
            )
        ]
    )
    mapa = analisador.extrair_fontes_grounding(fake_resp)
    assert "https://owasp.org/www-project-top-ten" in mapa

    # URL real resolvida -> continua web_verificada
    f_ok = Fonte(titulo="OWASP Top 10", url="https://owasp.org/www-project-top-ten/", tipo="web_verificada")
    # URL inventada no mesmo domínio -> vira verificacao_manual!
    f_fake = Fonte(titulo="OWASP Fake", url="https://owasp.org/pagina-inventada", tipo="web_verificada")
    res = analisador.blindar_fontes([f_ok, f_fake], mapa, set())

    assert res[0].tipo == "web_verificada"
    assert res[0].url == "https://owasp.org/www-project-top-ten/"
    assert res[1].tipo == "verificacao_manual"
    assert res[1].url is None


def test_1_4_obra_inventada_nao_passa_como_plano_ensino():
    plano = (
        "Disciplina: Engenharia de Requisitos\n"
        "Bibliografia Básica:\n"
        "- SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.\n"
        "- WIEGERS, Karl; BEATTY, Joy. Software Requirements. 3. ed. Microsoft Press, 2013.\n"
    )
    f_inventada = Fonte(titulo="Livro Inventado da Silva, 2025", url=None, tipo="plano_ensino")
    f_real = Fonte(titulo="SOMMERVILLE, Ian. Engenharia de Software (2019)", url=None, tipo="plano_ensino")

    alt_inv = AlteracaoSugerida(
        id="alt-1",
        categoria="desatualizado",
        o_que_muda="A",
        para_o_que_muda="B",
        motivo="M",
        referencias=[f_inventada],
        verificada=True,
    )
    alt_real = AlteracaoSugerida(
        id="alt-2",
        categoria="alinhamento_plano",
        o_que_muda="C",
        para_o_que_muda="D",
        motivo="M",
        referencias=[f_real],
        verificada=True,
    )

    out = analisador.blindar_alteracoes([alt_inv, alt_real], {}, set(), texto_plano=plano)
    assert out[0].referencias[0].tipo == "verificacao_manual"
    assert "(não encontrada no Plano de Ensino)" in out[0].referencias[0].titulo
    assert out[0].verificada is False

    assert out[1].referencias[0].tipo == "plano_ensino"
    assert out[1].verificada is True


def test_1_5_bibliografia_preservada_em_plano_longo(tmp_path: Path):
    corpo_longo = ("Unidade de conteúdo programático detalhado sobre Engenharia de Software. " * 260) + "\n"
    bib = (
        "\nBibliografia Básica:\n"
        "- PRESSMAN, Roger S. Engenharia de Software: uma abordagem profissional. 8. ed. AMGH, 2016.\n"
        "- SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.\n"
    )
    txt_path = tmp_path / "plano_longo.txt"
    txt_path.write_text(corpo_longo + bib, encoding="utf-8")
    assert txt_path.stat().st_size > 18000

    extraido = extrator.extrair_plano_ensino(caminho=txt_path)
    obras = extrator.extrair_bibliografia_plano(extraido)
    assert any("PRESSMAN" in o for o in obras)
    assert any("SOMMERVILLE" in o for o in obras)


def test_1_6_json_invalido_nao_derruba_analise_e_tenta_no_maximo_2_vezes():
    slides = [
        SlideExtraido(id="s1", numero=1, origem="pptx", titulo="Intro", topicos=["Item 1"], notas=""),
    ]
    chamadas = {"n": 0}

    def fake_gemini(prompt, *, usar_grounding=True):
        chamadas["n"] += 1
        return "isto não é json válido!", {}

    with patch("app.analisador._chamar_gemini_com_grounding", side_effect=fake_gemini):
        deck = analisador.analisar_deck("aula.pptx", slides, plano_ensino=None)

    assert chamadas["n"] == 2
    assert len(deck.slides) == 1
    assert deck.slides[0].alteracoes == []
    assert "A IA não devolveu uma resposta válida para este lote" in deck.slides[0].justificativa


def test_1_7_job_com_pdf_escaneado_sem_texto_marca_erro_e_nao_chama_gemini(tmp_path: Path, monkeypatch):
    # Cria um PDF em branco (sem texto algum, simulando PDF escaneado)
    pdf_vazio = tmp_path / "escaneado.pdf"
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    doc.save(str(pdf_vazio))
    doc.close()

    chamou_gemini = {"ok": False}

    def fake_gerar(*args, **kwargs):
        chamou_gemini["ok"] = True
        raise AssertionError("Não deveria chamar o Gemini quando o plano está vazio!")

    monkeypatch.setattr(analisador, "gerar_apresentacao_do_plano", fake_gerar)

    r = client.post(
        "/api/gerar-apresentacao/iniciar",
        data={"tema_aula": "TE1 – Fundamentos", "nome_materia": "Eng. Requisitos"},
        files={"plano_arquivo": ("escaneado.pdf", pdf_vazio.read_bytes(), "application/pdf")},
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    status_final = None
    for _ in range(30):
        st = client.get(f"/api/analisar/status/{job_id}").json()
        if st["status"] in ("erro", "concluido"):
            status_final = st
            break
        time.sleep(0.1)

    assert status_final is not None
    assert status_final["status"] == "erro"
    assert "PDF escaneado" in (status_final["erro"] or "")
    assert chamou_gemini["ok"] is False


def test_1_8_rota_ilustrar_removida_e_status_sistema_alinhado():
    r = client.post("/api/ilustrar", json={})
    assert r.status_code in (404, 405)

    st = client.get("/api/status-sistema").json()
    nomes = [m["nome"] for m in st["modulos"]]
    assert "Ilustração sob Demanda" not in nomes
