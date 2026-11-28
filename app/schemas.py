"""Contrato compartilhado de dados (Pydantic) entre Backend Core, Export/API e Frontend.

Qualquer alteração neste arquivo deve ser combinada entre as 3 frentes
(Arthur, André e Lucas) para manter compatibilidade sem conflitos.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Fonte(BaseModel):
    titulo: str
    url: str | None = None
    tipo: Literal["web_verificada", "plano_ensino", "pedagogica"]


class AlertaAcessibilidade(BaseModel):
    tipo: Literal[
        "fonte_pequena",
        "contraste",
        "excesso_texto",
        "sem_alt_text",
        "sem_titulo",
        "visual",
    ]
    severidade: Literal["alta", "media", "baixa"]
    mensagem: str


class ImagemSlide(BaseModel):
    id: str
    alt: str = ""
    caminho: str | None = None
    url: str | None = None


class SlideConteudo(BaseModel):
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    imagens: list[ImagemSlide] = Field(default_factory=list)


class SlideAnalise(BaseModel):
    id: str
    numero: int
    eh_novo: bool = False  # True quando sugerido para cobrir lacuna do Plano de Ensino
    status_analise: Literal["ok", "desatualizado", "acessibilidade", "ambos", "novo_slide"]
    original: SlideConteudo | None = None
    sugerido: SlideConteudo
    justificativa: str
    alertas_acessibilidade: list[AlertaAcessibilidade] = Field(default_factory=list)
    fontes: list[Fonte] = Field(default_factory=list)
    ilustracao_url: str | None = None
    ilustracao_alt: str | None = None


class DeckAnalise(BaseModel):
    deck_id: str
    nome_arquivo: str
    resumo_geral: str
    lacunas_plano: list[str] = Field(default_factory=list)
    score_acessibilidade_antes: int = Field(ge=0, le=100)
    slides: list[SlideAnalise]


class AnaliseResponse(BaseModel):
    sessao_id: str
    tem_plano_ensino: bool
    decks: list[DeckAnalise]


class SlideExportacao(BaseModel):
    id: str
    decisao: Literal["aprovado", "original", "descartado"]
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    fontes: list[Fonte] = Field(default_factory=list)
    ilustracao_url: str | None = None
    ilustracao_alt: str | None = None
    imagens_originais: list[ImagemSlide] = Field(default_factory=list)


TemaNome = Literal["pucpr", "moderno_claro", "alto_contraste"]


class ExportarRequest(BaseModel):
    sessao_id: str
    deck_id: str
    nome_arquivo: str
    tema: TemaNome = "pucpr"
    slides: list[SlideExportacao]


class IlustrarRequest(BaseModel):
    sessao_id: str
    deck_id: str
    slide_id: str
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    tema: TemaNome = "pucpr"


class IlustrarResponse(BaseModel):
    slide_id: str
    ilustracao_url: str
    ilustracao_alt: str
