"""Testes de acessibilidade na geração de PPTX e relatórios (Dev A)."""

from __future__ import annotations

from io import BytesIO

from pptx import Presentation
from pptx.oxml.ns import qn

from app.gerador_pptx import gerar_pptx_bytes, verificar_colisoes_slide


def _tem_placeholder_titulo_xml(slide) -> bool:
    """Verifica no XML do slide se existe um shape com <p:ph type='title'/>."""
    for sp in slide._element.findall(".//" + qn("p:sp")):
        ph = sp.find(".//" + qn("p:ph"))
        if ph is not None and ph.get("type") == "title":
            return True
    return False


def test_a11_todos_os_slides_tem_placeholder_titulo_real():
    """Capa, slides de conteúdo, continuações e referências devem ter <p:ph type='title'/>."""
    slides = [
        {
            "id": "s1",
            "titulo": "Introdução à Segurança da Informação",
            "topicos": ["Confidencialidade", "Integridade", "Disponibilidade"],
            "referencias": [
                {
                    "titulo": "NIST SP 800-53 Rev. 5",
                    "url": "https://csrc.nist.gov/publications/detail/sp/800-53/rev-5/final",
                    "tipo": "web_verificada",
                }
            ],
        },
        {
            "id": "s2",
            "titulo": "Tópico Denso que Gera Continuação",
            "topicos": [
                f"Item detalhado número {i} com explicação suficientemente longa para forçar divisão automática em dois slides acessíveis."
                for i in range(1, 10)
            ],
        },
    ]

    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Aula 04 — Segurança e Privacidade",
        nome_materia="Segurança da Informação",
        nome_professor="Ana Paula",
        incluir_slide_referencias=True,
    )

    prs = Presentation(BytesIO(pptx_bytes))
    # Esperado: 1 capa + 1 conteúdo + >=2 continuações + 1 referências >= 5 slides
    assert len(prs.slides) >= 5

    titulos_encontrados: list[str] = []
    for idx, slide in enumerate(prs.slides, start=1):
        assert slide.shapes.title is not None, f"Slide {idx} sem slide.shapes.title"
        assert _tem_placeholder_titulo_xml(slide), f"Slide {idx} sem <p:ph type='title'/> no XML"
        texto_titulo = slide.shapes.title.text.strip()
        assert texto_titulo, f"Slide {idx} com placeholder de título vazio"
        titulos_encontrados.append(texto_titulo)

        # Garante que posicionar o placeholder de título não causou sobreposições
        avisos_colisao = verificar_colisoes_slide(slide, prs.slide_width / 914400.0, prs.slide_height / 914400.0)
        assert not avisos_colisao, f"Slide {idx} teve colisão: {avisos_colisao}"

    assert "Aula 04 — Segurança e Privacidade" in titulos_encontrados[0]
    assert any("(1/" in t for t in titulos_encontrados), f"Continuação (1/N) não encontrada em {titulos_encontrados}"
    assert any("(2/" in t for t in titulos_encontrados), f"Continuação (2/N) não encontrada em {titulos_encontrados}"
    assert any("Referências da Aula" in t for t in titulos_encontrados)


def _eh_decorativo_xml(shape) -> bool:
    """Verifica se a forma possui extensão OOXML adec:decorative val='1'."""
    ext_uri = "{C183D7F6-B498-43B3-948B-1728B52AA6E4}"
    dec_tag = "{http://schemas.microsoft.com/office/drawing/2017/decorative}decorative"
    for ext in shape._element.findall(".//" + qn("a:ext")):
        if ext.get("uri") == ext_uri:
            dec = ext.find(dec_tag)
            if dec is not None and dec.get("val") == "1":
                return True
    return False


def test_a12_listas_reais_com_buchar_sem_bullet_digitado():
    """Tópicos de corpo devem usar <a:buChar> real no XML e não '• ' digitado no texto."""
    slides = [
        {
            "id": "s1",
            "titulo": "Boas Práticas de Autenticação",
            "topicos": [
                "• Autenticação multifator (MFA)",
                "  • Uso de chaves FIDO2 / Passkeys",
                "Gestão de segredos em cofre seguro",
            ],
        }
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Segurança",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))
    slide_conteudo = prs.slides[1]

    paragrafos_corpo = []
    for sh in slide_conteudo.shapes:
        if sh == slide_conteudo.shapes.title or not sh.has_text_frame:
            continue
        txt = sh.text_frame.text.strip()
        if not txt or txt.startswith("Slide "):
            continue
        paragrafos_corpo.extend(sh.text_frame.paragraphs)

    assert len(paragrafos_corpo) == 3
    chars_encontrados = []
    for p in paragrafos_corpo:
        assert not p.text.lstrip().startswith(("•", "◦")), f"Bullet digitado no texto: {p.text!r}"
        p_pr = p._p.find(qn("a:pPr"))
        assert p_pr is not None, "Parágrafo sem <a:pPr>"
        bu_char = p_pr.find(qn("a:buChar"))
        assert bu_char is not None, f"Parágrafo sem <a:buChar>: {p.text!r}"
        chars_encontrados.append(bu_char.get("char"))

    assert chars_encontrados == ["•", "◦", "•"]


def test_a12_formas_decorativas_marcadas_no_xml():
    """Barras, filetes, linhas e cards devem ser marcados como decorativos; textos e título não."""
    slides = [
        {
            "id": "s1",
            "titulo": "Conteúdo Principal",
            "topicos": ["Item A", "Item B"],
        }
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Capa do Curso",
        nome_materia="Engenharia de Software",
        nome_professor="Carlos",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))

    # Capa: faixa lateral, filete e linha divisória são decorativos (>= 3 formas)
    capa = prs.slides[0]
    decorativos_capa = [sh for sh in capa.shapes if _eh_decorativo_xml(sh)]
    assert len(decorativos_capa) >= 3
    assert not _eh_decorativo_xml(capa.shapes.title)

    # Slide de conteúdo: barra superior, linha abaixo do título e card são decorativos (>= 3 formas)
    conteudo = prs.slides[1]
    decorativos_conteudo = [sh for sh in conteudo.shapes if _eh_decorativo_xml(sh)]
    assert len(decorativos_conteudo) >= 3
    assert not _eh_decorativo_xml(conteudo.shapes.title)
    for sh in conteudo.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            assert not _eh_decorativo_xml(sh), f"Forma com texto não deve ser decorativa: {sh.text_frame.text!r}"


def _criar_png_teste() -> bytes:
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (120, 80), (30, 90, 160)).save(buf, format="PNG")
    return buf.getvalue()


def test_a13_ordem_leitura_sptree():
    """No spTree, elementos não-decorativos devem seguir: título -> corpo -> imagem -> rodapé."""
    slides = [
        {
            "id": "s1",
            "titulo": "Arquitetura em Camadas",
            "topicos": ["Camada de apresentação", "Camada de domínio", "Camada de persistência"],
            "imagem_bytes": _criar_png_teste(),
            "alt_text": "Diagrama das camadas",
        }
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Arquitetura",
        nome_materia="Engenharia de Software",
        nome_professor="Ana",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))
    slide = prs.slides[1]

    ordem_tipos: list[str] = []
    for sh in slide.shapes:
        if _eh_decorativo_xml(sh):
            continue
        if sh == slide.shapes.title:
            ordem_tipos.append("titulo")
        elif sh.has_text_frame and sh.text_frame.text.strip().startswith("Slide "):
            ordem_tipos.append("rodape")
        elif sh.has_text_frame and sh.text_frame.text.strip():
            ordem_tipos.append("corpo")
        elif sh.shape_type == 13:  # PICTURE
            ordem_tipos.append("imagem")

    assert ordem_tipos[0] == "titulo"
    assert ordem_tipos[1] == "corpo"
    assert "imagem" in ordem_tipos[2:-1]
    assert ordem_tipos[-1] == "rodape"


def test_a13_lang_pt_br_e_core_properties():
    """Todos os runs devem ter lang='pt-BR' e core_properties deve estar preenchido."""
    slides = [
        {
            "id": "s1",
            "titulo": "Privacidade e LGPD",
            "topicos": ["Consentimento explícito", "Minimização de dados"],
            "notas": "Explicar os princípios da Lei 13.709/2018.",
        }
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="moderno_claro",
        titulo_apresentacao="Aula LGPD",
        nome_materia="Direito Digital",
        nome_professor="Prof. Helena",
        incluir_slide_referencias=False,
    )
    prs = Presentation(BytesIO(pptx_bytes))

    assert prs.core_properties.title == "Aula LGPD"
    assert prs.core_properties.subject == "Direito Digital"
    assert prs.core_properties.author == "Prof. Helena"
    assert prs.core_properties.language == "pt-BR"

    total_runs = 0
    for idx, sl in enumerate(prs.slides, start=1):
        for sh in sl.shapes:
            if not sh.has_text_frame:
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    total_runs += 1
                    r_pr = r._r.find(qn("a:rPr"))
                    assert r_pr is not None and r_pr.get("lang") == "pt-BR", (
                        f"Slide {idx} run sem lang='pt-BR': {r.text!r}"
                    )
    assert total_runs > 0


def test_a13_referencias_hyperlink_descritivo_e_sem_transicoes():
    """Referências devem ser hyperlinks com texto descritivo e sem transições/animações."""
    url_nist = "https://csrc.nist.gov/publications/detail/sp/800-53/rev-5/final"
    slides = [
        {
            "id": "s1",
            "titulo": "Controles de Segurança",
            "topicos": ["Gestão de acesso", "Auditoria contínua"],
            "referencias": [
                {
                    "titulo": "NIST SP 800-53 Rev. 5",
                    "url": url_nist,
                    "tipo": "web_verificada",
                }
            ],
        }
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Controles",
        incluir_slide_referencias=True,
    )
    prs = Presentation(BytesIO(pptx_bytes))

    # Nenhuma transição ou animação automática em nenhum slide
    for idx, sl in enumerate(prs.slides, start=1):
        assert sl._element.find(qn("p:transition")) is None, f"Slide {idx} contém transição automática"
        assert sl._element.find(qn("p:timing")) is None, f"Slide {idx} contém animação/timing automático"

    slide_refs = prs.slides[-1]
    assert "Referências da Aula" in slide_refs.shapes.title.text

    hyperlinks_encontrados = []
    for sh in slide_refs.shapes:
        if sh == slide_refs.shapes.title or not sh.has_text_frame:
            continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if r.hyperlink and r.hyperlink.address:
                    hyperlinks_encontrados.append((r.text, r.hyperlink.address))

    assert hyperlinks_encontrados, "Nenhum hyperlink encontrado no slide de referências"
    texto_link, endereco = hyperlinks_encontrados[0]
    assert endereco == url_nist
    assert texto_link == "NIST SP 800-53 Rev. 5"
    assert "https://" not in texto_link


def test_a21_ajustar_cor_para_contraste_preserva_matiz():
    """ajustar_cor_para_contraste deve atingir o alvo preservando o matiz em HSL."""
    import colorsys

    from app.acessibilidade import razao_contraste
    from app.cores_acessiveis import ajustar_cor_para_contraste

    azul_claro = (2, 132, 199)  # destaque original do Moderno Claro (~4.0:1 no branco)
    fundo_claro = (248, 250, 252)

    cor_aa = ajustar_cor_para_contraste(azul_claro, fundo_claro, 4.5)
    cor_aaa = ajustar_cor_para_contraste(azul_claro, fundo_claro, 7.0)

    assert razao_contraste(cor_aa, fundo_claro) >= 4.5
    assert razao_contraste(cor_aaa, fundo_claro) >= 7.0

    h_orig = colorsys.rgb_to_hls(*(c / 255.0 for c in azul_claro))[0]
    h_aa = colorsys.rgb_to_hls(*(c / 255.0 for c in cor_aa))[0]
    h_aaa = colorsys.rgb_to_hls(*(c / 255.0 for c in cor_aaa))[0]
    assert abs(h_orig - h_aa) < 0.02
    assert abs(h_orig - h_aaa) < 0.02

    # Fundo escuro: deve clarear mantendo o matiz
    azul_escuro = (20, 60, 120)
    fundo_escuro = (0, 0, 0)
    cor_clara = ajustar_cor_para_contraste(azul_escuro, fundo_escuro, 7.0)
    assert razao_contraste(cor_clara, fundo_escuro) >= 7.0
    h_esc = colorsys.rgb_to_hls(*(c / 255.0 for c in azul_escuro))[0]
    h_clara = colorsys.rgb_to_hls(*(c / 255.0 for c in cor_clara))[0]
    assert abs(h_esc - h_clara) < 0.02


def test_a21_matriz_3_temas_x_3_niveis_valida_todos_os_pares():
    """Matriz 3 temas x 3 níveis (A, AA, AAA) deve atender todos os pares de contraste do perfil."""
    from app.acessibilidade import razao_contraste
    from app.cores_acessiveis import obter_perfil_wcag
    from app.temas import TEMAS, cor_card_tema, obter_tema

    for tema_id in TEMAS:
        for nivel in ("A", "AA", "AAA"):
            perfil = obter_perfil_wcag(nivel)
            tema = obter_tema(tema_id, nivel=nivel)
            card_bg = cor_card_tema(tema)

            assert razao_contraste(tema.cor_titulo, tema.cor_fundo) >= perfil.contraste_grande, (
                f"{tema_id}/{nivel}: título vs fundo abaixo de {perfil.contraste_grande}"
            )
            assert razao_contraste(tema.cor_texto, card_bg) >= perfil.contraste_normal, (
                f"{tema_id}/{nivel}: texto vs card abaixo de {perfil.contraste_normal}"
            )
            assert razao_contraste(tema.cor_texto, tema.cor_fundo) >= perfil.contraste_normal, (
                f"{tema_id}/{nivel}: texto vs fundo abaixo de {perfil.contraste_normal}"
            )
            assert razao_contraste(tema.cor_destaque, card_bg) >= perfil.contraste_normal, (
                f"{tema_id}/{nivel}: destaque vs card abaixo de {perfil.contraste_normal}"
            )
            assert razao_contraste(tema.cor_destaque, tema.cor_fundo) >= perfil.contraste_normal, (
                f"{tema_id}/{nivel}: destaque vs fundo abaixo de {perfil.contraste_normal}"
            )
            assert razao_contraste(tema.cor_rodape, tema.cor_fundo) >= perfil.contraste_normal, (
                f"{tema_id}/{nivel}: rodapé vs fundo abaixo de {perfil.contraste_normal}"
            )
            assert tema.tamanho_titulo >= perfil.fonte_titulo_min_pt
            assert tema.tamanho_corpo >= perfil.fonte_corpo_min_pt
            assert tema.tamanho_rodape >= perfil.fonte_rodape_min_pt


def test_a22_geracao_por_nivel_aaa_divide_topicos_alinha_esquerda_e_limita_80_chars():
    """No AAA: divide a partir do limite de 5 tópicos, aplica entrelinha >=1.5, esquerda e <=80 chars."""
    from pptx.enum.text import PP_ALIGN

    from app.verificador_layout import _largura_media_char_in, dividir_topicos_equilibrado

    # 6 tópicos curtos cabem em altura, mas excedem o limite de 5 tópicos do AAA
    topicos = [f"Tópico curto {i}" for i in range(1, 7)]
    blocos_aaa, _ = dividir_topicos_equilibrado(topicos, 10.0, 4.5, 22, nivel_wcag="AAA")
    assert len(blocos_aaa) == 2
    assert all(len(b) <= 5 for b in blocos_aaa)

    # No A (limite 7), os mesmos 6 tópicos ficam em 1 slide
    blocos_a, _ = dividir_topicos_equilibrado(topicos, 10.0, 4.5, 22, nivel_wcag="A")
    assert len(blocos_a) == 1

    # Gera PPTX real no nível AAA e valida propriedades dos parágrafos e largura da caixa
    pptx_bytes = gerar_pptx_bytes(
        [{"id": "s1", "titulo": "Conceitos Fundamentais", "topicos": topicos}],
        tema_id="moderno_claro",
        titulo_apresentacao="Aula AAA",
        incluir_slide_referencias=False,
        nivel_wcag="AAA",
    )
    prs = Presentation(BytesIO(pptx_bytes))
    # Capa + 2 slides (divididos pelo limite de 5 tópicos no AAA)
    assert len(prs.slides) >= 3

    slide_c = prs.slides[1]
    for sh in slide_c.shapes:
        if sh == slide_c.shapes.title or not sh.has_text_frame:
            continue
        txt = sh.text_frame.text.strip()
        if not txt or txt.startswith("Slide "):
            continue
        p0 = sh.text_frame.paragraphs[0]
        assert p0.alignment == PP_ALIGN.LEFT
        assert p0.line_spacing >= 1.5
        assert p0.font.size.pt >= 20
        largura_in = sh.width / 914400.0
        chars_por_linha = largura_in / _largura_media_char_in(int(p0.font.size.pt))
        assert chars_por_linha <= 80.5, f"Largura excedeu 80 chars/linha: {chars_por_linha:.1f}"


def test_a23_aaa_cria_slides_divisores_e_secoes_nativas_pptx():
    """No nível AAA, gera slides divisores de seção e registra <p14:sectionLst> no presentation.xml."""
    slides = [
        {"id": "s1", "secao": "Unidade 1 — Fundamentos", "titulo": "Conceitos", "topicos": ["A", "B"]},
        {"id": "s2", "secao": "Unidade 2 — Prática", "titulo": "Aplicação", "topicos": ["C", "D"]},
    ]
    pptx_bytes = gerar_pptx_bytes(
        slides,
        tema_id="academico_pucpr",
        titulo_apresentacao="Curso Completo",
        incluir_slide_referencias=False,
        nivel_wcag="AAA",
    )
    prs = Presentation(BytesIO(pptx_bytes))

    # Capa + Divisor U1 + Slide 1 + Divisor U2 + Slide 2 = 5 slides
    assert len(prs.slides) == 5
    titulos = [sl.shapes.title.text for sl in prs.slides]
    assert "Unidade 1 — Fundamentos" in titulos
    assert "Unidade 2 — Prática" in titulos

    # Verifica seções nativas <p14:section> no presentation.xml
    p14_ns = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
    secoes = prs._element.findall(f".//{p14_ns}section")
    nomes_secoes = [s.get("name") for s in secoes]
    assert nomes_secoes == ["Abertura", "Unidade 1 — Fundamentos", "Unidade 2 — Prática"]


def test_a23_manter_design_original_corrigir_cores_automaticamente(tmp_path):
    """Modo Manter design original com corrigir_cores=True corrige texto de baixo contraste."""
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    from app.acessibilidade import razao_contraste
    from app.gerador_pptx import atualizar_pptx_preservando_design_bytes

    # Cria PPTX original com fundo branco e texto cinza claríssimo (baixo contraste ~1.3:1)
    prs_orig = Presentation()
    sl = prs_orig.slides.add_slide(prs_orig.slide_layouts[1])
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb = RGBColor(255, 255, 255)
    sl.shapes.title.text = "Título Original"
    sl.shapes.title.text_frame.paragraphs[0].font.color.rgb = RGBColor(215, 215, 215)
    body = sl.placeholders[1]
    body.text_frame.text = "Texto com baixo contraste"
    body.text_frame.paragraphs[0].font.size = Pt(20)
    body.text_frame.paragraphs[0].font.color.rgb = RGBColor(220, 220, 220)

    caminho = tmp_path / "orig_baixo_contraste.pptx"
    prs_orig.save(str(caminho))

    avisos: list[str] = []
    out_bytes = atualizar_pptx_preservando_design_bytes(
        caminho,
        [{"id": "s1", "decisao": "original", "titulo": "Título Original", "topicos": ["Texto com baixo contraste"]}],
        avisos_out=avisos,
        corrigir_cores=True,
        nivel_wcag="AA",
    )
    prs_out = Presentation(BytesIO(out_bytes))
    sl_out = prs_out.slides[0]
    cor_tit = sl_out.shapes.title.text_frame.paragraphs[0].font.color.rgb
    cor_body = sl_out.placeholders[1].text_frame.paragraphs[0].font.color.rgb

    assert razao_contraste((cor_tit[0], cor_tit[1], cor_tit[2]), (255, 255, 255)) >= 3.0
    assert razao_contraste((cor_body[0], cor_body[1], cor_body[2]), (255, 255, 255)) >= 4.5
    assert avisos


def test_a3_tema_alto_contraste_renomeado():
    """Tema alto_contraste deve se chamar 'Alto Contraste (contraste AAA)'."""
    from app.temas import obter_tema

    tema = obter_tema("alto_contraste")
    assert tema.nome == "Alto Contraste (contraste AAA)"


def test_a3_relatorio_conformidade_html_e_md_com_resposta_exemplo():
    """Relatórios HTML e Markdown devem trazer tabela WCAG, 4 status, checklist manual e frase honesta."""
    import json
    from pathlib import Path

    from app.relatorio import gerar_relatorio_html, gerar_relatorio_markdown

    exemplo_path = Path(__file__).resolve().parent.parent / "exemplos" / "resposta_exemplo.json"
    dados_exemplo = json.loads(exemplo_path.read_text(encoding="utf-8"))
    dados_exemplo["nivel_wcag"] = "AA"

    md = gerar_relatorio_markdown(dados_exemplo)
    html = gerar_relatorio_html(dados_exemplo)

    for saida in (md, html):
        assert "Conformidade WCAG 2.1 (Nível AA)" in saida
        assert "atende aos critérios verificáveis automaticamente para o nível AA" in saida
        assert "Checklist manual para o professor" in saida
        # Todos os 4 estados exigidos devem aparecer com o resposta_exemplo.json
        assert "Não atende" in saida
        assert "Atende" in saida
        assert "Verificar manualmente" in saida
        assert "Não se aplica" in saida
        # Critérios chave do resposta_exemplo.json (contraste 1.4.3, alt-text 1.1.1, fonte 1.4.4)
        assert "1.1.1" in saida
        assert "1.4.3" in saida
        assert "1.4.4" in saida
        assert "2.1.1" in saida






