"""Testes automatizados da rodada v9:
1. Slides já divididos automaticamente na criação do zero começam com status limpo
   e NÃO exibem a opção 'Dividir em 2'.
2. Título da capa, nome do arquivo, títulos dos slides e notas NUNCA exibem o prompt
   usado na geração; usam o tema limpo do Plano de Ensino + subtítulo no padrão do rodapé.
3. Botão e rota /api/slides/dividir-lote (com contagem, divisão equilibrada e Desfazer).
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pptx import Presentation

from app import analisador
from app.gerador_pptx import gerar_pptx_bytes
from app.server import app
from app.verificador_layout import verificar_transbordo_slide


def test_item_1_slides_divididos_automaticamente_tem_status_limpo_e_nao_pedem_divisao():
    fake_json = """{
      "titulo_apresentacao": "TE3 – Análise e Especificação de Requisitos",
      "resumo_geral": "Aula completa sobre TE3.",
      "slides": [
        {
          "titulo": "Especificação de Requisitos Funcionais e Não Funcionais",
          "topicos": [
            "Requisitos Funcionais descrevem serviços, comportamentos e entradas/saídas esperadas do sistema em operação.",
            "Requisitos Não Funcionais definem restrições de qualidade como desempenho, segurança, usabilidade e disponibilidade.",
            "Critérios de qualidade segundo IEEE 830 e ISO/IEC/IEEE 29148: precisão, completude, consistência e verificabilidade.",
            "Evitar ambiguidades linguísticas eliminando termos vagos como rápido, amigável ou adequado sem métricas objetivas.",
            "Priorização estruturada com técnica MoSCoW alinhada ao valor de negócio definido pelos stakeholders.",
            "Validação contínua com revisão por pares e checklists antes de congelar a linha de base de requisitos."
          ],
          "notas": "Usar exemplos do projeto integrado da disciplina.",
          "referencias": []
        }
      ]
    }"""

    with patch("app.analisador._chamar_gemini_com_grounding", return_value=(fake_json, {})):
        resp = analisador.gerar_apresentacao_do_plano(
            tema_aula="TE3 – Análise de Requisitos",
            plano_ensino="TE3 – Análise e Especificação de Requisitos\nRA3: Especificar RFs e RNFs.",
            nome_materia="Eng. De Requisitos",
        )

    slides = resp.decks[0].slides
    assert len(slides) == 2
    for s in slides:
        # Nenhum slide já dividido herda flag de excesso_texto ou pede nova divisão!
        assert s.status_analise == "ok"
        assert s.alertas_acessibilidade == []
        med = verificar_transbordo_slide(s.sugerido.titulo, s.sugerido.topicos, tamanho_corpo_pt=24)
        assert med.sugerir_dividir is False, f"Slide já dividido ainda pediu divisão: {s.sugerido.titulo}"


def test_item_2_capa_nunca_exibe_prompt_em_dois_decks_diferentes():
    plano = (
        "TE3 – Análise e Especificação de Requisitos\n"
        "TE5 – Validação, Verificação e Rastreabilidade de Requisitos\n"
        "RA3: Especificar requisitos funcionais e não funcionais.\n"
        "RA5: Construir matriz de rastreabilidade.\n"
    )

    # Deck 1: usuário digitou um prompt longo e a IA devolveu o próprio prompt no título!
    prompt_1 = "Crie uma aula completa e detalhada sobre TE3 explicando requisitos funcionais e não funcionais com exemplos"
    fake_json_1 = f"""{{
      "titulo_apresentacao": "{prompt_1}",
      "resumo_geral": "Aula sobre TE3",
      "slides": [
        {{
          "titulo": "{prompt_1}",
          "topicos": ["Conceitos de RF e RNF", "Boas práticas IEEE 29148"],
          "notas": "{prompt_1}",
          "referencias": []
        }}
      ]
    }}"""

    with patch("app.analisador._chamar_gemini_com_grounding", return_value=(fake_json_1, {})):
        resp1 = analisador.gerar_apresentacao_do_plano(
            tema_aula=prompt_1,
            plano_ensino=plano,
            nome_materia="Eng. De Requisitos",
        )

    deck1 = resp1.decks[0]
    assert "crie uma aula" not in deck1.nome_arquivo.lower()
    assert "crie uma aula" not in deck1.slides[0].sugerido.titulo.lower()
    assert "crie uma aula" not in deck1.slides[0].sugerido.notas.lower()
    assert len(deck1.slides[0].sugerido.titulo) <= 80
    assert "TE3" in deck1.slides[0].sugerido.titulo

    pptx1 = gerar_pptx_bytes(
        slides=[{"id": "s1", "titulo": deck1.slides[0].sugerido.titulo, "topicos": deck1.slides[0].sugerido.topicos, "decisao": "aprovado"}],
        tema_id="academico_pucpr",
        titulo_apresentacao=Path(deck1.nome_arquivo).stem.replace("_", " "),
        nome_materia="Eng. De Requisitos",
        nome_professor="Arthur Medeiros",
        incluir_slide_referencias=False,
    )
    prs1 = Presentation(BytesIO(pptx1))
    capa1_txt = " ".join(sh.text_frame.text for sh in prs1.slides[0].shapes if sh.has_text_frame)
    assert "crie uma aula" not in capa1_txt.lower()
    assert "Eng. De Requisitos · Prof. Arthur Medeiros" in capa1_txt

    # Deck 2: segundo tema diferente
    prompt_2 = "Gere uma apresentação didática para TE5 focada em matriz de rastreabilidade"
    fake_json_2 = """{
      "titulo_apresentacao": "TE5 – Rastreabilidade e Validação de Requisitos",
      "resumo_geral": "Aula sobre TE5",
      "slides": [
        {
          "titulo": "Matriz de Rastreabilidade Horizontal e Vertical",
          "topicos": ["Rastreabilidade para frente e para trás", "Análise de impacto de mudanças"],
          "notas": "Demonstrar exemplo de matriz no projeto.",
          "referencias": []
        }
      ]
    }"""
    with patch("app.analisador._chamar_gemini_com_grounding", return_value=(fake_json_2, {})):
        resp2 = analisador.gerar_apresentacao_do_plano(
            tema_aula=prompt_2,
            plano_ensino=plano,
            nome_materia="Eng. De Requisitos",
        )
    deck2 = resp2.decks[0]
    assert "gere uma" not in deck2.nome_arquivo.lower()
    assert "TE5" in deck2.nome_arquivo


def test_item_3_dividir_slides_em_lote_e_elementos_desfazer():
    client = TestClient(app)
    seis_itens = [
        f"Tópico extenso {i}: explicação detalhada do conteúdo da unidade com aplicação prática em sala de aula na PUCPR."
        for i in range(1, 7)
    ]
    r = client.post(
        "/api/slides/dividir-lote",
        json={
            "slides": [
                {"slide_id": "s1", "titulo": "Slide Curto", "topicos": ["A", "B"], "notas": ""},
                {"slide_id": "s2", "titulo": "Slide Denso A", "topicos": seis_itens, "notas": "Nota A"},
                {"slide_id": "s3", "titulo": "Slide Denso B", "topicos": seis_itens, "notas": "Nota B"},
            ]
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total_divididos"] == 2
    assert "s1" not in body["resultados"]
    assert len(body["resultados"]["s2"]) == 2
    assert body["resultados"]["s2"][0]["titulo"] == "Slide Denso A (1/2)"
    assert body["resultados"]["s2"][1]["titulo"] == "Slide Denso A (2/2)"
    assert len(body["resultados"]["s2"][0]["topicos"]) == 3
    assert len(body["resultados"]["s2"][1]["topicos"]) == 3

    # Verifica presença do botão em lote e do botão Desfazer no HTML
    html = Path("public/index.html").read_text(encoding="utf-8")
    for elem_id in (
        "btn-dividir-todos",
        "label-btn-dividir-todos",
        "banner-divisao-lote",
        "texto-divisao-lote",
        "btn-desfazer-divisao-lote",
    ):
        assert f'id="{elem_id}"' in html
