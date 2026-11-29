"""Contrato compartilhado de dados (Pydantic v2) — Lúmen (Curadoria + Atualização).

Qualquer alteração neste arquivo deve ser combinada entre as 3 frentes
(Arthur, André e Lucas) para manter compatibilidade sem conflitos.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Fonte(BaseModel):
    titulo: str
    url: str | None = None
    tipo: Literal["web_verificada", "plano_ensino", "verificacao_manual"]
    trecho_evidencia: str | None = None
    status_biblioteca: Literal[
        "plano_ensino",
        "pendente_conferencia",
        "no_acervo",
        "solicitar_aquisicao",
    ] = "pendente_conferencia"
    url_busca_biblioteca: str | None = None


class AlteracaoSugerida(BaseModel):
    id: str
    categoria: Literal["desatualizado", "alinhamento_plano", "acessibilidade", "clareza"]
    o_que_muda: str  # "De": trecho exato do slide original
    para_o_que_muda: str  # "Para": novo conteúdo sugerido
    motivo: str  # Justificativa objetiva da mudança
    referencias: list[Fonte] = Field(default_factory=list)
    verificada: bool = True  # False quando não há fonte externa real (abstenção honesta)


NivelWCAG = Literal["A", "AA", "AAA"]


class AlertaAcessibilidade(BaseModel):
    tipo: Literal[
        "fonte_pequena",
        "contraste",
        "excesso_texto",
        "sem_alt_text",
        "sem_titulo",
        "visual",
        "entrelinha",
        "texto_justificado",
        "linha_longa",
        "titulo_duplicado",
        "link_nao_descritivo",
        "imagem_de_texto",
        "siglas",
    ]
    severidade: Literal["alta", "media", "baixa"]
    mensagem: str
    criterio: str | None = None
    nivel: NivelWCAG | None = None
    verificacao: Literal["automatica", "ia", "manual"] = "automatica"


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
    termos_estrangeiros: list[str] = Field(default_factory=list)


class SlideAnalise(BaseModel):
    id: str
    numero: int
    eh_novo: bool = False  # True quando sugerido para cobrir lacuna do Plano de Ensino
    status_analise: Literal["ok", "desatualizado", "acessibilidade", "ambos", "novo_slide"]
    original: SlideConteudo | None = None
    sugerido: SlideConteudo
    justificativa: str
    alteracoes: list[AlteracaoSugerida] = Field(default_factory=list)
    alertas_acessibilidade: list[AlertaAcessibilidade] = Field(default_factory=list)
    alertas_por_nivel: dict[str, list[AlertaAcessibilidade]] = Field(default_factory=dict)
    fontes: list[Fonte] = Field(default_factory=list)
    ilustracao_url: str | None = None
    ilustracao_alt: str | None = None
    ajustes_layout: list[str] = Field(default_factory=list)


class DeckAnalise(BaseModel):
    deck_id: str
    nome_arquivo: str
    resumo_geral: str
    lacunas_plano: list[str] = Field(default_factory=list)
    score_acessibilidade_antes: int = Field(ge=0, le=100)
    nivel_wcag_alvo: NivelWCAG = "AA"
    nivel_atingido: Literal["nenhum", "A", "AA", "AAA"] | None = None
    slides: list[SlideAnalise]


class ItemCoberturaPlano(BaseModel):
    id: str
    unidade: str
    topico: str
    status: Literal["coberto", "parcial", "ausente"]
    slides_relacionados: list[str] = Field(default_factory=list)  # Ex.: ["deck-1:s2"]
    observacao: str
    slide_sugerido_id: str | None = None


class CoberturaPlano(BaseModel):
    percentual_cobertura: int = Field(ge=0, le=100)
    total_itens: int
    cobertos: int
    parciais: int
    ausentes: int
    itens: list[ItemCoberturaPlano] = Field(default_factory=list)


class AnaliseResponse(BaseModel):
    sessao_id: str
    tem_plano_ensino: bool
    tem_arquivo_base: bool = True
    cobertura_plano: CoberturaPlano | None = None
    decks: list[DeckAnalise]


class SlideExportacao(BaseModel):
    id: str
    decisao: Literal["aprovado", "original", "descartado"]
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    alteracoes: list[AlteracaoSugerida] = Field(default_factory=list)
    fontes: list[Fonte] = Field(default_factory=list)
    alertas_acessibilidade: list[AlertaAcessibilidade] = Field(default_factory=list)
    ilustracao_url: str | None = None
    ilustracao_alt: str | None = None
    ajustes_layout: list[str] = Field(default_factory=list)
    imagens_originais: list[ImagemSlide] = Field(default_factory=list)
    tamanho_titulo_pt: int = 36
    tamanho_corpo_pt: int = 24
    termos_estrangeiros: list[str] = Field(default_factory=list)


TemaNome = Literal["pucpr", "moderno_claro", "alto_contraste"]


class ExportarRequest(BaseModel):
    sessao_id: str
    deck_id: str
    nome_arquivo: str
    tema: TemaNome = "pucpr"
    nivel_wcag: NivelWCAG = "AA"
    preservar_design: bool = False
    nome_materia: str = ""
    nome_professor: str = ""
    turma_codigo: str = ""
    incluir_slide_referencias: bool = True
    slides: list[SlideExportacao]


class DeckExportacaoItem(BaseModel):
    deck_id: str
    nome_arquivo: str
    slides: list[SlideExportacao]


class ExportarMultiplosRequest(BaseModel):
    sessao_id: str
    modo: Literal["consolidado", "zip"] = "consolidado"
    tema: TemaNome = "pucpr"
    nivel_wcag: NivelWCAG = "AA"
    preservar_design: bool = False
    nome_materia: str = ""
    nome_professor: str = ""
    turma_codigo: str = ""
    incluir_slide_referencias: bool = True
    decks: list[DeckExportacaoItem]


class RelatorioRequest(BaseModel):
    sessao_id: str
    deck_id: str
    nome_arquivo: str
    formato: Literal["html", "markdown"] = "html"
    tema: str = "academico_pucpr"
    nivel_wcag: NivelWCAG = "AA"
    score_acessibilidade_antes: int = Field(ge=0, le=100)
    cobertura_plano: CoberturaPlano | None = None
    slides: list[SlideExportacao]
    solicitacoes_aquisicao: list["SolicitacaoAquisicaoResponse"] = Field(default_factory=list)


class IlustrarResponse(BaseModel):
    slide_id: str
    ilustracao_url: str
    ilustracao_alt: str


class SolicitacaoAquisicaoRequest(BaseModel):
    titulo_obra: str
    autor_ou_instituicao: str = ""
    unidade_plano: str = ""
    motivo_uso_aula: str = ""
    plano_ensino_resumo: str = ""


class SolicitacaoAquisicaoResponse(BaseModel):
    titulo_obra: str
    onde_adquirir: str
    url_aquisicao: str | None = None
    justificativa_pedagogica: str
    verificada: bool = True
    texto_pronto_copiar: str


class VerificarLayoutRequest(BaseModel):
    titulo: str = ""
    topicos: list[str] = Field(default_factory=list)
    tamanho_titulo_pt: int = 36
    tamanho_corpo_pt: int = 24
    tem_imagem: bool = False


class VerificarLayoutResponse(BaseModel):
    transborda: bool
    transborda_horizontal: bool
    transborda_vertical: bool
    fonte_corpo_sugerida_pt: int | None = None
    sugerir_dividir: bool = False
    aviso_fonte_pequena: bool = False
    mensagem: str


class DividirSlideRequest(BaseModel):
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    tem_imagem: bool = False
    nivel_wcag: NivelWCAG = "AA"


class DividirSlideResponse(BaseModel):
    parte_1: SlideConteudo
    parte_2: SlideConteudo
    usou_ia: bool = False


class LinkVerificado(BaseModel):
    url: str
    ok: bool
    status_code: int | None = None
    erro: str | None = None


class VerificarLinksRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    textos: list[str] = Field(default_factory=list)


class VerificarLinksResponse(BaseModel):
    resultados: list[LinkVerificado] = Field(default_factory=list)
