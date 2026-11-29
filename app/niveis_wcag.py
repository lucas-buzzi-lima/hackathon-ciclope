"""Contrato de níveis de acessibilidade WCAG 2.2 (A, AA, AAA) do Lúmen.

Define os perfis de acessibilidade, o catálogo de critérios WCAG 2.2 aplicáveis
a apresentações didáticas e os helpers de consulta por nível.

Nota técnica: a WCAG 2.2 não fixa tamanho mínimo de fonte em pontos; os pisos
`fonte_min_corpo_pt` e `fonte_min_titulo_pt` são heurísticas do Lúmen para
legibilidade em projeção de sala de aula.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

NivelWCAG = Literal["A", "AA", "AAA"]
TipoVerificacao = Literal["automatica", "ia", "manual"]

NIVEIS: tuple[NivelWCAG, ...] = ("A", "AA", "AAA")
NIVEL_PADRAO: NivelWCAG = "AA"

_ORDEM_NIVEL: dict[str, int] = {"A": 1, "AA": 2, "AAA": 3}


@dataclass(frozen=True)
class PerfilAcessibilidade:
    """Limiares e regras de acessibilidade para um nível WCAG alvo."""

    nivel: NivelWCAG
    contraste_normal: float | None
    contraste_grande: float | None
    contraste_nao_texto: float | None
    fonte_min_corpo_pt: int
    fonte_min_titulo_pt: int
    entrelinha_min: float
    espaco_paragrafo_fator: float | None
    max_chars_linha: int | None
    max_palavras: int
    max_topicos: int
    permite_justificado: bool
    exige_siglas_por_extenso: bool
    exige_glossario: bool
    exige_resumo_linguagem_simples: bool
    marcar_idioma_partes: bool
    permite_imagem_de_texto: bool


@dataclass(frozen=True)
class CriterioWCAG:
    """Critério de sucesso WCAG 2.2 referenciado nas auditorias e relatórios."""

    id: str
    nome_pt: str
    nivel: NivelWCAG
    url: str | None
    verificacao: TipoVerificacao
    se_aplica_a_slides: bool


PERFIS: dict[NivelWCAG, PerfilAcessibilidade] = {
    "A": PerfilAcessibilidade(
        nivel="A",
        contraste_normal=None,
        contraste_grande=None,
        contraste_nao_texto=None,
        fonte_min_corpo_pt=18,
        fonte_min_titulo_pt=28,
        entrelinha_min=1.0,
        espaco_paragrafo_fator=None,
        max_chars_linha=None,
        max_palavras=80,
        max_topicos=7,
        permite_justificado=True,
        exige_siglas_por_extenso=False,
        exige_glossario=False,
        exige_resumo_linguagem_simples=False,
        marcar_idioma_partes=False,
        permite_imagem_de_texto=True,
    ),
    "AA": PerfilAcessibilidade(
        nivel="AA",
        contraste_normal=4.5,
        contraste_grande=3.0,
        contraste_nao_texto=3.0,
        fonte_min_corpo_pt=20,
        fonte_min_titulo_pt=30,
        entrelinha_min=1.0,
        espaco_paragrafo_fator=None,
        max_chars_linha=None,
        max_palavras=70,
        max_topicos=6,
        permite_justificado=True,
        exige_siglas_por_extenso=False,
        exige_glossario=False,
        exige_resumo_linguagem_simples=False,
        marcar_idioma_partes=True,
        permite_imagem_de_texto=False,
    ),
    "AAA": PerfilAcessibilidade(
        nivel="AAA",
        contraste_normal=7.0,
        contraste_grande=4.5,
        contraste_nao_texto=3.0,
        fonte_min_corpo_pt=24,
        fonte_min_titulo_pt=32,
        entrelinha_min=1.5,
        espaco_paragrafo_fator=1.5,
        max_chars_linha=80,
        max_palavras=50,
        max_topicos=5,
        permite_justificado=False,
        exige_siglas_por_extenso=True,
        exige_glossario=True,
        exige_resumo_linguagem_simples=True,
        marcar_idioma_partes=True,
        permite_imagem_de_texto=False,
    ),
}

_WCAG_BASE = "https://www.w3.org/WAI/WCAG22/Understanding"

# Todas as 23 URLs abaixo foram verificadas (HTTP 200) via app/link_checker.py.
CRITERIOS_WCAG: dict[str, CriterioWCAG] = {
    "1.1.1": CriterioWCAG(
        id="1.1.1",
        nome_pt="Conteúdo não textual",
        nivel="A",
        url=f"{_WCAG_BASE}/non-text-content.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "1.3.1": CriterioWCAG(
        id="1.3.1",
        nome_pt="Informações e relações",
        nivel="A",
        url=f"{_WCAG_BASE}/info-and-relationships.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "1.3.2": CriterioWCAG(
        id="1.3.2",
        nome_pt="Sequência com significado",
        nivel="A",
        url=f"{_WCAG_BASE}/meaningful-sequence.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "1.3.3": CriterioWCAG(
        id="1.3.3",
        nome_pt="Características sensoriais",
        nivel="A",
        url=f"{_WCAG_BASE}/sensory-characteristics.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "1.4.1": CriterioWCAG(
        id="1.4.1",
        nome_pt="Uso de cor",
        nivel="A",
        url=f"{_WCAG_BASE}/use-of-color.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "2.2.1": CriterioWCAG(
        id="2.2.1",
        nome_pt="Tempo ajustável",
        nivel="A",
        url=f"{_WCAG_BASE}/timing-adjustable.html",
        verificacao="manual",
        se_aplica_a_slides=False,
    ),
    "2.3.1": CriterioWCAG(
        id="2.3.1",
        nome_pt="Três flashes ou abaixo do limite",
        nivel="A",
        url=f"{_WCAG_BASE}/three-flashes-or-below-threshold.html",
        verificacao="manual",
        se_aplica_a_slides=False,
    ),
    "2.4.2": CriterioWCAG(
        id="2.4.2",
        nome_pt="Página com título",
        nivel="A",
        url=f"{_WCAG_BASE}/page-titled.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "2.4.4": CriterioWCAG(
        id="2.4.4",
        nome_pt="Finalidade do link (em contexto)",
        nivel="A",
        url=f"{_WCAG_BASE}/link-purpose-in-context.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "3.1.1": CriterioWCAG(
        id="3.1.1",
        nome_pt="Idioma da página",
        nivel="A",
        url=f"{_WCAG_BASE}/language-of-page.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "1.4.3": CriterioWCAG(
        id="1.4.3",
        nome_pt="Contraste (mínimo)",
        nivel="AA",
        url=f"{_WCAG_BASE}/contrast-minimum.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "1.4.5": CriterioWCAG(
        id="1.4.5",
        nome_pt="Imagens de texto",
        nivel="AA",
        url=f"{_WCAG_BASE}/images-of-text.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "1.4.11": CriterioWCAG(
        id="1.4.11",
        nome_pt="Contraste não textual",
        nivel="AA",
        url=f"{_WCAG_BASE}/non-text-contrast.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "2.4.6": CriterioWCAG(
        id="2.4.6",
        nome_pt="Cabeçalhos e rótulos",
        nivel="AA",
        url=f"{_WCAG_BASE}/headings-and-labels.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "3.1.2": CriterioWCAG(
        id="3.1.2",
        nome_pt="Idioma de partes",
        nivel="AA",
        url=f"{_WCAG_BASE}/language-of-parts.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "1.4.6": CriterioWCAG(
        id="1.4.6",
        nome_pt="Contraste (aprimorado)",
        nivel="AAA",
        url=f"{_WCAG_BASE}/contrast-enhanced.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "1.4.8": CriterioWCAG(
        id="1.4.8",
        nome_pt="Apresentação visual",
        nivel="AAA",
        url=f"{_WCAG_BASE}/visual-presentation.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "1.4.9": CriterioWCAG(
        id="1.4.9",
        nome_pt="Imagens de texto (sem exceção)",
        nivel="AAA",
        url=f"{_WCAG_BASE}/images-of-text-no-exception.html",
        verificacao="manual",
        se_aplica_a_slides=True,
    ),
    "2.4.9": CriterioWCAG(
        id="2.4.9",
        nome_pt="Finalidade do link (apenas o link)",
        nivel="AAA",
        url=f"{_WCAG_BASE}/link-purpose-link-only.html",
        verificacao="automatica",
        se_aplica_a_slides=True,
    ),
    "2.4.10": CriterioWCAG(
        id="2.4.10",
        nome_pt="Cabeçalhos de seção",
        nivel="AAA",
        url=f"{_WCAG_BASE}/section-headings.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "3.1.3": CriterioWCAG(
        id="3.1.3",
        nome_pt="Palavras incomuns",
        nivel="AAA",
        url=f"{_WCAG_BASE}/unusual-words.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "3.1.4": CriterioWCAG(
        id="3.1.4",
        nome_pt="Abreviações",
        nivel="AAA",
        url=f"{_WCAG_BASE}/abbreviations.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
    "3.1.5": CriterioWCAG(
        id="3.1.5",
        nome_pt="Nível de leitura",
        nivel="AAA",
        url=f"{_WCAG_BASE}/reading-level.html",
        verificacao="ia",
        se_aplica_a_slides=True,
    ),
}


def obter_perfil(nivel: str | None = None) -> PerfilAcessibilidade:
    """Retorna o perfil de acessibilidade do nível solicitado (`None` devolve AA)."""
    if nivel is None:
        return PERFIS[NIVEL_PADRAO]
    chave = nivel.strip().upper()
    if chave not in PERFIS:
        raise ValueError(f"Nível WCAG inválido: '{nivel}'. Use um de: {', '.join(NIVEIS)}.")
    return PERFIS[chave]  # type: ignore[index]


def criterios_ate(nivel: str | None = None) -> list[CriterioWCAG]:
    """Retorna todos os critérios WCAG cumulativos até o nível informado (A ⊂ AA ⊂ AAA)."""
    perfil = obter_perfil(nivel)
    limite = _ORDEM_NIVEL[perfil.nivel]
    return [c for c in CRITERIOS_WCAG.values() if _ORDEM_NIVEL[c.nivel] <= limite]
