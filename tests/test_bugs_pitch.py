"""Testes dos bugs encontrados na gravação do pitch (vinculação de novo slide na matriz)."""

from __future__ import annotations

from app import analisador
from app.schemas import DeckAnalise, ItemCoberturaPlano, SlideAnalise, SlideConteudo


def test_bug1_auditar_cobertura_plano_limpa_slide_sugerido_inexistente_e_vincula_novo(monkeypatch):
    deck = DeckAnalise(
        deck_id="deck-1",
        nome_arquivo="aula_2021.pptx",
        resumo_geral="Resumo inicial.",
        score_acessibilidade_antes=70,
        slides=[
            SlideAnalise(
                id="s1",
                numero=1,
                eh_novo=False,
                status_analise="ok",
                original=SlideConteudo(titulo="Introdução", topicos=["A"]),
                sugerido=SlideConteudo(titulo="Introdução", topicos=["A"]),
                justificativa="OK",
            )
        ],
    )

    saida_mock = analisador._CuradoriaPlanoIASaida(
        itens=[
            ItemCoberturaPlano(
                id="plano-1",
                unidade="Unidade 1",
                topico="Introdução à Segurança",
                status="coberto",
                slides_relacionados=["deck-1:s1"],
                observacao="Coberto no slide 1.",
                slide_sugerido_id="s1",  # id real -> deve ser mantido
            ),
            ItemCoberturaPlano(
                id="plano-2",
                unidade="Unidade 2",
                topico="Vulnerabilidades Complementares do OWASP Top 10 (A06 a A10)",
                status="ausente",
                slides_relacionados=[],
                observacao="Ausente nos slides enviados.",
                slide_sugerido_id="s5",  # id inexistente devolvido pela IA -> deve ser zerado e ligado a s-novo-1
            ),
        ],
        novos_slides=[
            analisador._NovoSlideIA(
                unidade="Unidade 2",
                topico="Vulnerabilidades Complementares do OWASP Top 10 (A06 a A10)",
                titulo="OWASP Top 10: Riscos Críticos Complementares (A06 a A10)",
                topicos=["A06: Componentes Vulneráveis", "A07: Falhas de Identificação"],
                notas="",
                justificativa="Cobre a lacuna da Unidade 2.",
                referencias=[],
            )
        ],
    )

    monkeypatch.setattr(
        analisador,
        "_chamar_e_validar_json",
        lambda prompt, schema_cls, usar_grounding=True: (saida_mock, {}),
    )

    cobertura = analisador.auditar_cobertura_plano(
        [deck],
        "Unidade 1: Introdução\nUnidade 2: OWASP Top 10 (A06 a A10)",
        usar_grounding=False,
    )
    assert cobertura is not None
    assert cobertura.itens[0].slide_sugerido_id == "s1"
    assert cobertura.itens[1].slide_sugerido_id == "s-novo-1"
    assert any(s.id == "s-novo-1" for s in deck.slides)
