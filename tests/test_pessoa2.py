"""Testes de integração da API, geração de PPTX acessível e Relatório de Curadoria."""

from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation

from app import analisador
from app.schemas import AnaliseResponse, RelatorioRequest, SlideExportacao, SolicitacaoAquisicaoResponse
from app.server import app

client = TestClient(app)


def test_exemplo_e_temas_api():
    resp_ex = client.get("/api/exemplo")
    assert resp_ex.status_code == 200
    dados = AnaliseResponse.model_validate(resp_ex.json())
    assert dados.sessao_id == "demo-pucpr-2026"
    assert len(dados.decks) == 1
    assert len(dados.decks[0].slides) == 5

    resp_temas = client.get("/api/temas")
    assert resp_temas.status_code == 200
    temas = resp_temas.json()
    assert len(temas["temas"]) == 3


def test_exportar_pptx_tres_temas():
    exemplo = AnaliseResponse.model_validate_json(
        Path("exemplos/resposta_exemplo.json").read_text(encoding="utf-8")
    )
    deck = exemplo.decks[0]
    slides_export = []
    for i, s in enumerate(deck.slides):
        slides_export.append(
            SlideExportacao(
                id=s.id,
                decisao="descartado" if i == len(deck.slides) - 1 else "aprovado",
                titulo=s.sugerido.titulo,
                topicos=s.sugerido.topicos,
                notas=s.sugerido.notas,
                alteracoes=s.alteracoes,
                fontes=s.fontes,
            ).model_dump()
        )

    for tema in ("pucpr", "moderno_claro", "alto_contraste"):
        resp = client.post(
            "/api/exportar",
            json={
                "sessao_id": exemplo.sessao_id,
                "deck_id": deck.deck_id,
                "nome_arquivo": deck.nome_arquivo,
                "tema": tema,
                "slides": slides_export,
            },
        )
        assert resp.status_code == 200
        assert "application/vnd.openxmlformats-officedocument.presentationml.presentation" in resp.headers["content-type"]

        prs = Presentation(io.BytesIO(resp.content))
        # Capa + 4 slides aprovados + 1 slide final de Referências da Aula (1 descartado ficou de fora)
        assert len(prs.slides) == 6

        # Verifica que há fontes legíveis (>= 18pt) nos títulos e tópicos de conteúdo
        tamanhos = []
        for slide in list(prs.slides)[1:]:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for p in shape.text_frame.paragraphs:
                        if p.text.strip() and p.font.size is not None:
                            tamanhos.append(p.font.size.pt)
        assert max(tamanhos) >= 24.0
        assert min(tamanhos) >= 11.0


def test_exportar_relatorio_html_e_markdown():
    exemplo = AnaliseResponse.model_validate_json(
        Path("exemplos/resposta_exemplo.json").read_text(encoding="utf-8")
    )
    deck = exemplo.decks[0]
    slides_export = [
        SlideExportacao(
            id=s.id,
            decisao="aprovado",
            titulo=s.sugerido.titulo,
            topicos=s.sugerido.topicos,
            notas=s.sugerido.notas,
            alteracoes=s.alteracoes,
            fontes=s.fontes,
        )
        for s in deck.slides
    ]
    aquisicao = SolicitacaoAquisicaoResponse(
        titulo_obra="Governança de IA na Prática",
        onde_adquirir="Editora Oficial",
        url_aquisicao=None,
        justificativa_pedagogica="Cobre a Unidade 3 do Plano de Ensino.",
        verificada=False,
        texto_pronto_copiar="SOLICITAÇÃO DE AQUISIÇÃO — Governança de IA na Prática",
    )

    for formato in ("markdown", "html"):
        req = RelatorioRequest(
            sessao_id=exemplo.sessao_id,
            deck_id=deck.deck_id,
            nome_arquivo=deck.nome_arquivo,
            formato=formato,
            score_acessibilidade_antes=deck.score_acessibilidade_antes,
            cobertura_plano=exemplo.cobertura_plano,
            slides=slides_export,
            solicitacoes_aquisicao=[aquisicao],
        )
        resp = client.post("/api/relatorio", json=req.model_dump())
        assert resp.status_code == 200
        corpo = resp.text
        assert "Matriz de Cobertura" in corpo
        assert "OWASP" in corpo


def test_rota_biblioteca_solicitar_aquisicao(monkeypatch):
    def fake_gemini(conteudo, *, usar_grounding=True):
        return (
            json.dumps(
                {
                    "onde_adquirir": "Editora Universitária",
                    "url_aquisicao": "https://editora.oficial.br/livro",
                    "justificativa_pedagogica": "Necessário para a Unidade 3.",
                }
            ),
            {"https://editora.oficial.br/livro": "Editora Oficial"},
        )

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini)

    resp = client.post(
        "/api/biblioteca/solicitar-aquisicao",
        json={
            "titulo_obra": "Engenharia de Software Moderna",
            "autor_ou_instituicao": "Marco Tulio Valente",
            "unidade_plano": "Unidade 1",
        },
    )
    assert resp.status_code == 200
    dados = resp.json()
    assert dados["verificada"] is True
    assert dados["url_aquisicao"] == "https://editora.oficial.br/livro"


def test_status_sistema_e_upload_imagem():
    resp = client.get("/api/status-sistema")
    assert resp.status_code == 200
    dados = resp.json()
    assert len(dados["modulos"]) >= 6

    # Upload de imagem customizada para slide
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (60, 60), color=(139, 30, 63)).save(buf, format="PNG")
    buf.seek(0)

    resp_up = client.post(
        "/api/upload-imagem",
        data={"sessao_id": "teste-img", "slide_id": "s1", "alt_text": "Gráfico atualizado"},
        files={"imagem": ("grafico.png", buf.getvalue(), "image/png")},
    )
    assert resp_up.status_code == 200
    up_json = resp_up.json()
    assert up_json["ilustracao_url"].startswith("/saida/sessoes/teste-img/custom_s1_")
    assert up_json["ilustracao_alt"] == "Gráfico atualizado"


def test_preservar_design_original_pptx(tmp_path: Path):
    from app.gerador_pptx import atualizar_pptx_preservando_design_bytes

    prs_orig = Presentation()
    s1 = prs_orig.slides.add_slide(prs_orig.slide_layouts[1])
    s1.shapes.title.text = "Título Antigo"
    s1.placeholders[1].text_frame.paragraphs[0].text = "Tópico antigo 2019"
    s2 = prs_orig.slides.add_slide(prs_orig.slide_layouts[1])
    s2.shapes.title.text = "Slide para remover"
    caminho = tmp_path / "original.pptx"
    prs_orig.save(str(caminho))

    pptx_bytes = atualizar_pptx_preservando_design_bytes(
        caminho,
        [
            {
                "id": "s1",
                "decisao": "aprovado",
                "titulo": "Título Atualizado 2026",
                "topicos": ["Tópico novo com fonte real"],
                "notas": "Nota preservada",
                "referencias": [{"titulo": "ANPD Oficial", "url": "https://www.gov.br/anpd/pt-br"}],
            },
            {
                "id": "s2",
                "decisao": "descartado",
                "titulo": "Slide para remover",
                "topicos": [],
            },
            {
                "id": "s-novo-1",
                "decisao": "aprovado",
                "novo_slide": True,
                "titulo": "Novo Slide do Plano",
                "topicos": ["Governança de IA"],
            },
        ],
    )

    prs_out = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs_out.slides) == 2  # s1 atualizado + s-novo-1 (s2 removido)
    assert prs_out.slides[0].shapes.title.text == "Título Atualizado 2026"
    assert "ANPD Oficial" in prs_out.slides[0].notes_slide.notes_text_frame.text
    assert prs_out.slides[1].shapes.title.text == "Novo Slide do Plano"
