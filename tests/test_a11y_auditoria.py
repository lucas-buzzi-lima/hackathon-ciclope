"""Testes de extração (Passo 1) e auditoria por nível WCAG 2.2 (Passo 2)."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from app.acessibilidade import auditar_deck, auditar_slide, calcular_nivel_atingido, razao_contraste
from app.extrator import ImagemExtraida, SlideExtraido, extrair_pdf_slides, extrair_pptx
from app.niveis_wcag import CRITERIOS_WCAG


def _png_bytes(cor: tuple[int, int, int] = (40, 80, 120), largura: int = 400, altura: int = 300) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (largura, altura), cor).save(buf, format="PNG")
    return buf.getvalue()


# --------------------------------------------------------------------------- Passo 1: Extração


def test_extracao_pptx_justificado_entrelinha_espaco_e_chars_linha(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    tb = slide.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(10.0), Inches(4.0))
    tf = tb.text_frame

    # Parágrafo 1: justificado, entrelinha múltipla 1.2, espaço após 18pt em fonte 20pt (56 chars < cap 64)
    p1 = tf.paragraphs[0]
    p1.alignment = PP_ALIGN.JUSTIFY
    p1.line_spacing = 1.2
    p1.space_after = Pt(18)
    r1 = p1.add_run()
    r1.text = "Texto justificado para teste de acessibilidade WCAG AAA."
    r1.font.size = Pt(20)

    # Parágrafo 2: entrelinha em pontos (Pt(30) em fonte 20pt => múltiplo 1.5)
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.LEFT
    p2.line_spacing = Pt(30)
    r2 = p2.add_run()
    r2.text = "Segundo parágrafo com entrelinha em pontos."
    r2.font.size = Pt(20)

    arq = tmp_path / "sintetico_tipografia.pptx"
    prs.save(str(arq))

    slides = extrair_pptx(arq)
    assert len(slides) == 1
    s = slides[0]

    assert s.tem_texto_justificado is True
    assert 1.2 in s.entrelinhas
    assert 1.5 in s.entrelinhas
    # space_after = 18pt, altura da linha = 20 * 1.2 = 24pt => fator 0.75
    assert s.espacos_paragrafo == [0.75]
    # min(len(texto)=56, capacidade=64) == 56
    assert s.max_chars_linha_estimado == 56


def test_extracao_pptx_paragrafo_curto_em_caixa_larga_e_ignora_titulo(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[1])

    # Título longo (deve ser ignorado no max_chars_linha_estimado)
    slide.shapes.title.text = "A" * 95
    slide.shapes.title.text_frame.paragraphs[0].font.size = Pt(14)

    # Caixa larga (12 in, 14pt -> capacidade > 100), mas parágrafo curto de 30 chars
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(2.0), Inches(12.0), Inches(3.0))
    p = tb.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = "Texto curto com trinta caract."
    assert len(r.text) == 30
    r.font.size = Pt(14)

    arq = tmp_path / "sintetico_curto.pptx"
    prs.save(str(arq))

    slides = extrair_pptx(arq)
    assert len(slides) == 1
    assert slides[0].max_chars_linha_estimado is not None
    assert slides[0].max_chars_linha_estimado <= 30


def test_extracao_pptx_url_crua_e_hyperlink(tmp_path: Path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8.0), Inches(3.0))
    tf = tb.text_frame

    p1 = tf.paragraphs[0]
    r1 = p1.add_run()
    r1.text = "Veja a documentação em https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html."
    r1.font.size = Pt(18)

    p2 = tf.add_paragraph()
    r2 = p2.add_run()
    r2.text = "clique aqui"
    r2.font.size = Pt(18)
    r2.hyperlink.address = "https://www.pucpr.br/biblioteca"

    arq = tmp_path / "sintetico_links.pptx"
    prs.save(str(arq))

    slides = extrair_pptx(arq)
    assert len(slides) == 1
    s = slides[0]

    assert s.tem_texto_justificado is False
    assert "https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html" in s.urls_cruas
    assert ("clique aqui", "https://www.pucpr.br/biblioteca") in s.links


def test_extracao_pptx_possivel_imagem_de_texto(tmp_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(10.0)
    prs.slide_height = Inches(7.5)

    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    s1.shapes.add_picture(io.BytesIO(_png_bytes()), Inches(1.0), Inches(1.0), width=Inches(8.0), height=Inches(5.0))

    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    s2.shapes.add_picture(io.BytesIO(_png_bytes()), Inches(1.0), Inches(1.0), width=Inches(8.0), height=Inches(5.0))
    tb = s2.shapes.add_textbox(Inches(0.5), Inches(0.2), Inches(6.0), Inches(0.6))
    tb.text_frame.paragraphs[0].text = "Título explicativo do diagrama"

    arq = tmp_path / "sintetico_img_texto.pptx"
    prs.save(str(arq))

    slides = extrair_pptx(arq)
    assert len(slides) == 2
    assert slides[0].possivel_imagem_de_texto is True
    assert slides[1].possivel_imagem_de_texto is False


def test_extracao_pdf_possivel_imagem_de_texto(tmp_path: Path):
    doc = pymupdf.open()

    p1 = doc.new_page(width=800, height=600)
    p1.insert_image(pymupdf.Rect(40, 40, 760, 540), stream=_png_bytes())
    p1.insert_text((50, 30), "Slide 1", fontsize=18)

    p2 = doc.new_page(width=800, height=600)
    p2.insert_image(pymupdf.Rect(40, 40, 760, 540), stream=_png_bytes())
    p2.insert_text(
        (50, 30),
        "Este slide possui texto real suficiente para não ser classificado como imagem de texto escaneada na página",
        fontsize=14,
    )

    arq = tmp_path / "sintetico_img_texto.pdf"
    doc.save(str(arq))
    doc.close()

    slides = extrair_pdf_slides(arq)
    assert len(slides) == 2
    assert slides[0].possivel_imagem_de_texto is True
    assert slides[1].possivel_imagem_de_texto is False


# --------------------------------------------------------------------------- Passo 2: Auditoria por nível


def test_slide_contraste_5_e_entrelinha_1_2_passa_aa_reprova_aaa():
    # Cinza #707070 sobre branco tem contraste ~5.0:1 (passa AA >= 4.5, reprova AAA < 7.0)
    cor_5 = (112, 112, 112)
    branco = (255, 255, 255)
    assert 4.8 <= razao_contraste(cor_5, branco) <= 5.2

    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Modelagem Relacional",
        topicos=["Chave primária identifica tuplas.", "Chave estrangeira liga tabelas."],
        menor_fonte_pt=24.0,
        pares_cores=[(cor_5, branco, 16.0, False)],
        total_palavras=10,
        tem_titulo=True,
        entrelinhas=[1.2],
    )

    alertas_aa = auditar_slide(slide, perfil="AA")
    assert not any(a.criterio in {"1.4.3", "1.4.6", "1.4.8"} for a in alertas_aa)

    alertas_aaa = auditar_slide(slide, perfil="AAA")
    criterios_aaa = {a.criterio for a in alertas_aaa}
    assert "1.4.6" in criterios_aaa
    assert "1.4.8" in criterios_aaa
    assert calcular_nivel_atingido([slide]) == "AA"


def test_slide_url_crua_reprova_no_nivel_a_e_gera_2_4_9_no_aaa():
    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Referências",
        topicos=["Veja https://www.pucpr.br/graduacao"],
        menor_fonte_pt=24.0,
        pares_cores=[((0, 0, 0), (255, 255, 255), 24.0, False)],
        total_palavras=5,
        tem_titulo=True,
        urls_cruas=["https://www.pucpr.br/graduacao"],
    )

    alertas_a = auditar_slide(slide, perfil="A")
    assert any(a.tipo == "link_nao_descritivo" and a.criterio == "2.4.4" and a.nivel == "A" for a in alertas_a)
    assert calcular_nivel_atingido([slide]) == "nenhum"

    alertas_aaa = auditar_slide(slide, perfil="AAA")
    criterios = {a.criterio for a in alertas_aaa if a.tipo == "link_nao_descritivo"}
    assert criterios == {"2.4.4", "2.4.9"}


def test_nivel_a_contraste_informativo_nao_reprova_nivel_a():
    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Contraste baixo",
        topicos=["Texto claro"],
        menor_fonte_pt=20.0,
        pares_cores=[((180, 180, 180), (255, 255, 255), 16.0, False)],
        total_palavras=4,
        tem_titulo=True,
    )

    alertas_a = auditar_slide(slide, perfil="A")
    contraste_a = [a for a in alertas_a if a.tipo == "contraste"]
    assert len(contraste_a) == 1
    assert contraste_a[0].severidade == "baixa"
    assert "recomendado (exigido a partir do AA" in contraste_a[0].mensagem
    assert calcular_nivel_atingido([slide]) == "A"


def test_titulo_duplicado_ignora_sufixos_parte_e_continuacao():
    s1 = SlideExtraido(id="s1", numero=1, origem="pptx", titulo="Normalização (1/2)", tem_titulo=True)
    s2 = SlideExtraido(id="s2", numero=2, origem="pptx", titulo="Normalização (2/2)", tem_titulo=True)
    s3 = SlideExtraido(id="s3", numero=3, origem="pptx", titulo="Normalização (continuação)", tem_titulo=True)
    s4 = SlideExtraido(id="s4", numero=4, origem="pptx", titulo="Índices", tem_titulo=True)
    s5 = SlideExtraido(id="s5", numero=5, origem="pptx", titulo="Índices", tem_titulo=True)

    # s1, s2, s3 normalizam para o mesmo título -> 2.4.6 no AA? Wait: o prompt diz
    # "titulo_duplicado -> 2.4.6 (AA), calculado no auditar_deck, ignorando sufixos '(1/2)' e '(continuação)'"
    mapa_ok, _ = auditar_deck([s4, s5], perfil="AA")
    assert any(a.tipo == "titulo_duplicado" and a.criterio == "2.4.6" for a in mapa_ok["s4"])
    assert any(a.tipo == "titulo_duplicado" and a.criterio == "2.4.6" for a in mapa_ok["s5"])

    # No nível A não cobra 2.4.6
    mapa_a, _ = auditar_deck([s4, s5], perfil="A")
    assert not any(a.tipo == "titulo_duplicado" for a in mapa_a["s4"])

    # Slides com sufixo (1/2)/(2/2)/(continuação) são ignorados (não disparam titulo_duplicado)
    mapa_suf, _ = auditar_deck([s1, s2, s3], perfil="AA")
    assert not any(a.tipo == "titulo_duplicado" for a in mapa_suf["s1"])
    assert not any(a.tipo == "titulo_duplicado" for a in mapa_suf["s2"])
    assert not any(a.tipo == "titulo_duplicado" for a in mapa_suf["s3"])


def test_imagem_de_texto_eh_manual_e_nao_reprova_nivel():
    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Diagrama",
        topicos=[],
        menor_fonte_pt=24.0,
        pares_cores=[((0, 0, 0), (255, 255, 255), 24.0, False)],
        total_palavras=1,
        tem_titulo=True,
        possivel_imagem_de_texto=True,
    )

    alertas_aa = auditar_slide(slide, perfil="AA")
    img_aa = [a for a in alertas_aa if a.tipo == "imagem_de_texto"]
    assert len(img_aa) == 1
    assert img_aa[0].criterio == "1.4.5"
    assert img_aa[0].verificacao == "manual"

    alertas_aaa = auditar_slide(slide, perfil="AAA")
    img_aaa = [a for a in alertas_aaa if a.tipo == "imagem_de_texto"]
    assert len(img_aaa) == 1
    assert img_aaa[0].criterio == "1.4.9"
    assert img_aaa[0].verificacao == "manual"

    assert calcular_nivel_atingido([slide]) == "AAA"


def test_integridade_todos_criterios_automaticos_tem_regra():
    """Garante que TODO critério com verificacao='automatica' em CRITERIOS_WCAG
    gera ao menos um alerta na auditoria para um slide/deck sintético."""
    automaticos = [c for c in CRITERIOS_WCAG.values() if c.verificacao == "automatica"]
    assert automaticos, "Deve existir ao menos um critério automático"

    criterios_emitidos: set[str] = set()

    # Slide com falhas A + AA + AAA
    s_a_aaa = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="",
        topicos=["Texto"],
        imagens=[ImagemExtraida(id="i1", alt="")],
        menor_fonte_pt=12.0,
        pares_cores=[((130, 130, 130), (255, 255, 255), 14.0, False)],
        total_palavras=1,
        tem_titulo=False,
        entrelinhas=[1.1],
        espacos_paragrafo=[0.5],
        tem_texto_justificado=True,
        max_chars_linha_estimado=95,
        urls_cruas=["https://exemplo.org"],
        links=[("clique aqui", "https://exemplo.org")],
    )
    s_dup_1 = SlideExtraido(id="s2", numero=2, origem="pptx", titulo="Mesmo Título", tem_titulo=True)
    s_dup_2 = SlideExtraido(id="s3", numero=3, origem="pptx", titulo="Mesmo Título", tem_titulo=True)

    for nivel in ("A", "AA", "AAA"):
        mapa, _ = auditar_deck([s_a_aaa, s_dup_1, s_dup_2], perfil=nivel)
        for alertas in mapa.values():
            for a in alertas:
                if a.criterio:
                    criterios_emitidos.add(a.criterio)

    faltando = [c.id for c in automaticos if c.id not in criterios_emitidos]
    assert faltando == [], f"Critérios marcados como automatica sem regra: {faltando}"


# --------------------------------------------------------------------------- Passo 3: Integração no analisador


def test_analisar_materiais_mockado_preenche_nivel_atingido_e_criterios(monkeypatch):
    import json
    from app import analisador

    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Modelagem Relacional",
        topicos=["Chave primária identifica tuplas.", "Chave estrangeira liga tabelas."],
        menor_fonte_pt=24.0,
        pares_cores=[((112, 112, 112), (255, 255, 255), 16.0, False)],
        total_palavras=10,
        tem_titulo=True,
        entrelinhas=[1.2],
    )

    resposta_fake = json.dumps(
        {
            "resumo_parcial": "Revisão concluída com foco em acessibilidade AAA.",
            "slides": [
                {
                    "slide_id": "s1",
                    "status_analise": "acessibilidade",
                    "titulo_sugerido": "Modelagem Relacional",
                    "topicos_sugeridos": ["Chave primária identifica registros.", "Chave estrangeira relaciona tabelas."],
                    "notas_sugeridas": "Explicar chaves com exemplo prático.",
                    "justificativa": "Ajuste de contraste e entrelinha para AAA.",
                    "alteracoes": [],
                    "fontes": [],
                    "alts_imagens": {},
                }
            ],
        },
        ensure_ascii=False,
    )

    monkeypatch.setattr(
        analisador,
        "_chamar_gemini_com_grounding",
        lambda prompt, usar_grounding=True: (resposta_fake, {}),
    )

    resp = analisador.analisar_materiais(
        decks_entrada=[("deck-1", "aula.pptx", [slide])],
        plano_ensino=None,
        sessao_id="teste-p3",
        usar_grounding=False,
        nivel_wcag="AAA",
    )

    assert len(resp.decks) == 1
    deck = resp.decks[0]
    assert deck.nivel_wcag_alvo == "AAA"
    assert deck.nivel_atingido == "AA"
    criterios = {a.criterio for a in deck.slides[0].alertas_acessibilidade}
    assert "1.4.6" in criterios
    assert "1.4.8" in criterios
    assert deck.slides[0].status_analise == "acessibilidade"


# --------------------------------------------------------------------------- Passo 6: IA por nível e blindagem WCAG


def test_url_wcag_inventada_pela_ia_eh_descartada_e_referencia_vem_da_tabela(monkeypatch):
    import json
    from app import analisador

    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Segurança em APIs",
        topicos=["Uso de framework REST e LGPD."],
        menor_fonte_pt=24.0,
        pares_cores=[((112, 112, 112), (255, 255, 255), 16.0, False)],
        total_palavras=8,
        tem_titulo=True,
        entrelinhas=[1.2],
    )

    url_inventada = "https://www.w3.org/WAI/WCAG22/Understanding/criterio-inventado-fake.html"
    prompt_capturado: list[str] = []

    resposta_fake = json.dumps(
        {
            "resumo_parcial": "Ajustes AAA aplicados.",
            "slides": [
                {
                    "slide_id": "s1",
                    "status_analise": "acessibilidade",
                    "titulo_sugerido": "Segurança em APIs (Application Programming Interfaces)",
                    "topicos_sugeridos": [
                        "Uso de framework REST e Lei Geral de Proteção de Dados (LGPD)."
                    ],
                    "notas_sugeridas": "Glossário: REST — estilo arquitetural.\nResumo em linguagem simples: Proteja interfaces de dados.",
                    "justificativa": "Contraste aprimorado (1.4.6) e sigla por extenso.",
                    "alteracoes": [
                        {
                            "id": "alt-s1-1",
                            "categoria": "acessibilidade",
                            "o_que_muda": "Texto cinza 5:1",
                            "para_o_que_muda": "Texto escuro 7:1 (1.4.6)",
                            "motivo": "Atender contraste aprimorado 1.4.6 no nível AAA.",
                            "referencias": [
                                {
                                    "titulo": "WCAG Inventado",
                                    "url": url_inventada,
                                    "tipo": "web_verificada",
                                }
                            ],
                            "verificada": True,
                        }
                    ],
                    "fontes": [],
                    "alts_imagens": {},
                    "termos_estrangeiros": ["framework", "REST"],
                }
            ],
        },
        ensure_ascii=False,
    )

    def fake_gemini(prompt, usar_grounding=True):
        prompt_capturado.append(str(prompt))
        return resposta_fake, {}

    monkeypatch.setattr(analisador, "_chamar_gemini_com_grounding", fake_gemini)

    resp = analisador.analisar_materiais(
        decks_entrada=[("deck-1", "apis.pptx", [slide])],
        plano_ensino=None,
        sessao_id="teste-p6-mock",
        usar_grounding=False,
        nivel_wcag="AAA",
    )

    # Prompt AAA contém regras obrigatórias
    assert prompt_capturado
    assert "Glossário:" in prompt_capturado[0]
    assert "Resumo em linguagem simples:" in prompt_capturado[0]
    assert "termos_estrangeiros" in prompt_capturado[0]

    s1 = resp.decks[0].slides[0]
    assert s1.sugerido.termos_estrangeiros == ["framework", "REST"]

    refs_alt = s1.alteracoes[0].referencias
    urls_refs = [r.url for r in refs_alt if r.url]
    # URL inventada pela IA foi descartada (nunca aparece em url)
    assert url_inventada not in urls_refs
    assert any(r.tipo == "verificacao_manual" and r.url is None for r in refs_alt)
    # Referência oficial de CRITERIOS_WCAG["1.4.6"] foi injetada deterministicamente pelo Python
    assert CRITERIOS_WCAG["1.4.6"].url in urls_refs
    assert any(
        r.titulo == f"WCAG 2.2 — 1.4.6 {CRITERIOS_WCAG['1.4.6'].nome_pt}"
        and r.tipo == "web_verificada"
        for r in refs_alt
    )


# --------------------------------------------------------------------------- Revisão: 4 correções de conformidade e referência


def test_revisao_1_layout_padrao_sem_espacamento_explicito_reprova_aaa_passa_aa(tmp_path: Path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Título de 40pt"
    slide.shapes.title.text_frame.paragraphs[0].font.size = Pt(40)

    corpo = slide.placeholders[1].text_frame
    p1 = corpo.paragraphs[0]
    p1.text = "Primeiro parágrafo com espaçamento padrão do PowerPoint."
    p1.font.size = Pt(28)
    p2 = corpo.add_paragraph()
    p2.text = "Segundo parágrafo com espaçamento padrão do PowerPoint."
    p2.font.size = Pt(28)

    arq = tmp_path / "padrao_simples.pptx"
    prs.save(str(arq))

    slides = extrair_pptx(arq)
    assert len(slides) == 1
    s = slides[0]
    assert s.entrelinhas == [1.0, 1.0]
    assert s.espacos_paragrafo == [0.0]  # 2 parágrafos, ignora o último

    alertas_aa = auditar_slide(s, perfil="AA")
    assert not any(a.criterio == "1.4.8" for a in alertas_aa)

    alertas_aaa = auditar_slide(s, perfil="AAA")
    alertas_148 = [a for a in alertas_aaa if a.criterio == "1.4.8"]
    assert len(alertas_148) >= 1
    assert any("valor não definido no slide; considerado espaçamento simples (1,0)" in a.mensagem for a in alertas_148)
    assert calcular_nivel_atingido([s]) == "AA"


def test_revisao_2_deck_criado_do_zero_tem_nivel_atingido_none(monkeypatch):
    import json
    from app import analisador

    resposta_fake = json.dumps(
        {
            "titulo_apresentacao": "Modelagem Relacional",
            "resumo_geral": "Deck novo criado.",
            "slides": [
                {
                    "titulo": "Introdução",
                    "topicos": ["Conceito de tabela", "Chave primária"],
                    "notas": "Explicar modelo relacional.",
                    "referencias": [],
                    "termos_estrangeiros": [],
                }
            ],
        },
        ensure_ascii=False,
    )
    monkeypatch.setattr(
        analisador,
        "_chamar_gemini_com_grounding",
        lambda prompt, usar_grounding=True: (resposta_fake, {}),
    )

    resp = analisador.gerar_apresentacao_do_plano(
        tema_aula="Modelagem Relacional",
        plano_ensino="Unidade 1: Modelagem Relacional.",
        usar_grounding=False,
        nivel_wcag="AAA",
    )
    assert resp.decks[0].nivel_wcag_alvo == "AAA"
    assert resp.decks[0].nivel_atingido is None


def test_revisao_3_alertas_por_nivel_preenchido_para_a_aa_aaa(monkeypatch):
    import json
    from app import analisador

    # Cinza #707070 sobre branco (~5.0:1): passa AA (>= 4.5), falha AAA (< 7.0)
    slide = SlideExtraido(
        id="s1",
        numero=1,
        origem="pptx",
        titulo="Contraste 5:1",
        topicos=["Texto de exemplo"],
        menor_fonte_pt=24.0,
        pares_cores=[((112, 112, 112), (255, 255, 255), 16.0, False)],
        total_palavras=5,
        tem_titulo=True,
    )
    resposta_fake = json.dumps(
        {
            "resumo_parcial": "OK",
            "slides": [
                {
                    "slide_id": "s1",
                    "status_analise": "ok",
                    "titulo_sugerido": "Contraste 5:1",
                    "topicos_sugeridos": ["Texto de exemplo"],
                    "notas_sugeridas": "",
                    "justificativa": "OK",
                    "alteracoes": [],
                    "fontes": [],
                    "alts_imagens": {},
                }
            ],
        },
        ensure_ascii=False,
    )
    monkeypatch.setattr(
        analisador,
        "_chamar_gemini_com_grounding",
        lambda prompt, usar_grounding=True: (resposta_fake, {}),
    )

    resp = analisador.analisar_materiais(
        decks_entrada=[("deck-1", "aula.pptx", [slide])],
        plano_ensino=None,
        usar_grounding=False,
        nivel_wcag="AA",
    )
    por_nivel = resp.decks[0].slides[0].alertas_por_nivel
    assert set(por_nivel.keys()) == {"A", "AA", "AAA"}
    assert any(a.criterio == "1.4.6" for a in por_nivel["AAA"])
    assert not any(a.tipo == "contraste" for a in por_nivel["AA"])


def test_revisao_4_alteracao_sem_citacao_com_multiplos_criterios_nao_anexa_wcag():
    from app.analisador import _anexar_referencias_wcag_deterministicas
    from app.schemas import AlertaAcessibilidade, AlteracaoSugerida

    alertas = [
        AlertaAcessibilidade(
            tipo="sem_alt_text", severidade="alta", mensagem="Imagem sem alt", criterio="1.1.1", nivel="A"
        ),
        AlertaAcessibilidade(
            tipo="contraste", severidade="alta", mensagem="Contraste baixo", criterio="1.4.3", nivel="AA"
        ),
    ]
    alt = AlteracaoSugerida(
        id="alt-1",
        categoria="acessibilidade",
        o_que_muda="Texto antigo",
        para_o_que_muda="Texto novo mais legível",
        motivo="Melhorar legibilidade geral do slide.",
        referencias=[],
        verificada=True,
    )

    resultado = _anexar_referencias_wcag_deterministicas([alt], alertas)
    assert len(resultado) == 1
    assert resultado[0].referencias == []



