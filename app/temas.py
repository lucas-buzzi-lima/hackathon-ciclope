"""Definição dos 3 temas acessíveis para geração de apresentações PPTX."""

from dataclasses import dataclass, replace

from app.cores_acessiveis import ajustar_cor_para_contraste, obter_perfil_wcag


@dataclass(frozen=True)
class TemaSlide:
    """Configuração visual e tipográfica acessível de um tema de slides."""

    id: str
    nome: str
    descricao: str
    cor_fundo: tuple[int, int, int]
    cor_titulo: tuple[int, int, int]
    cor_texto: tuple[int, int, int]
    cor_destaque: tuple[int, int, int]
    cor_borda: tuple[int, int, int]
    fonte_titulo: str
    fonte_corpo: str
    tamanho_capa_titulo: int
    tamanho_capa_subtitulo: int
    tamanho_titulo: int
    tamanho_corpo: int
    tamanho_rodape: int
    cor_rodape: tuple[int, int, int] = (82, 82, 91)


TEMAS: dict[str, TemaSlide] = {
    "academico_pucpr": TemaSlide(
        id="academico_pucpr",
        nome="Acadêmico PUCPR",
        descricao="Identidade acadêmica sóbria em tons institucionais com alto contraste.",
        cor_fundo=(252, 251, 249),
        cor_titulo=(107, 29, 47),
        cor_texto=(26, 26, 26),
        cor_destaque=(148, 38, 63),
        cor_borda=(218, 208, 205),
        fonte_titulo="Calibri",
        fonte_corpo="Calibri",
        tamanho_capa_titulo=44,
        tamanho_capa_subtitulo=22,
        tamanho_titulo=32,
        tamanho_corpo=22,
        tamanho_rodape=12,
        cor_rodape=(110, 110, 120),
    ),
    "moderno_claro": TemaSlide(
        id="moderno_claro",
        nome="Moderno Claro",
        descricao="Visual limpo e contemporâneo com fundo claro e azul de alta legibilidade.",
        cor_fundo=(248, 250, 252),
        cor_titulo=(15, 76, 129),
        cor_texto=(30, 41, 59),
        cor_destaque=(2, 132, 199),
        cor_borda=(203, 213, 225),
        fonte_titulo="Calibri",
        fonte_corpo="Calibri",
        tamanho_capa_titulo=44,
        tamanho_capa_subtitulo=22,
        tamanho_titulo=32,
        tamanho_corpo=22,
        tamanho_rodape=12,
        cor_rodape=(110, 110, 120),
    ),
    "alto_contraste": TemaSlide(
        id="alto_contraste",
        nome="Alto Contraste (contraste AAA)",
        descricao="Fundo escuro com texto branco e destaques em amarelo para máxima acessibilidade.",
        cor_fundo=(0, 0, 0),
        cor_titulo=(255, 215, 0),
        cor_texto=(255, 255, 255),
        cor_destaque=(255, 215, 0),
        cor_borda=(255, 255, 255),
        fonte_titulo="Arial",
        fonte_corpo="Arial",
        tamanho_capa_titulo=46,
        tamanho_capa_subtitulo=24,
        tamanho_titulo=34,
        tamanho_corpo=24,
        tamanho_rodape=13,
        cor_rodape=(255, 255, 255),
    ),
}

TEMA_PADRAO = "academico_pucpr"
_ALIASES_TEMA = {
    "pucpr": "academico_pucpr",
}


def cor_card_tema(tema: TemaSlide) -> tuple[int, int, int]:
    """Retorna a cor de fundo do card de conteúdo para o tema."""
    if tema.id == "alto_contraste":
        return (18, 22, 32)
    return (255, 255, 255)


def aplicar_perfil_ao_tema(tema: TemaSlide, nivel: str = "AA") -> TemaSlide:
    """Ajusta cores e pisos tipográficos de um tema para atender ao perfil WCAG informado."""
    perfil = obter_perfil_wcag(nivel)
    card_bg = cor_card_tema(tema)

    cor_titulo = ajustar_cor_para_contraste(tema.cor_titulo, tema.cor_fundo, perfil.contraste_grande)
    cor_texto = ajustar_cor_para_contraste(tema.cor_texto, card_bg, perfil.contraste_normal)
    cor_texto = ajustar_cor_para_contraste(cor_texto, tema.cor_fundo, perfil.contraste_normal)

    cor_destaque = ajustar_cor_para_contraste(tema.cor_destaque, card_bg, perfil.contraste_normal)
    cor_destaque = ajustar_cor_para_contraste(cor_destaque, tema.cor_fundo, perfil.contraste_normal)

    cor_rodape = ajustar_cor_para_contraste(tema.cor_rodape, tema.cor_fundo, perfil.contraste_normal)

    return replace(
        tema,
        cor_titulo=cor_titulo,
        cor_texto=cor_texto,
        cor_destaque=cor_destaque,
        cor_rodape=cor_rodape,
        tamanho_titulo=max(tema.tamanho_titulo, perfil.fonte_titulo_min_pt),
        tamanho_corpo=max(tema.tamanho_corpo, perfil.fonte_corpo_min_pt),
        tamanho_rodape=max(tema.tamanho_rodape, perfil.fonte_rodape_min_pt),
    )


def obter_tema(tema_id: str | None = None, *, nivel: str | None = None) -> TemaSlide:
    """Retorna o tema solicitado (ou o padrão), opcionalmente ajustado ao perfil WCAG."""
    chave = (tema_id or TEMA_PADRAO).strip().lower()
    chave = _ALIASES_TEMA.get(chave, chave)
    if chave not in TEMAS:
        disponiveis = ", ".join(TEMAS.keys())
        raise ValueError(f"Tema inválido: '{tema_id}'. Opções: {disponiveis}")
    tema = TEMAS[chave]
    if nivel is not None:
        return aplicar_perfil_ao_tema(tema, nivel)
    return tema


def listar_temas() -> list[dict[str, str]]:
    """Lista os temas disponíveis em formato serializável para a API."""
    return [
        {"id": tema.id, "nome": tema.nome, "descricao": tema.descricao}
        for tema in TEMAS.values()
    ]
