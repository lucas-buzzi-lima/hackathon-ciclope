"""Testes do diagnóstico e correção de grounding (H1), aquisição e rótulo de evidência (Fase 2 e 3)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace

from pptx import Presentation

from app import analisador, ia, link_checker
from app.extrator import SlideExtraido
from app.gerador_pptx import gerar_pptx_bytes
from app.relatorio import gerar_relatorio_html, gerar_relatorio_markdown
from app.schemas import Fonte, SolicitacaoAquisicaoRequest

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "grounding_real.json"


def test_h1_tentativa_com_busca_nao_usa_response_mime_type_e_fallback_avisa_no_resumo(monkeypatch):
    chamadas_cfg: list[dict] = []

    class _FakeModels:
        def generate_content(self, *, model, contents, config):
            chamadas_cfg.append(
                {
                    "has_tools": bool(getattr(config, "tools", None)),
                    "mime": getattr(config, "response_mime_type", None),
                }
            )
            if getattr(config, "tools", None):
                raise RuntimeError("Busca indisponível")
            payload = {
                "resumo_parcial": "Resumo base.",
                "slides": [
                    {
                        "slide_id": "s1",
                        "status_analise": "ok",
                        "titulo_sugerido": "Slide 1",
                        "topicos_sugeridos": ["T1"],
                        "notas_sugeridas": "",
                        "justificativa": "OK",
                        "alteracoes": [],
                        "fontes": [],
                        "alts_imagens": {},
                    }
                ],
            }
            return SimpleNamespace(text=json.dumps(payload), candidates=[])

    monkeypatch.setattr(ia, "rotulos", lambda: {ia.ROTULO: "teste+pucpr.br"})
    monkeypatch.setattr(ia, "cliente", lambda: SimpleNamespace(models=_FakeModels()))
    monkeypatch.setattr(ia, "texto_da_resposta", lambda r: r.text)

    slides = [
        SlideExtraido(
            id="s1",
            numero=1,
            origem="pptx",
            titulo="Slide 1",
            topicos=["T1"],
            notas="",
            imagens=[],
            menor_fonte_pt=24.0,
            pares_cores=[],
            total_palavras=2,
            tem_titulo=True,
        )
    ]
    deck = analisador.analisar_deck(
        deck_id="deck-1",
        nome_arquivo="aula.pptx",
        slides_extraidos=slides,
        plano_ensino=None,
        usar_grounding=True,
    )
    assert chamadas_cfg[0] == {"has_tools": True, "mime": None}
    assert chamadas_cfg[1] == {"has_tools": False, "mime": "application/json"}
    assert "A busca do Google não respondeu" in deck.resumo_geral


def test_fixture_grounding_real_aceita_fonte_resolvida_e_bloqueia_inventada(monkeypatch):
    assert FIXTURE_PATH.is_file()
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    dados_ia = analisador._extrair_json(fixture["texto"])

    redirect_owasp = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/TEST_OWASP"
    monkeypatch.setattr(
        link_checker,
        "resolver_redirecionamento",
        lambda u, timeout=3.0: "https://owasp.org/Top10/" if u == redirect_owasp else None,
    )

    resp_fake = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=SimpleNamespace(
                    grounding_chunks=[
                        SimpleNamespace(web=SimpleNamespace(uri=redirect_owasp, title="owasp.org"))
                    ]
                )
            )
        ]
    )
    urls_grounding = analisador.extrair_fontes_grounding(resp_fake)

    # Fonte real da fixture (OWASP Top 10) passa como web_verificada; inventada é rebaixada
    ref_fixture = dados_ia["slides"][0]["alteracoes"][0]["referencias"][0]
    f_real = Fonte(**ref_fixture)
    f_fake = Fonte(titulo="Fonte Inventada", url="https://falsa.invalid/top10", tipo="web_verificada")

    blindadas = analisador.blindar_fontes([f_real, f_fake], urls_grounding, set())
    assert blindadas[0].tipo == "web_verificada"
    assert blindadas[0].url == "https://owasp.org/Top10/"
    assert blindadas[1].tipo == "verificacao_manual"
    assert blindadas[1].url is None


def test_aquisicao_usa_regra_de_blindagem_e_preserva_url_original(monkeypatch):
    url_orig = "https://www.pearson.com/livro-sommerville/"
    urls_grounding = {analisador._normalizar_url(url_orig): "Pearson"}

    monkeypatch.setattr(
        analisador,
        "_chamar_gemini_com_grounding",
        lambda prompt, usar_grounding=True: (
            json.dumps(
                {
                    "onde_adquirir": "Pearson Oficial",
                    "url_aquisicao": url_orig,
                    "justificativa_pedagogica": "Obra básica da disciplina.",
                }
            ),
            urls_grounding,
        ),
    )

    resp = analisador.gerar_solicitacao_aquisicao(
        SolicitacaoAquisicaoRequest(titulo_obra="Engenharia de Software")
    )
    assert resp.verificada is True
    assert resp.url_aquisicao == url_orig


def test_3_1_trecho_evidencia_em_notas_pptx_e_relatorios():
    trecho = "A01:2021 Broken Access Control lidera a lista OWASP."
    slides_pptx = [
        {
            "id": "s1",
            "decisao": "aprovado",
            "titulo": "OWASP",
            "topicos": ["A01"],
            "alteracoes": [
                {
                    "id": "a1",
                    "categoria": "desatualizado",
                    "o_que_muda": "A1 Injection",
                    "para_o_que_muda": "A01 Broken Access Control",
                    "motivo": "Atualizar ranking",
                    "verificada": True,
                    "referencias": [
                        {
                            "titulo": "OWASP Top 10",
                            "url": "https://owasp.org/Top10/",
                            "tipo": "web_verificada",
                            "trecho_evidencia": trecho,
                        }
                    ],
                }
            ],
        }
    ]
    raw = gerar_pptx_bytes(slides_pptx, incluir_slide_referencias=False)
    prs = Presentation(io.BytesIO(raw))
    notas = prs.slides[1].notes_slide.notes_text_frame.text
    assert f"| Trecho: {trecho}" in notas

    dados_rel = {"titulo": "Relatório — Lúmen", "tema": "pucpr", "slides": slides_pptx}
    md = gerar_relatorio_markdown(dados_rel)
    html = gerar_relatorio_html(dados_rel)
    assert f"Trecho usado como evidência: {trecho}" in md
    assert "Trecho usado como evidência:" in html
    assert trecho in html
