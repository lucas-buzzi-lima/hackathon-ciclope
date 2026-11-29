"""Testes automatizados da FASE 3 (itens 3.1 a 3.7 — melhorias pequenas)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import acessibilidade, ia, relatorio, server
from app.extrator import SlideExtraido
from app.schemas import AlertaAcessibilidade

client = TestClient(server.app)


def test_3_1_relatorio_alertas_tema_e_escape_markdown():
    r = client.post(
        "/api/relatorio",
        json={
            "sessao_id": "s-31",
            "deck_id": "deck-1",
            "nome_arquivo": "aula.pptx",
            "formato": "markdown",
            "tema": "alto_contraste",
            "score_acessibilidade_antes": 62,
            "cobertura_plano": {
                "percentual_cobertura": 50,
                "total_itens": 1,
                "cobertos": 0,
                "parciais": 1,
                "ausentes": 0,
                "itens": [
                    {
                        "id": "c1",
                        "unidade": "TE1",
                        "topico": "Requisitos | RFs\ne RNFs",
                        "status": "parcial",
                        "slides_relacionados": ["deck-1:s1"],
                        "observacao": "Falta detalhar | exemplos\npráticos",
                    }
                ],
            },
            "slides": [
                {
                    "id": "s1",
                    "decisao": "aprovado",
                    "titulo": "Slide 1",
                    "topicos": ["A"],
                    "alertas_acessibilidade": [
                        {"tipo": "fonte_pequena", "severidade": "alta", "mensagem": "Menor fonte: 11pt"}
                    ],
                }
            ],
        },
    )
    assert r.status_code == 200
    md = r.text
    assert "`alto_contraste`" in md
    assert "Slide 1: Menor fonte: 11pt" in md
    assert r"Requisitos \| RFs e RNFs" in md
    assert r"Falta detalhar \| exemplos práticos" in md


def test_3_2_ia_config_preserva_rotulo_com_http_options(monkeypatch):
    monkeypatch.setattr(ia, "rotulos", lambda: {ia.ROTULO: "teste+pucpr.br"})
    cfg = ia.config(temperature=0.2)
    assert cfg.labels[ia.ROTULO] == "teste+pucpr.br"
    assert cfg.http_options is not None and cfg.http_options.timeout == 90_000


def test_3_4_dividir_slide_considera_tem_imagem():
    # 4 itens moderados que cabem sem imagem, mas transbordam quando tem_imagem=True (caixa mais estreita)
    itens = [
        "Tópico 1: análise detalhada de requisitos funcionais e critérios de aceitação no projeto.",
        "Tópico 2: levantamento de requisitos não funcionais de desempenho, segurança e usabilidade.",
        "Tópico 3: validação contínua com stakeholders usando protótipos de baixa fidelidade.",
        "Tópico 4: priorização de backlog orientada a valor de negócio e risco técnico.",
    ]
    r = client.post(
        "/api/slides/dividir",
        json={"titulo": "Requisitos", "topicos": itens, "notas": "", "tem_imagem": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["usou_ia"] is False
    assert body["parte_1"]["titulo"] == "Requisitos (1/2)"
    assert body["parte_2"]["titulo"] == "Requisitos (2/2)"
    assert len(body["parte_1"]["topicos"]) == 2
    assert len(body["parte_2"]["topicos"]) == 2


def test_3_6_contraste_wcag_3_para_texto_grande_e_4_5_para_normal():
    # Cinza médio (#767676 é ~4.54:1; #888888 sobre branco é ~3.54:1 -> passa em texto grande >=18pt, falha em 12pt!)
    cor_media = (136, 136, 136)
    branco = (255, 255, 255)
    razao = acessibilidade.razao_contraste(cor_media, branco)
    assert 3.0 < razao < 4.5

    slide_grande = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Título Grande",
        topicos=["Texto grande"],
        menor_fonte_pt=24.0,
        pares_cores=[(cor_media, branco, 24.0, False)],
        total_palavras=4,
        tem_titulo=True,
    )
    alertas_grande = acessibilidade.auditar_slide(slide_grande)
    assert not any(a.tipo == "contraste" for a in alertas_grande)

    slide_normal = SlideExtraido(
        id="s2",
        numero=2,
        origem="pptx",
        titulo="Texto Normal",
        topicos=["Texto 12pt"],
        menor_fonte_pt=12.0,
        pares_cores=[(cor_media, branco, 12.0, False)],
        total_palavras=4,
        tem_titulo=True,
    )
    alertas_normal = acessibilidade.auditar_slide(slide_normal)
    assert any(a.tipo == "contraste" and "4.5:1" in a.mensagem for a in alertas_normal)


def test_3_7_lucide_versao_fixa_no_html():
    html = Path("public/index.html").read_text(encoding="utf-8")
    assert "lucide@latest" not in html
    assert "unpkg.com/lucide@0." in html
