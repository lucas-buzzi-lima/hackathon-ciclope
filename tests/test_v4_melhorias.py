"""Testes automatizados para os 5 itens da Parte 2 (v4)."""

from __future__ import annotations

import io
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app import analisador, db
from app.gerador_pptx import (
    _encontrar_area_livre_pptx,
    amostrar_cor_e_contraste_regiao,
    gerar_pptx_bytes,
)
from app.schemas import AnaliseResponse, DeckAnalise, SlideAnalise, SlideConteudo
from app.server import app
from app.verificador_layout import verificar_transbordo_slide

client = TestClient(app)


# 2.1 — Histórico de tempos reais + job assíncrono com progresso e ETA
def test_2_1_historico_metricas_e_job_progresso_real(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "metricas.db"
    monkeypatch.setenv("ATUALIZAAULA_DB_PATH", str(db_file))

    est_inicial = db.estimar_duracao_por_historico("pdf", 800.0, 10, True, db_path=db_file)
    db.registrar_metrica_execucao("pdf", 800.0, 10, True, 45.0, db_path=db_file)
    est_calibrada = db.estimar_duracao_por_historico("pdf", 800.0, 10, True, db_path=db_file)
    assert est_calibrada > est_inicial

    # Testa /api/analisar/iniciar + polling /api/analisar/status/{job_id}
    def fake_analisar(
        decks_entrada,
        plano_ensino=None,
        sessao_id=None,
        *,
        usar_grounding=True,
        escopo_analise="aula_unica",
        on_progress=None,
        nivel_wcag="AA",
    ):
        if on_progress:
            on_progress("Analisando slide 1 de 1", 1, 1)
        return AnaliseResponse(
            sessao_id=sessao_id or "job-ok",
            tem_plano_ensino=bool(plano_ensino),
            decks=[
                DeckAnalise(
                    deck_id="deck-1",
                    nome_arquivo="aula.pptx",
                    resumo_geral="OK",
                    score_acessibilidade_antes=90,
                    slides=[
                        SlideAnalise(
                            id="s1",
                            numero=1,
                            status_analise="ok",
                            original=SlideConteudo(titulo="Intro", topicos=["Item 1"]),
                            sugerido=SlideConteudo(titulo="Intro", topicos=["Item 1"]),
                            justificativa="OK",
                        )
                    ],
                )
            ],
        )

    monkeypatch.setattr(analisador, "analisar_materiais", fake_analisar)

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Intro"
    buf = io.BytesIO()
    prs.save(buf)

    r_init = client.post(
        "/api/analisar/iniciar",
        files=[("decks", ("aula.pptx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation"))],
    )
    assert r_init.status_code == 200
    job_id = r_init.json()["job_id"]

    status_final = None
    for _ in range(30):
        r_st = client.get(f"/api/analisar/status/{job_id}")
        assert r_st.status_code == 200
        d = r_st.json()
        if d["status"] == "concluido":
            status_final = d
            break
        time.sleep(0.1)

    assert status_final is not None
    assert status_final["progresso_pct"] == 100
    assert status_final["resultado"]["decks"][0]["nome_arquivo"] == "aula.pptx"


# 2.2 — Links da Biblioteca PUCPR com encoding correto + rejeição de títulos genéricos
def test_2_2_links_biblioteca_pucpr():
    refs_reais = [
        "SOMMERVILLE, Ian. Engenharia de Software",
        "OWASP Top Ten Web Application Security Risks",
        "LGPD Lei nº 13.709/2018",
    ]
    for titulo in refs_reais:
        url = analisador.gerar_url_busca_biblioteca(titulo)
        assert url is not None
        assert url.startswith("https://pergamum-biblioteca.pucpr.br/pesquisa_geral?for=LIVRE&q=")
        assert url.endswith("&page=1&perPage=20")
        assert " " not in url

    # Títulos inválidos ou genéricos não geram link quebrado
    assert analisador.gerar_url_busca_biblioteca("") is None
    assert analisador.gerar_url_busca_biblioteca("Fonte") is None
    assert analisador.gerar_url_busca_biblioteca("Recomendação pedagógica") is None


# 2.3 — Escolha do tamanho da fonte refletida no PPTX gerado
def test_2_3_tamanho_fonte_escolhido_no_pptx():
    pptx_bytes = gerar_pptx_bytes(
        slides=[
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Arquitetura Limpa",
                "topicos": ["Separação de camadas", "Independência de frameworks"],
                "tamanho_titulo_pt": 40,
                "tamanho_corpo_pt": 26,
            }
        ],
        incluir_slide_referencias=False,
    )
    prs = Presentation(io.BytesIO(pptx_bytes))
    slide_conteudo = prs.slides[1]
    tamanhos = [
        p.font.size.pt
        for sh in slide_conteudo.shapes
        if sh.has_text_frame
        for p in sh.text_frame.paragraphs
        if p.text.strip() and p.font.size is not None
    ]
    assert 40.0 in tamanhos
    assert 26.0 in tamanhos


# 2.4 — Área livre sem sobrepor imagem + amostragem real de pixels e contraste WCAG
def test_2_4_area_livre_e_contraste_real_pixels():
    # Testa detecção de área livre quando há imagem grande à direita
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    buf_img = io.BytesIO()
    Image.new("RGB", (200, 200), color=(20, 20, 20)).save(buf_img, format="PNG")
    slide.shapes.add_picture(io.BytesIO(buf_img.getvalue()), Inches(7.5), Inches(1.8), width=Inches(4.8))

    left, top, width, height, aviso = _encontrar_area_livre_pptx(slide)
    assert left < 2.0
    assert left + width <= 7.0  # não sobrepõe a imagem à direita (7.5 in)
    assert aviso is not None and "esquerda" in aviso

    # Testa amostragem real de pixels em fundo escuro (texto preto deve virar branco)
    buf_escuro = io.BytesIO()
    Image.new("RGB", (400, 225), color=(15, 18, 25)).save(buf_escuro, format="PNG")
    cor_final, precisa_painel, msg = amostrar_cor_e_contraste_regiao(
        buf_escuro.getvalue(), 0.1, 0.2, 0.8, 0.6, (24, 24, 27), texto_grande=False
    )
    assert cor_final == (255, 255, 255)
    assert precisa_painel is False
    assert msg is not None and "branco" in msg


# 2.5 — Verificação de transbordo horizontal/vertical (redução até 18pt ou sugestão de dividir)
def test_2_5_verificar_transbordo_texto():
    # Caso 1: cabe perfeitamente
    ok = verificar_transbordo_slide("Título curto", ["Ponto 1", "Ponto 2"], tamanho_corpo_pt=24)
    assert ok.transborda is False

    # Caso 2: excesso moderado -> reduz fonte sem descer abaixo de 18pt
    moderado = verificar_transbordo_slide(
        "Título",
        [f"Tópico {i} explicando o conceito com detalhes claros para a turma." for i in range(6)],
        tamanho_corpo_pt=28,
    )
    assert moderado.transborda is True
    assert moderado.sugerir_dividir is False
    assert moderado.fonte_corpo_sugerida_pt is not None and moderado.fonte_corpo_sugerida_pt >= 18

    # Caso 3: excesso extremo -> sugere dividir em 2 slides via API
    r_api = client.post(
        "/api/verificar-layout",
        json={
            "titulo": "Slide sobrecarregado",
            "topicos": [f"Parágrafo muito longo número {i} " + ("conteúdo extenso " * 14) for i in range(10)],
            "tamanho_titulo_pt": 36,
            "tamanho_corpo_pt": 24,
            "tem_imagem": False,
        },
    )
    assert r_api.status_code == 200
    d = r_api.json()
    assert d["transborda"] is True
    assert d["sugerir_dividir"] is True
    assert "2 slides" in d["mensagem"]


def test_escopo_aula_unica_no_prompt():
    prompt_aula = analisador._montar_prompt_curadoria_plano(
        [{"deck_id": "deck-1", "nome_arquivo": "Aula02_Stakeholders.pdf", "slides": []}],
        "RA1: Stakeholders\nRA5: Rastreabilidade",
        escopo_analise="aula_unica",
    )
    assert "APENAS ESTA AULA" in prompt_aula
    assert "NÃO cobre nem marque como \"ausente\"" in prompt_aula
