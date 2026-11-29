"""Testes automatizados das FASES A, B e C — correções finais de bugs, robustez e ajustes finos."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pptx import Presentation

from app import analisador
from app.extrator import SlideExtraido
from app.schemas import Fonte
from app.server import app

client = TestClient(app)


# --------------------------------------------------------------------------- A.1


def test_a1_pptx_slide_original_nao_leva_referencias_nem_alteracoes_nas_notas():
    r = client.post(
        "/api/exportar",
        json={
            "sessao_id": "s-a1",
            "deck_id": "deck-1",
            "nome_arquivo": "aula.pptx",
            "tema": "pucpr",
            "incluir_slide_referencias": True,
            "slides": [
                {
                    "id": "s1",
                    "decisao": "original",
                    "titulo": "Privacidade",
                    "topicos": ["Texto original mantido"],
                    "notas": "Nota original",
                    "alteracoes": [
                        {
                            "id": "a1",
                            "categoria": "desatualizado",
                            "o_que_muda": "Texto antigo",
                            "para_o_que_muda": "Texto novo LGPD",
                            "motivo": "Atualizar conforme LGPD",
                            "verificada": True,
                            "referencias": [
                                {
                                    "titulo": "Lei 13.709/2018",
                                    "url": "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm",
                                    "tipo": "web_verificada",
                                }
                            ],
                        }
                    ],
                }
            ],
        },
    )
    assert r.status_code == 200
    prs = Presentation(io.BytesIO(r.content))
    todos_textos = "\n".join(
        sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame
    )
    assert "Referências da Aula" not in todos_textos
    assert "Lei 13.709/2018" not in todos_textos

    notas_s1 = prs.slides[1].notes_slide.notes_text_frame.text
    assert "Alteração" not in notas_s1
    assert "Nota original" in notas_s1


def test_a1_relatorio_so_inclui_fontes_de_aprovados_no_indice_e_marca_nao_aplicada():
    payload = {
        "sessao_id": "s-a1-rel",
        "deck_id": "deck-1",
        "nome_arquivo": "aula.pptx",
        "tema": "pucpr",
        "score_acessibilidade_antes": 80,
        "slides": [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Slide Aprovado",
                "topicos": ["A"],
                "alteracoes": [
                    {
                        "id": "a1",
                        "categoria": "desatualizado",
                        "o_que_muda": "Old 1",
                        "para_o_que_muda": "New 1",
                        "motivo": "Atualizar 1",
                        "verificada": True,
                        "referencias": [
                            {
                                "titulo": "Fonte Aprovada Oficial",
                                "url": "https://owasp.org/Top10/",
                                "tipo": "web_verificada",
                            }
                        ],
                    }
                ],
            },
            {
                "id": "s2",
                "decisao": "original",
                "titulo": "Slide Original",
                "topicos": ["B"],
                "alteracoes": [
                    {
                        "id": "a2",
                        "categoria": "desatualizado",
                        "o_que_muda": "Old 2",
                        "para_o_que_muda": "New 2",
                        "motivo": "Atualizar 2",
                        "verificada": True,
                        "referencias": [
                            {
                                "titulo": "Fonte Nao Aplicada",
                                "url": "https://exemplo.org/nao-aplicada",
                                "tipo": "web_verificada",
                            }
                        ],
                    }
                ],
            },
        ],
    }

    r_md = client.post("/api/relatorio", json={**payload, "formato": "markdown"})
    assert r_md.status_code == 200
    md = r_md.text
    assert "Sugestão não aplicada (slide mantido original)" in md
    sec_indice_md = md.split("## Índice de referências", 1)[1].split("## Pendências", 1)[0]
    assert "Fonte Aprovada Oficial" in sec_indice_md
    assert "Fonte Nao Aplicada" not in sec_indice_md

    r_html = client.post("/api/relatorio", json={**payload, "formato": "html"})
    assert r_html.status_code == 200
    html = r_html.text
    assert "Sugestão não aplicada (slide mantido original)" in html
    sec_indice_html = html.split("<h2>Índice de referências</h2>", 1)[1].split("<h2>Pendências", 1)[0]
    assert "Fonte Aprovada Oficial" in sec_indice_html
    assert "Fonte Nao Aplicada" not in sec_indice_html


# --------------------------------------------------------------------------- A.2


def test_a2_obra_inventada_com_palavras_do_plano_rebaixada_para_verificacao_manual():
    plano = (
        "Disciplina: Engenharia de Software\n"
        "Unidade 1: Requisitos de Software e Fundamentos\n\n"
        "Bibliografia Básica:\n"
        "- SOMMERVILLE, Ian. Engenharia de Software. 10. ed. Pearson, 2019.\n"
    )
    fontes = [
        Fonte(titulo="Fundamentos de Engenharia de Software", url=None, tipo="plano_ensino"),
        Fonte(titulo="Requisitos de Software Avançados", url=None, tipo="plano_ensino"),
        Fonte(titulo="SOMMERVILLE, Ian. Engenharia de Software", url=None, tipo="plano_ensino"),
        Fonte(titulo="Engenharia de Software (Sommerville)", url=None, tipo="plano_ensino"),
    ]

    blindadas = analisador.blindar_fontes(fontes, {}, set(), texto_plano=plano)
    assert blindadas[0].tipo == "verificacao_manual"
    assert blindadas[1].tipo == "verificacao_manual"
    assert blindadas[2].tipo == "plano_ensino"
    assert blindadas[3].tipo == "plano_ensino"


# --------------------------------------------------------------------------- B.1


def test_b1_timeout_runtime_error_no_segundo_lote_preserva_primeiro_lote(monkeypatch):
    slides_10 = [
        SlideExtraido(
            id=f"s{i}",
            numero=i,
            origem="pptx",
            titulo=f"Slide {i}",
            topicos=[f"Conteúdo do slide {i}"],
            notas="",
            imagens=[],
            menor_fonte_pt=24.0,
            pares_cores=[],
            total_palavras=5,
            tem_titulo=True,
        )
        for i in range(1, 11)
    ]

    chamadas = {"n": 0}

    def _fake_chamar(prompt, *, usar_grounding=True):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            payload = {
                "resumo_parcial": "Lote 1 analisado.",
                "slides": [
                    {
                        "slide_id": f"s{i}",
                        "status_analise": "ok",
                        "titulo_sugerido": f"Slide {i} OK",
                        "topicos_sugeridos": [f"Conteúdo revisado {i}"],
                        "notas_sugeridas": "",
                        "justificativa": "Revisado no lote 1.",
                        "alteracoes": [],
                        "fontes": [],
                        "alts_imagens": {},
                    }
                    for i in range(1, 9)
                ],
            }
            return json.dumps(payload), {}
        raise RuntimeError("Timeout de 90s na chamada ao Gemini")

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", _fake_chamar)

    deck = analisador.analisar_deck(
        deck_id="deck-1",
        nome_arquivo="aula10.pptx",
        slides_extraidos=slides_10,
        plano_ensino=None,
        usar_grounding=False,
    )
    assert len(deck.slides) == 10
    for i in range(8):
        assert deck.slides[i].justificativa == "Revisado no lote 1."
    for i in range(8, 10):
        assert (
            deck.slides[i].justificativa
            == "A IA não respondeu a tempo para este lote; revise este slide manualmente."
        )


# --------------------------------------------------------------------------- C.1


def test_c1_blindar_fontes_preserva_url_original_com_www_e_barra_final():
    url_original = "https://www.owasp.org/Top10/"
    urls_grounding = {analisador._normalizar_url(url_original): "OWASP"}
    fontes = [Fonte(titulo="OWASP Top 10", url=url_original, tipo="web_verificada")]

    blindadas = analisador.blindar_fontes(fontes, urls_grounding, set())
    assert blindadas[0].tipo == "web_verificada"
    assert blindadas[0].url == url_original
