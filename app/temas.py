"""Definição dos 3 temas acessíveis para geração de apresentações PPTX."""

from dataclasses import dataclass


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
        tamanho_capa_titulo=38,
        tamanho_capa_subtitulo=20,
        tamanho_titulo=28,
        tamanho_corpo=16,
        tamanho_rodape=11,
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
        tamanho_capa_titulo=38,
        tamanho_capa_subtitulo=20,
        tamanho_titulo=28,
        tamanho_corpo=16,
        tamanho_rodape=11,
    ),
    "alto_contraste": TemaSlide(
        id="alto_contraste",
        nome="Alto Contraste",
        descricao="Fundo escuro com texto branco e destaques em amarelo para máxima acessibilidade.",
        cor_fundo=(0, 0, 0),
        cor_titulo=(255, 215, 0),
        cor_texto=(255, 255, 255),
        cor_destaque=(255, 215, 0),
        cor_borda=(255, 255, 255),
        fonte_titulo="Arial",
        fonte_corpo="Arial",
        tamanho_capa_titulo=40,
        tamanho_capa_subtitulo=22,
        tamanho_titulo=30,
        tamanho_corpo=18,
        tamanho_rodape=12,
    ),
}

TEMA_PADRAO = "academico_pucpr"
_ALIASES_TEMA = {
    "pucpr": "academico_pucpr",
}


def obter_tema(tema_id: str | None = None) -> TemaSlide:
    """Retorna o tema solicitado ou o tema padrão se nenhum for informado."""
    chave = (tema_id or TEMA_PADRAO).strip().lower()
    chave = _ALIASES_TEMA.get(chave, chave)
    if chave not in TEMAS:
        disponiveis = ", ".join(TEMAS.keys())
        raise ValueError(f"Tema inválido: '{tema_id}'. Opções: {disponiveis}")
    return TEMAS[chave]


def listar_temas() -> list[dict[str, str]]:
    """Lista os temas disponíveis em formato serializável para a API."""
    return [
        {"id": tema.id, "nome": tema.nome, "descricao": tema.descricao}
        for tema in TEMAS.values()
    ]
