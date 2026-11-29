"""Testes unitários da frente do Arthur (Pessoa 1)."""

from __future__ import annotations

import io
from pathlib import Path

import docx
import pymupdf
import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from app.acessibilidade import auditar_deck, auditar_slide, calcular_score, razao_contraste
from app.extrator import (
    ImagemExtraida,
    SlideExtraido,
    extrair_plano_ensino,
    extrair_pdf_slides,
    extrair_pptx,
    extrair_slides,
)


def _criar_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(138, 21, 56)).save(buf, format="PNG")
    return buf.getvalue()


def _criar_pptx_teste(caminho: Path) -> Path:
    prs = Presentation()

    # Slide 1: título, bullets, fonte pequena 11pt, cor cinza clara, notas e imagem SEM alt-text
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Segurança Web (OWASP 2017)"
    tf = s1.placeholders[1].text_frame
    p1 = tf.paragraphs[0]
    r1 = p1.add_run()
    r1.text = "A1: Injection continua no topo."
    r1.font.size = Pt(11)
    r1.font.color.rgb = RGBColor(0xA8, 0xA8, 0xA8)

    p2 = tf.add_paragraph()
    p2.text = "A5: Broken Access Control."
    p2.font.size = Pt(18)

    s1.notes_slide.notes_text_frame.text = "Nota do professor sobre OWASP."

    img_stream = io.BytesIO(_criar_png_bytes())
    s1.shapes.add_picture(img_stream, Inches(5), Inches(2), width=Inches(2))

    # Slide 2: sem título + imagem COM alt-text + tabela
    s2 = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    tb = s2.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    tb.text_frame.paragraphs[0].text = "Apenas um texto solto sem título."

    img_stream2 = io.BytesIO(_criar_png_bytes())
    pic = s2.shapes.add_picture(img_stream2, Inches(1), Inches(3), width=Inches(1.5))
    pic._element.nvPicPr.cNvPr.set("descr", "Diagrama de arquitetura segura")

    table_shape = s2.shapes.add_table(2, 2, Inches(4), Inches(3), Inches(4), Inches(1.5))
    table_shape.table.cell(0, 0).text = "Norma"
    table_shape.table.cell(0, 1).text = "Ano"
    table_shape.table.cell(1, 0).text = "LGPD"
    table_shape.table.cell(1, 1).text = "2018"

    prs.save(str(caminho))
    return caminho


def _criar_pdf_teste(caminho: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=450)
    page.insert_text((50, 70), "LGPD e Proteção de Dados", fontsize=24, color=(0.1, 0.1, 0.1))
    page.insert_text((50, 130), "Sanções vigentes pela ANPD.", fontsize=12, color=(0.5, 0.5, 0.5))
    doc.save(str(caminho))
    doc.close()
    return caminho


def _criar_docx_plano(caminho: Path) -> Path:
    d = docx.Document()
    d.add_heading("Plano de Ensino — Engenharia de Software", level=1)
    d.add_paragraph("Unidade 1: Privacy by Design")
    tbl = d.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Unidade 2"
    tbl.cell(0, 1).text = "OWASP Top 10 atual"
    tbl.cell(1, 0).text = "Unidade 3"
    tbl.cell(1, 1).text = "Governança de IA e LLMs"
    d.save(str(caminho))
    return caminho


def test_extrair_pptx_completo(tmp_path: Path):
    pptx_path = _criar_pptx_teste(tmp_path / "aula.pptx")
    pasta_img = tmp_path / "imgs"

    slides = extrair_pptx(pptx_path, pasta_imagens=pasta_img)
    assert len(slides) == 2

    # Slide 1
    s1 = slides[0]
    assert s1.id == "s1"
    assert s1.tem_titulo is True
    assert s1.titulo == "Segurança Web (OWASP 2017)"
    assert any("Injection" in t for t in s1.topicos)
    assert s1.notas == "Nota do professor sobre OWASP."
    assert s1.menor_fonte_pt == 11.0
    assert any(p[:2] == ((0xA8, 0xA8, 0xA8), (255, 255, 255)) for p in s1.pares_cores)
    assert len(s1.imagens) == 1
    assert s1.imagens[0].alt == ""
    assert s1.imagens[0].caminho is not None and Path(s1.imagens[0].caminho).exists()

    # Slide 2
    s2 = slides[1]
    assert s2.tem_titulo is False
    assert len(s2.imagens) == 1
    assert s2.imagens[0].alt == "Diagrama de arquitetura segura"
    assert any("LGPD | 2018" in t for t in s2.topicos)

    # Conversão para o contrato Pydantic
    conteudo = s1.to_slide_conteudo()
    assert conteudo.titulo == "Segurança Web (OWASP 2017)"
    assert len(conteudo.imagens) == 1


def test_extrair_pdf_slides(tmp_path: Path):
    pdf_path = _criar_pdf_teste(tmp_path / "aula.pdf")
    pasta_img = tmp_path / "pdf_imgs"

    slides = extrair_pdf_slides(pdf_path, pasta_imagens=pasta_img)
    assert len(slides) == 1
    s1 = slides[0]
    assert s1.origem == "pdf"
    assert s1.tem_titulo is True
    assert "LGPD" in s1.titulo
    assert any("ANPD" in t for t in s1.topicos)
    assert s1.menor_fonte_pt == 12.0
    assert s1.pagina_imagem_caminho is not None and Path(s1.pagina_imagem_caminho).exists()


def test_extrair_slides_formato_invalido(tmp_path: Path):
    f = tmp_path / "arquivo.xlsx"
    f.write_text("dummy", encoding="utf-8")
    with pytest.raises(ValueError, match="não suportado"):
        extrair_slides(f)


def test_extrair_plano_ensino_docx_pdf_e_texto(tmp_path: Path):
    docx_path = _criar_docx_plano(tmp_path / "plano.docx")
    texto_docx = extrair_plano_ensino(caminho=docx_path)
    assert "Privacy by Design" in texto_docx
    assert "Governança de IA e LLMs" in texto_docx

    pdf_path = _criar_pdf_teste(tmp_path / "plano.pdf")
    texto_pdf = extrair_plano_ensino(caminho=pdf_path, texto_colado="Bibliografia extra: OWASP 2025")
    assert "LGPD" in texto_pdf
    assert "Bibliografia extra: OWASP 2025" in texto_pdf

    truncado = extrair_plano_ensino(texto_colado="A" * 500, max_chars=100)
    assert len(truncado) < 200
    assert "truncado" in truncado


def test_razao_contraste_wcag():
    assert razao_contraste((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0, rel=1e-2)
    assert razao_contraste((168, 168, 168), (255, 255, 255)) < 4.5


def test_auditar_slide_todos_alertas():
    slide_ruim = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="",
        topicos=[f"Tópico {i} com várias palavras extras para passar o limite" for i in range(9)],
        imagens=[ImagemExtraida(id="img1", alt="")],
        menor_fonte_pt=11.0,
        pares_cores=[((0xA8, 0xA8, 0xA8), (255, 255, 255))],
        total_palavras=95,
        tem_titulo=False,
    )
    alertas = auditar_slide(slide_ruim)
    tipos = {a.tipo: a.severidade for a in alertas}
    assert tipos == {
        "fonte_pequena": "alta",
        "contraste": "alta",
        "excesso_texto": "media",
        "sem_alt_text": "alta",
        "sem_titulo": "media",
    }

    slide_bom = SlideExtraido(
        id="s2",
        numero=2,
        origem="pptx",
        titulo="Título claro",
        topicos=["Ponto 1", "Ponto 2"],
        imagens=[ImagemExtraida(id="img2", alt="Gráfico explicativo")],
        menor_fonte_pt=20.0,
        pares_cores=[((20, 20, 20), (255, 255, 255))],
        total_palavras=12,
        tem_titulo=True,
    )
    assert auditar_slide(slide_bom) == []

    mapa, score = auditar_deck([slide_ruim, slide_bom])
    assert len(mapa["s1"]) == 5
    assert len(mapa["s2"]) == 0
    assert 40 <= score <= 60
    assert calcular_score([]) == 100


import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app import analisador
from app.schemas import AlteracaoSugerida, AnaliseResponse, Fonte


def test_blindagem_anti_alucinacao_bloqueia_url_inventada():
    urls_grounding = {
        "https://owasp.org/www-project-top-ten": "OWASP Top Ten",
    }
    urls_plano = {"https://www.pucpr.br/plano-exemplo"}

    fontes_mistas = [
        Fonte(titulo="OWASP Oficial", url="https://owasp.org/www-project-top-ten/", tipo="web_verificada"),
        Fonte(titulo="Link Inventado pela IA", url="https://site-falso-inventado.com/dados-2026", tipo="web_verificada"),
        Fonte(titulo="Link do Plano", url="https://www.pucpr.br/plano-exemplo", tipo="plano_ensino"),
    ]

    blindadas = analisador.blindar_fontes(
        fontes_mistas,
        urls_grounding,
        urls_plano,
        texto_plano="Link do Plano — https://www.pucpr.br/plano-exemplo",
    )
    assert blindadas[0].tipo == "web_verificada"
    assert blindadas[0].url == "https://owasp.org/www-project-top-ten/"

    # URL inventada deve ser removida e rebaixada para verificacao_manual
    assert blindadas[1].tipo == "verificacao_manual"
    assert blindadas[1].url is None
    assert "não confirmada" in blindadas[1].titulo

    assert blindadas[2].tipo == "plano_ensino"
    assert blindadas[2].url == "https://www.pucpr.br/plano-exemplo"

    # Alteração com apenas URL inventada deve ser marcada como verificada=False
    alt_falsa = AlteracaoSugerida(
        id="alt-1",
        categoria="desatualizado",
        o_que_muda="Dado antigo",
        para_o_que_muda="Dado novo",
        motivo="Atualização",
        referencias=[fontes_mistas[1]],
        verificada=True,
    )
    alts_blindadas = analisador.blindar_alteracoes([alt_falsa], urls_grounding, urls_plano)
    assert alts_blindadas[0].verificada is False
    assert alts_blindadas[0].referencias[0].url is None


def test_extrair_fontes_grounding_metadata():
    resp_fake = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=SimpleNamespace(
                    grounding_chunks=[
                        SimpleNamespace(
                            web=SimpleNamespace(uri="https://www.gov.br/anpd/pt-br/", title="ANPD Oficial")
                        ),
                        SimpleNamespace(web=None),
                    ]
                )
            )
        ]
    )
    mapa = analisador.extrair_fontes_grounding(resp_fake)
    assert mapa == {"https://gov.br/anpd/pt-br": "ANPD Oficial"}


def test_analisar_materiais_pipeline_completo_mockado(monkeypatch):
    resposta_lote = json.dumps(
        {
            "resumo_parcial": "Slide 1 com OWASP de 2017 e fonte pequena.",
            "slides": [
                {
                    "slide_id": "s1",
                    "status_analise": "ambos",
                    "titulo_sugerido": "OWASP Top 10 Atualizado",
                    "topicos_sugeridos": ["A01: Broken Access Control"],
                    "notas_sugeridas": "Atualizado com fonte oficial.",
                    "justificativa": "Substitui edição de 2017.",
                    "alteracoes": [
                        {
                            "id": "alt-s1-1",
                            "categoria": "desatualizado",
                            "o_que_muda": "OWASP 2017",
                            "para_o_que_muda": "OWASP atual",
                            "motivo": "Edição substituída.",
                            "referencias": [
                                {
                                    "titulo": "OWASP",
                                    "url": "https://owasp.org/www-project-top-ten",
                                    "tipo": "web_verificada",
                                },
                                {
                                    "titulo": "URL inventada",
                                    "url": "https://alucinacao.invalid/123",
                                    "tipo": "web_verificada",
                                },
                            ],
                            "verificada": True,
                        }
                    ],
                    "fontes": [
                        {
                            "titulo": "OWASP",
                            "url": "https://owasp.org/www-project-top-ten",
                            "tipo": "web_verificada",
                        }
                    ],
                    "alts_imagens": {"img-s1-1": "Diagrama OWASP"},
                }
            ],
        },
        ensure_ascii=False,
    )

    resposta_plano = json.dumps(
        {
            "itens": [
                {
                    "id": "plano-1",
                    "unidade": "Unidade 1",
                    "topico": "OWASP Top 10",
                    "status": "parcial",
                    "slides_relacionados": ["deck-1:s1"],
                    "observacao": "Desatualizado no slide 1.",
                    "slide_sugerido_id": None,
                },
                {
                    "id": "plano-2",
                    "unidade": "Unidade 2",
                    "topico": "Governança de IA",
                    "status": "ausente",
                    "slides_relacionados": [],
                    "observacao": "Não abordado.",
                    "slide_sugerido_id": None,
                },
            ],
            "novos_slides": [
                {
                    "unidade": "Unidade 2",
                    "topico": "Governança de IA",
                    "titulo": "Governança de IA e LLMs",
                    "topicos": ["OWASP LLM Top 10", "Anonimização de dados"],
                    "notas": "Cobre a Unidade 2.",
                    "justificativa": "Lacuna do Plano de Ensino.",
                    "referencias": [
                        {"titulo": "Plano — Unidade 2", "url": None, "tipo": "plano_ensino"}
                    ],
                }
            ],
        },
        ensure_ascii=False,
    )

    chamadas = {"n": 0}

    def fake_gemini(conteudo, *, usar_grounding=True):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            return resposta_lote, {"https://owasp.org/www-project-top-ten": "OWASP Oficial"}
        return resposta_plano, {}

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini)

    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="OWASP 2017",
        topicos=["A1 Injection"],
        imagens=[ImagemExtraida(id="img-s1-1", alt="")],
        menor_fonte_pt=11.0,
        pares_cores=[((0, 0, 0), (255, 255, 255))],
        total_palavras=5,
        tem_titulo=True,
    )

    resp = analisador.analisar_materiais(
        decks_entrada=[("deck-1", "aula.pptx", [slide])],
        plano_ensino="Unidade 1: OWASP Top 10\nUnidade 2: Governança de IA",
        sessao_id="teste-01",
    )

    assert isinstance(resp, AnaliseResponse)
    assert resp.tem_plano_ensino is True
    assert resp.cobertura_plano is not None
    assert resp.cobertura_plano.ausentes == 1
    assert resp.cobertura_plano.parciais == 1
    assert len(resp.decks[0].slides) == 2  # s1 + s-novo-1

    s1_out = resp.decks[0].slides[0]
    assert s1_out.status_analise == "ambos"
    assert s1_out.sugerido.imagens[0].alt == "Diagrama OWASP"
    # URL alucinada dentro da resposta mockada deve ter sido removida pela whitelist
    refs = s1_out.alteracoes[0].referencias
    assert refs[0].tipo == "web_verificada"
    assert refs[1].tipo == "verificacao_manual"
    assert refs[1].url is None

    s_novo = resp.decks[0].slides[1]
    assert s_novo.eh_novo is True
    assert s_novo.status_analise == "novo_slide"
    assert resp.cobertura_plano.itens[1].slide_sugerido_id == s_novo.id


from app.schemas import SolicitacaoAquisicaoRequest


def test_gerar_solicitacao_aquisicao_bloqueia_url_inventada(monkeypatch):
    def fake_gemini_aquisicao(conteudo, *, usar_grounding=True):
        return (
            json.dumps(
                {
                    "onde_adquirir": "Editora Oficial / Livraria Acadêmica",
                    "url_aquisicao": "https://loja-inventada.invalid/livro",
                    "justificativa_pedagogica": "Obra essencial para cobrir a Unidade 3 do Plano de Ensino sobre Governança de IA.",
                }
            ),
            {},  # grounding vazio -> URL inventada deve ser removida
        )

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini_aquisicao)

    req = SolicitacaoAquisicaoRequest(
        titulo_obra="Governança de IA na Prática",
        autor_ou_instituicao="Autor Exemplo",
        unidade_plano="Unidade 3",
    )
    resp = analisador.gerar_solicitacao_aquisicao(req)
    assert resp.url_aquisicao is None
    assert resp.verificada is False
    assert "não confirmada" in resp.onde_adquirir
    assert "SOLICITAÇÃO DE AQUISIÇÃO — BIBLIOTECA PUCPR" in resp.texto_pronto_copiar
    assert "pergamum-biblioteca.pucpr.br" in (analisador.gerar_url_busca_biblioteca(req.titulo_obra) or "")
