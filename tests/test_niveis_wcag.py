"""Testes do Passo 0 — contrato de níveis WCAG 2.2 (A / AA / AAA) e rota /api/niveis-wcag."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.niveis_wcag import (
    CRITERIOS_WCAG,
    NIVEIS,
    NIVEL_PADRAO,
    PERFIS,
    criterios_ate,
    obter_perfil,
)
from app.schemas import (
    AlertaAcessibilidade,
    DeckAnalise,
    DividirSlideRequest,
    ExportarMultiplosRequest,
    ExportarRequest,
    RelatorioRequest,
    SlideConteudo,
    SlideExportacao,
)
from app.server import app

client = TestClient(app)


def test_perfis_valores_a_aa_aaa():
    assert NIVEIS == ("A", "AA", "AAA")
    assert NIVEL_PADRAO == "AA"
    assert set(PERFIS.keys()) == {"A", "AA", "AAA"}

    p_a = obter_perfil("A")
    assert p_a.contraste_normal is None
    assert p_a.contraste_grande is None
    assert p_a.contraste_nao_texto is None
    assert (p_a.fonte_min_corpo_pt, p_a.fonte_min_titulo_pt) == (18, 28)
    assert (p_a.max_palavras, p_a.max_topicos) == (80, 7)
    assert p_a.permite_justificado is True
    assert p_a.permite_imagem_de_texto is True
    assert p_a.marcar_idioma_partes is False

    p_aa = obter_perfil("AA")
    assert p_aa.contraste_normal == 4.5
    assert p_aa.contraste_grande == 3.0
    assert p_aa.contraste_nao_texto == 3.0
    assert (p_aa.fonte_min_corpo_pt, p_aa.fonte_min_titulo_pt) == (20, 30)
    assert (p_aa.max_palavras, p_aa.max_topicos) == (70, 6)
    assert p_aa.permite_justificado is True
    assert p_aa.permite_imagem_de_texto is False
    assert p_aa.marcar_idioma_partes is True

    p_aaa = obter_perfil("AAA")
    assert p_aaa.contraste_normal == 7.0
    assert p_aaa.contraste_grande == 4.5
    assert p_aaa.contraste_nao_texto == 3.0
    assert (p_aaa.fonte_min_corpo_pt, p_aaa.fonte_min_titulo_pt) == (24, 32)
    assert p_aaa.entrelinha_min == 1.5
    assert p_aaa.espaco_paragrafo_fator == 1.5
    assert p_aaa.max_chars_linha == 80
    assert (p_aaa.max_palavras, p_aaa.max_topicos) == (50, 5)
    assert p_aaa.permite_justificado is False
    assert p_aaa.exige_siglas_por_extenso is True
    assert p_aaa.exige_glossario is True
    assert p_aaa.exige_resumo_linguagem_simples is True
    assert p_aaa.marcar_idioma_partes is True
    assert p_aaa.permite_imagem_de_texto is False


def test_obter_perfil_none_e_invalido():
    assert obter_perfil(None).nivel == "AA"
    assert obter_perfil("aa").nivel == "AA"
    assert obter_perfil(" aaa ").nivel == "AAA"

    with pytest.raises(ValueError):
        obter_perfil("AAAA")
    with pytest.raises(ValueError):
        obter_perfil("")
    with pytest.raises(ValueError):
        obter_perfil("B")


def test_criterios_ate_cumulativo():
    assert len(CRITERIOS_WCAG) == 23

    ids_a = {c.id for c in criterios_ate("A")}
    ids_aa = {c.id for c in criterios_ate("AA")}
    ids_aaa = {c.id for c in criterios_ate("AAA")}

    assert ids_a < ids_aa < ids_aaa
    assert ids_aaa == set(CRITERIOS_WCAG.keys())
    assert "1.1.1" in ids_a
    assert "1.4.3" not in ids_a and "1.4.3" in ids_aa
    assert "1.4.6" not in ids_aa and "1.4.6" in ids_aaa
    assert "1.4.8" in ids_aaa and "3.1.4" in ids_aaa


def test_rota_niveis_wcag_contrastes_temas():
    resp = client.get("/api/niveis-wcag")
    assert resp.status_code == 200
    data = resp.json()

    assert data["niveis"] == ["A", "AA", "AAA"]
    assert data["nivel_padrao"] == "AA"
    assert set(data["perfis"].keys()) == {"A", "AA", "AAA"}
    assert len(data["criterios"]) == 23
    assert set(data["temas"].keys()) == {"academico_pucpr", "moderno_claro", "alto_contraste"}

    # Rodapé cinza (110,110,120) sobre fundo claro: passa no AA, reprova no AAA
    for tema_id in ("academico_pucpr", "moderno_claro"):
        rodape = data["temas"][tema_id]["pares"]["rodape_fundo"]
        assert rodape["passa"]["A"] is True
        assert rodape["passa"]["AA"] is True
        assert rodape["passa"]["AAA"] is False
        assert data["temas"][tema_id]["passa_por_nivel"]["AAA"] is False

    # Destaque do moderno_claro (~4.1:1): reprova no AA para texto normal
    destaque_mc = data["temas"]["moderno_claro"]["pares"]["destaque_card"]
    assert destaque_mc["razao"] < 4.5
    assert destaque_mc["passa"]["A"] is True
    assert destaque_mc["passa"]["AA"] is False
    assert destaque_mc["passa"]["AAA"] is False
    assert data["temas"]["moderno_claro"]["passa_por_nivel"]["AA"] is False

    # Alto contraste passa em todos os níveis
    assert data["temas"]["alto_contraste"]["passa_por_nivel"] == {"A": True, "AA": True, "AAA": True}


def test_nivel_wcag_invalido_retorna_400_nas_rotas_analise():
    r1 = client.post(
        "/api/analisar",
        files={"decks": ("aula.pptx", b"dummy", "application/octet-stream")},
        data={"nivel_wcag": "INVALIDO"},
    )
    assert r1.status_code == 400

    r2 = client.post(
        "/api/analisar/iniciar",
        files={"decks": ("aula.pptx", b"dummy", "application/octet-stream")},
        data={"nivel_wcag": "B"},
    )
    assert r2.status_code == 400

    r3 = client.post(
        "/api/gerar-apresentacao",
        data={"tema_aula": "Aula 1", "plano_texto": "Ementa", "nivel_wcag": "AAAA"},
    )
    assert r3.status_code == 400

    r4 = client.post(
        "/api/gerar-apresentacao/iniciar",
        data={"tema_aula": "Aula 1", "plano_texto": "Ementa", "nivel_wcag": "X"},
    )
    assert r4.status_code == 400


def test_schemas_exportacao_e_novos_campos_wcag():
    slide_exp = SlideExportacao(
        id="s1",
        decisao="aprovado",
        titulo="Introdução",
        topicos=["Tópico 1"],
        termos_estrangeiros=["framework", "pipeline"],
    )
    assert slide_exp.termos_estrangeiros == ["framework", "pipeline"]

    exp = ExportarRequest(
        sessao_id="s1",
        deck_id="d1",
        nome_arquivo="aula.pptx",
        nivel_wcag="AAA",
        slides=[slide_exp],
    )
    assert exp.nivel_wcag == "AAA"

    exp_mult = ExportarMultiplosRequest(
        sessao_id="s1",
        nivel_wcag="A",
        decks=[{"deck_id": "d1", "nome_arquivo": "aula.pptx", "slides": [slide_exp]}],
    )
    assert exp_mult.nivel_wcag == "A"

    rel = RelatorioRequest(
        sessao_id="s1",
        deck_id="d1",
        nome_arquivo="aula.pptx",
        score_acessibilidade_antes=80,
        nivel_wcag="AAA",
        slides=[slide_exp],
    )
    assert rel.nivel_wcag == "AAA"

    div = DividirSlideRequest(titulo="Slide", topicos=["a", "b"], nivel_wcag="AAA")
    assert div.nivel_wcag == "AAA"

    alerta = AlertaAcessibilidade(
        tipo="entrelinha",
        severidade="media",
        mensagem="Entrelinha abaixo de 1.5",
        criterio="1.4.8",
        nivel="AAA",
        verificacao="automatica",
    )
    assert alerta.criterio == "1.4.8"
    assert alerta.nivel == "AAA"

    conteudo = SlideConteudo(titulo="T", termos_estrangeiros=["deploy"])
    assert conteudo.termos_estrangeiros == ["deploy"]

    deck = DeckAnalise(
        deck_id="d1",
        nome_arquivo="a.pptx",
        resumo_geral="ok",
        score_acessibilidade_antes=90,
        nivel_wcag_alvo="AAA",
        nivel_atingido="AA",
        slides=[],
    )
    assert deck.nivel_wcag_alvo == "AAA"
    assert deck.nivel_atingido == "AA"

    with pytest.raises(ValidationError):
        ExportarRequest(
            sessao_id="s1",
            deck_id="d1",
            nome_arquivo="aula.pptx",
            nivel_wcag="INVALIDO",  # type: ignore[arg-type]
            slides=[slide_exp],
        )
