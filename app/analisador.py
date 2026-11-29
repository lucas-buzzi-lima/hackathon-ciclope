"""Motor de curadoria pedagógica, atualização de slides e blindagem anti-alucinação.

Responsabilidade da Pessoa 1 (Arthur — Tasks 1.3 e 1.4).
Toda chamada ao Gemini passa obrigatoriamente por `app/ia.py`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import re
import threading
import unicodedata
import uuid
from typing import Any, Callable
from urllib.parse import quote, urlparse, urlunparse

from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app import ia, link_checker
from app.acessibilidade import auditar_deck, calcular_nivel_atingido
from app.extrator import SlideExtraido, extrair_bibliografia_plano
from app.niveis_wcag import CRITERIOS_WCAG, NIVEIS, obter_perfil
from app.verificador_layout import (
    ALTURA_CORPO_IN,
    LARGURA_CORPO_SEM_IMG_IN,
    dividir_topicos_equilibrado,
    formatar_titulo_parte,
    verificar_transbordo_slide,
)
from app.schemas import (
    AlertaAcessibilidade,
    AlteracaoSugerida,
    AnaliseResponse,
    CoberturaPlano,
    DeckAnalise,
    DividirSlideRequest,
    DividirSlideResponse,
    Fonte,
    ItemCoberturaPlano,
    SlideAnalise,
    SlideConteudo,
    SolicitacaoAquisicaoRequest,
    SolicitacaoAquisicaoResponse,
)

logger = logging.getLogger(__name__)

_MAX_SLIDES_POR_LOTE = 8
_MAX_TENTATIVAS_IA = 2
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_ESTADO_BUSCA_LOCAL = threading.local()


# --------------------------------------------------------------------------- schemas internos de resposta da IA


class _SlideIASaida(BaseModel):
    slide_id: str
    status_analise: str = "ok"
    titulo_sugerido: str
    topicos_sugeridos: list[str] = Field(default_factory=list)
    notas_sugeridas: str = ""
    justificativa: str = ""
    alteracoes: list[AlteracaoSugerida] = Field(default_factory=list)
    fontes: list[Fonte] = Field(default_factory=list)
    alts_imagens: dict[str, str] = Field(default_factory=dict)
    termos_estrangeiros: list[str] = Field(default_factory=list)


class _LoteIASaida(BaseModel):
    resumo_parcial: str = ""
    slides: list[_SlideIASaida] = Field(default_factory=list)


class _NovoSlideIA(BaseModel):
    unidade: str
    topico: str
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    justificativa: str
    referencias: list[Fonte] = Field(default_factory=list)


class _CuradoriaPlanoIASaida(BaseModel):
    itens: list[ItemCoberturaPlano] = Field(default_factory=list)
    novos_slides: list[_NovoSlideIA] = Field(default_factory=list)


# --------------------------------------------------------------------------- helpers de parsing e anti-alucinação


def _normalizar_url(url: str | None) -> str:
    """Normaliza URL: esquema/host minúsculos, sem 'www.', sem barra final e sem #fragmento."""
    if not url:
        return ""
    limpa = url.strip().rstrip(".,;)")
    try:
        parsed = urlparse(limpa)
        scheme = (parsed.scheme or "").lower()
        netloc = (parsed.netloc or "").lower()
        if scheme not in {"http", "https"} or not netloc:
            return ""
        if netloc.startswith("www."):
            netloc = netloc[4:]
        path = (parsed.path or "").rstrip("/")
        return urlunparse((scheme, netloc, path, "", parsed.query or "", ""))
    except Exception:
        pass
    return ""


def extrair_urls_texto(texto: str | None) -> set[str]:
    """Extrai URLs explícitas presentes no Plano de Ensino."""
    if not texto:
        return set()
    urls = {_normalizar_url(m.group(0)) for m in _URL_RE.finditer(texto)}
    return {u for u in urls if u}


def extrair_fontes_grounding(resposta: Any) -> dict[str, str]:
    """Extrai mapa {url_normalizada: titulo} dos grounding_chunks reais do Vertex AI,
    resolvendo em paralelo até 10 URIs de redirecionamento do Vertex AI Search."""
    fontes: dict[str, str] = {}
    para_resolver: list[tuple[str, str]] = []
    for cand in getattr(resposta, "candidates", None) or []:
        meta = getattr(cand, "grounding_metadata", None)
        if not meta:
            continue
        for chunk in getattr(meta, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            if not web:
                continue
            raw_uri = (getattr(web, "uri", None) or "").strip()
            uri = _normalizar_url(raw_uri)
            titulo = (getattr(web, "title", None) or "").strip()
            if uri:
                fontes[uri] = titulo or uri
                if "vertexaisearch.cloud.google.com/grounding-api-redirect" in raw_uri.lower():
                    if len(para_resolver) < 10:
                        para_resolver.append((raw_uri, titulo or uri))

    if para_resolver:
        def _resolver_um(par: tuple[str, str]) -> tuple[str | None, str]:
            raw_u, tit = par
            try:
                final_u = link_checker.resolver_redirecionamento(raw_u, timeout=3.0)
                return (_normalizar_url(final_u) if final_u else None), tit
            except Exception:
                return None, tit

        with ThreadPoolExecutor(max_workers=min(5, len(para_resolver))) as pool:
            for final_norm, tit in pool.map(_resolver_um, para_resolver):
                if final_norm:
                    fontes[final_norm] = tit

    return fontes


_TITULO_INVALIDO_BIB_RE = re.compile(
    r"^(?:fonte|sem fonte|recomenda[cç][aã]o pedag[oó]gica|plano de ensino|n[aã]o informad[ao]|conferir|verifica[cç][aã]o manual)",
    re.IGNORECASE,
)


def gerar_url_busca_biblioteca(titulo: str | None) -> str | None:
    """Gera link direto válido de consulta no catálogo oficial da Biblioteca PUCPR (Pergamum Web).

    Retorna None quando o título é vazio ou genérico demais para uma busca útil.
    """
    limpo = re.sub(r"\s+", " ", (titulo or "")).strip()
    limpo = re.sub(r"\s*\(fonte externa[^)]*\)\s*", "", limpo, flags=re.IGNORECASE).strip()
    if len(limpo) < 4 or _TITULO_INVALIDO_BIB_RE.match(limpo):
        return None
    termo = quote(limpo[:120], safe="")
    return f"https://pergamum-biblioteca.pucpr.br/pesquisa_geral?for=LIVRE&q={termo}&page=1&perPage=20"


_URLS_WCAG_TABELA: set[str] = {
    _normalizar_url(c.url) for c in CRITERIOS_WCAG.values() if c.url
} - {""}
_CRITERIO_ID_RE = re.compile(r"\b(\d+\.\d+\.\d+)\b")


def _url_permitida(
    url_norm: str,
    urls_grounding: set[str],
    urls_plano: set[str],
    *,
    permitir_wcag_tabela: bool = False,
) -> bool:
    if not url_norm:
        return False
    if url_norm in urls_grounding or url_norm in urls_plano:
        return True
    if permitir_wcag_tabela and url_norm in _URLS_WCAG_TABELA:
        return True
    return False


def _anexar_referencias_wcag_deterministicas(
    alteracoes: list[AlteracaoSugerida],
    alertas_slide: list[AlertaAcessibilidade],
) -> list[AlteracaoSugerida]:
    """Acrescenta deterministicamente referências oficiais de CRITERIOS_WCAG (após blindagem)
    para alterações de categoria 'acessibilidade'. A IA nunca escreve URLs do W3C.

    Anexa apenas:
      (a) os critérios citados explicitamente em `motivo`/`para_o_que_muda`;
      (b) ou, se não houver citação, o critério do slide somente quando houver exatamente 1.
    """
    criterios_alertas_unicos = list(
        dict.fromkeys(
            a.criterio for a in alertas_slide if a.criterio and a.criterio in CRITERIOS_WCAG
        )
    )
    saida: list[AlteracaoSugerida] = []
    for alt in alteracoes:
        if alt.categoria != "acessibilidade":
            saida.append(alt)
            continue

        ids_encontrados = list(
            dict.fromkeys(
                cid
                for cid in _CRITERIO_ID_RE.findall(f"{alt.motivo} {alt.para_o_que_muda}")
                if cid in CRITERIOS_WCAG
            )
        )
        if not ids_encontrados and len(criterios_alertas_unicos) == 1:
            ids_encontrados = list(criterios_alertas_unicos)

        novas_refs = list(alt.referencias)
        urls_existentes = {_normalizar_url(r.url) for r in novas_refs if r.url}
        anexou = False
        for cid in ids_encontrados:
            crit = CRITERIOS_WCAG[cid]
            url_norm = _normalizar_url(crit.url)
            if not crit.url or not _url_permitida(url_norm, set(), set(), permitir_wcag_tabela=True):
                continue
            if url_norm in urls_existentes:
                continue
            novas_refs.append(
                Fonte(
                    titulo=f"WCAG 2.2 — {crit.id} {crit.nome_pt}",
                    url=crit.url,
                    tipo="web_verificada",
                )
            )
            urls_existentes.add(url_norm)
            anexou = True

        saida.append(
            alt.model_copy(
                update={
                    "referencias": novas_refs,
                    "verificada": True if anexou else alt.verificada,
                }
            )
        )
    return saida


def _bloco_regras_wcag_prompt(nivel_wcag: str) -> str:
    """Gera o bloco de instruções pedagógicas e de acessibilidade conforme o perfil WCAG alvo."""
    perfil = obter_perfil(nivel_wcag)
    linhas = [
        f"REGRAS DE ACESSIBILIDADE WCAG 2.2 — NÍVEL ALVO {perfil.nivel}:",
        f"- Respeite o limite pedagógico de no máximo {perfil.max_topicos} tópicos e até {perfil.max_palavras} palavras por slide.",
        "- Em alterações de categoria 'acessibilidade', cite o número do critério WCAG no campo 'motivo' (ex.: 'conforme 1.4.3'), mas NUNCA escreva URLs da W3C/WCAG — o sistema acrescenta as referências oficiais WCAG automaticamente.",
    ]
    if perfil.nivel in {"AA", "AAA"}:
        linhas.extend(
            [
                "- Dê títulos únicos e descritivos para cada slide (WCAG 2.4.6).",
                "- Liste em `termos_estrangeiros` os termos em inglês/outro idioma usados no slide (ex.: `[\"framework\", \"pipeline\"]`) para marcação de idioma (WCAG 3.1.2).",
                "- Evite referências baseadas apenas em características sensoriais ou cor (ex.: não escreva 'à direita', 'acima' ou 'em vermelho' sem identificação textual — WCAG 1.3.3 e 1.4.1).",
            ]
        )
    if perfil.nivel == "AAA":
        linhas.extend(
            [
                "- Escreva toda sigla por extenso no primeiro uso no slide (ex.: 'Lei Geral de Proteção de Dados (LGPD)' — WCAG 3.1.4).",
                "- Inclua nas `notas_sugeridas` (ou `notas`) uma seção 'Glossário:' explicando termos técnicos incomuns do slide (WCAG 3.1.3).",
                "- Inclua nas `notas_sugeridas` (ou `notas`) uma seção 'Resumo em linguagem simples:' com explicação clara em 2 a 3 frases acessíveis (WCAG 3.1.5).",
            ]
        )
    return "\n".join(linhas)


def _normalizar_texto_plano(texto: str) -> str:
    sem_acento = "".join(
        ch for ch in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", sem_acento).strip()


def _obra_consta_no_plano(titulo: str, texto_plano: str | None) -> bool:
    """Confirma se a obra citada como 'plano_ensino' realmente aparece na bibliografia do Plano de Ensino."""
    if not texto_plano or not texto_plano.strip():
        return False
    tit_strip = (titulo or "").strip()
    if not tit_strip:
        return False
    if tit_strip.lower().startswith("plano de ensino"):
        return True
    tit_norm = _normalizar_texto_plano(tit_strip)
    if not tit_norm:
        return False

    obras = extrair_bibliografia_plano(texto_plano)
    if obras:
        palavras = [p for p in tit_norm.split() if len(p) >= 4]
        for obra in obras:
            obra_norm = _normalizar_texto_plano(obra)
            if not obra_norm:
                continue
            if len(tit_norm) >= 6 and tit_norm[:30].strip() in obra_norm:
                return True
            if len(obra_norm) >= 6 and obra_norm[:30].strip() in tit_norm:
                return True
            if len(palavras) >= 3:
                hits = sum(1 for p in palavras if p in obra_norm)
                if (hits / len(palavras)) >= 0.80:
                    return True
        return False

    # Sem seção de bibliografia: compara no texto inteiro apenas pelo início do título
    plano_norm = _normalizar_texto_plano(texto_plano)
    if not plano_norm:
        return False
    return len(tit_norm) >= 4 and tit_norm[:30].strip() in plano_norm


def blindar_fontes(
    fontes: list[Fonte],
    urls_grounding: dict[str, str],
    urls_plano: set[str],
    *,
    texto_plano: str | None = None,
) -> list[Fonte]:
    """Camada 2 (Whitelist): remove qualquer URL fabricada e valida obras 'plano_ensino' no texto do plano."""
    grounding_set = {_normalizar_url(u) or u for u in urls_grounding.keys()}
    plano_set = {_normalizar_url(u) or u for u in urls_plano}
    blindadas: list[Fonte] = []

    for f in fontes:
        url_orig = (f.url or "").strip().rstrip(".,;)") or None
        url_norm = _normalizar_url(f.url)
        url_busca = f.url_busca_biblioteca or gerar_url_busca_biblioteca(f.titulo)
        if f.tipo == "plano_ensino":
            if _obra_consta_no_plano(f.titulo, texto_plano):
                url_valida = url_orig if _url_permitida(url_norm, grounding_set, plano_set) else None
                blindadas.append(
                    Fonte(
                        titulo=f.titulo,
                        url=url_valida,
                        tipo="plano_ensino",
                        trecho_evidencia=f.trecho_evidencia,
                        status_biblioteca="plano_ensino",
                        url_busca_biblioteca=url_busca,
                    )
                )
            else:
                blindadas.append(
                    Fonte(
                        titulo=f"{f.titulo} (não encontrada no Plano de Ensino)",
                        url=None,
                        tipo="verificacao_manual",
                        trecho_evidencia=f.trecho_evidencia,
                        status_biblioteca="pendente_conferencia",
                        url_busca_biblioteca=url_busca,
                    )
                )
        elif f.tipo == "web_verificada":
            if _url_permitida(url_norm, grounding_set, plano_set):
                blindadas.append(
                    Fonte(
                        titulo=f.titulo or urls_grounding.get(url_norm, url_orig or url_norm),
                        url=url_orig,
                        tipo="web_verificada",
                        trecho_evidencia=f.trecho_evidencia,
                        status_biblioteca=f.status_biblioteca,
                        url_busca_biblioteca=url_busca,
                    )
                )
            else:
                # URL não veio do grounding real -> bloqueia e rebaixa para verificação manual
                blindadas.append(
                    Fonte(
                        titulo=f"{f.titulo} (fonte externa não confirmada pelo buscador)",
                        url=None,
                        tipo="verificacao_manual",
                        trecho_evidencia=f.trecho_evidencia,
                        status_biblioteca="pendente_conferencia",
                        url_busca_biblioteca=url_busca,
                    )
                )
        else:
            blindadas.append(
                Fonte(
                    titulo=f.titulo,
                    url=None,
                    tipo="verificacao_manual",
                    trecho_evidencia=f.trecho_evidencia,
                    status_biblioteca=f.status_biblioteca,
                    url_busca_biblioteca=url_busca,
                )
            )

    return blindadas


def blindar_alteracoes(
    alteracoes: list[AlteracaoSugerida],
    urls_grounding: dict[str, str],
    urls_plano: set[str],
    *,
    texto_plano: str | None = None,
) -> list[AlteracaoSugerida]:
    """Aplica whitelist nas referências de cada alteração e sinaliza abstenção quando necessário."""
    resultado: list[AlteracaoSugerida] = []
    for alt in alteracoes:
        refs = blindar_fontes(alt.referencias, urls_grounding, urls_plano, texto_plano=texto_plano)
        tem_fonte_comprovada = any(r.tipo in {"web_verificada", "plano_ensino"} for r in refs)
        if alt.categoria in {"desatualizado", "alinhamento_plano"} and not tem_fonte_comprovada:
            verificada = False
            if not refs:
                refs = [
                    Fonte(
                        titulo="Sem fonte externa verificada automaticamente — recomenda-se conferência do professor",
                        url=None,
                        tipo="verificacao_manual",
                    )
                ]
        else:
            verificada = alt.verificada and (tem_fonte_comprovada or alt.categoria in {"acessibilidade", "clareza"})

        resultado.append(
            AlteracaoSugerida(
                id=alt.id,
                categoria=alt.categoria,
                o_que_muda=alt.o_que_muda,
                para_o_que_muda=alt.para_o_que_muda,
                motivo=alt.motivo,
                referencias=refs,
                verificada=verificada,
            )
        )
    return resultado


def _extrair_json(texto: str) -> dict[str, Any]:
    """Extrai objeto JSON mesmo se vier envolvido em bloco markdown ```json."""
    limpo = texto.strip()
    if limpo.startswith("```"):
        limpo = re.sub(r"^```(?:json)?\s*", "", limpo, flags=re.IGNORECASE)
        limpo = re.sub(r"\s*```$", "", limpo)
    try:
        return json.loads(limpo)
    except json.JSONDecodeError:
        inicio = limpo.find("{")
        fim = limpo.rfind("}")
        if inicio != -1 and fim != -1 and fim > inicio:
            return json.loads(limpo[inicio : fim + 1])
        raise


def _chamar_gemini_com_grounding(
    conteudo: Any,
    *,
    usar_grounding: bool = True,
) -> tuple[str, dict[str, str]]:
    """Chama `ia.cliente()` respeitando `ia.config` (rótulo participante) e limite de tentativas."""
    cli = ia.cliente()
    modelo = ia.MODELOS["texto"]
    _ESTADO_BUSCA_LOCAL.fallback_sem_busca = False

    tentativas: list[dict[str, Any]] = []
    if usar_grounding:
        # H1: Google Search + response_mime_type="application/json" juntos retornam grounding_chunks=null no Vertex AI.
        # Mantemos a tentativa com busca SEM response_mime_type (_extrair_json extrai o JSON mesmo com texto ao redor).
        tentativas.append({"tools": [types.Tool(google_search=types.GoogleSearch())]})
    tentativas.append({"response_mime_type": "application/json"})

    ultimo_erro: Exception | None = None
    for opcoes in tentativas[:_MAX_TENTATIVAS_IA]:
        try:
            resp = cli.models.generate_content(
                model=modelo,
                contents=conteudo,
                config=ia.config(
                    temperature=0.2,
                    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                    **opcoes,
                ),
            )
            texto = ia.texto_da_resposta(resp)
            if not texto.strip():
                raise ValueError("Resposta vazia do Gemini.")
            usou_busca = "tools" in opcoes
            _ESTADO_BUSCA_LOCAL.fallback_sem_busca = bool(usar_grounding and not usou_busca)
            cands = getattr(resp, "candidates", None) or []
            meta0 = getattr(cands[0], "grounding_metadata", None) if cands else None
            n_chunks = len(getattr(meta0, "grounding_chunks", None) or []) if meta0 else 0
            n_supports = len(getattr(meta0, "grounding_supports", None) or []) if meta0 else 0
            logger.info(
                "Gemini respondeu na tentativa %s | grounding_chunks=%d | grounding_supports=%d",
                list(opcoes.keys()),
                n_chunks,
                n_supports,
            )
            if os.getenv("ATUALIZAAULA_SALVAR_GROUNDING") == "1":
                try:
                    dest_diag = Path(__file__).resolve().parent.parent / "saida" / "diagnostico_grounding.json"
                    dest_diag.parent.mkdir(parents=True, exist_ok=True)
                    meta_dump = (
                        meta0.model_dump(mode="json")
                        if meta0 is not None and hasattr(meta0, "model_dump")
                        else None
                    )
                    dest_diag.write_text(
                        json.dumps(
                            {
                                "tentativa_opcoes": list(opcoes.keys()),
                                "texto": texto,
                                "grounding_metadata": meta_dump,
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                except Exception as exc_save:
                    logger.warning("Falha ao salvar diagnostico_grounding.json: %s", exc_save)
            grounding = extrair_fontes_grounding(resp) if usou_busca else {}
            return texto, grounding
        except Exception as exc:
            ultimo_erro = exc
            logger.warning("Tentativa Gemini (%s) falhou: %s", list(opcoes.keys()), exc)
            continue

    raise RuntimeError(f"Falha ao consultar Gemini após tentativas limitadas: {ultimo_erro}")


# --------------------------------------------------------------------------- prompts


def _montar_prompt_lote(
    slides: list[SlideExtraido],
    alertas_mapa: dict[str, list[AlertaAcessibilidade]],
    plano_ensino: str | None,
    nivel_wcag: str = "AA",
) -> list[Any]:
    blocos_slides = []
    partes: list[Any] = []

    for s in slides:
        alertas = [f"[{a.severidade}] {a.tipo}: {a.mensagem}" for a in alertas_mapa.get(s.id, [])]
        imagens_info = [{"id": im.id, "alt_atual": im.alt} for im in s.imagens]
        blocos_slides.append(
            {
                "slide_id": s.id,
                "numero": s.numero,
                "titulo": s.titulo,
                "topicos": s.topicos,
                "notas": s.notas,
                "imagens": imagens_info,
                "alertas_acessibilidade_detectados": alertas,
            }
        )
        if s.origem == "pdf" and s.pagina_imagem_caminho:
            try:
                partes.append(ia.arquivo(s.pagina_imagem_caminho))
            except Exception:
                pass

    biblio = extrair_bibliografia_plano(plano_ensino)
    biblio_bloco = (
        "BIBLIOGRAFIA OFICIAL DO PLANO DE ENSINO (USE COMO REFERÊNCIA PRIMÁRIA):\n"
        + "\n".join(f"- {obra}" for obra in biblio)
        if biblio
        else "BIBLIOGRAFIA DO PLANO: Não identificada explicitamente em seção separada."
    )

    plano_bloco = (
        f"PLANO DE ENSINO VIGENTE:\n{plano_ensino[:8000]}\n\n{biblio_bloco}"
        if plano_ensino
        else "PLANO DE ENSINO: Não enviado (faça curadoria de atualidade factual, clareza e acessibilidade)."
    )

    perfil = obter_perfil(nivel_wcag)
    regras_wcag_bloco = _bloco_regras_wcag_prompt(perfil.nivel)

    instrucao = f"""Você é um curador acadêmico sênior da PUCPR auxiliando um professor universitário a revisar e atualizar seus slides de aula.

{plano_bloco}

{regras_wcag_bloco}

SLIDES DO DECK (JSON):
{json.dumps(blocos_slides, ensure_ascii=False, indent=2)}

REGRAS ESTRITAS (OBRIGATÓRIAS):
1. Tom respeitoso, pedagógico, objetivo, em português do Brasil.
2. PRIORIDADE DE REFERÊNCIAS — NUNCA invente dados, estatísticas, leis, datas, autores ou URLs:
   - SEMPRE priorize citar as obras listadas na BIBLIOGRAFIA OFICIAL DO PLANO DE ENSINO quando sustentarem o conteúdo (`tipo: "plano_ensino"`, `url: null`, colocando o título exato da obra em `titulo` e o trecho/unidade em `trecho_evidencia`).
   - Quando o conteúdo exigir atualização mais recente (leis, versões, normas pós-bibliografia), use a busca e cite APENAS URLs reais retornadas pela busca (`tipo: "web_verificada"`).
   - Se não encontrar fonte real verificável nem na bibliografia nem na busca, NÃO invente: marque `tipo: "verificacao_manual"`, `url: null` e `verificada: false`.
3. Para cada mudança sugerida no slide, crie um item em `alteracoes` explicando exatamente:
   - `id`: identificador curto (ex: "alt-s1-1")
   - `categoria`: "desatualizado" | "alinhamento_plano" | "acessibilidade" | "clareza"
   - `o_que_muda`: trecho exato original ("De")
   - `para_o_que_muda`: novo texto sugerido ("Para")
   - `motivo`: por que mudar
   - `referencias`: lista de fontes reais (`titulo`, `url`, `tipo`, `trecho_evidencia`)
   - `verificada`: true/false
4. `status_analise` deve ser um de: "ok", "desatualizado", "acessibilidade", "ambos".
   Se houver alertas de acessibilidade detectados, simplifique os tópicos sugeridos (máximo {perfil.max_topicos} tópicos concisos, até {perfil.max_palavras} palavras no slide) e sugira `alts_imagens` para imagens com `alt_atual` vazio.

Responda EXCLUSIVAMENTE em JSON válido no formato:
{{
  "resumo_parcial": "Resumo curto dos achados neste lote",
  "slides": [
    {{
      "slide_id": "s1",
      "status_analise": "ok|desatualizado|acessibilidade|ambos",
      "titulo_sugerido": "...",
      "topicos_sugeridos": ["..."],
      "notas_sugeridas": "...",
      "justificativa": "...",
      "alteracoes": [...],
      "fontes": [...],
      "alts_imagens": {{"img-s1-1": "descrição acessível"}},
      "termos_estrangeiros": ["termo em inglês se houver"]
    }}
  ]
}}"""

    partes.append(instrucao)
    return partes


def _montar_prompt_curadoria_plano(
    resumo_decks: list[dict[str, Any]],
    plano_ensino: str,
    escopo_analise: str = "plano_inteiro",
) -> str:
    if escopo_analise == "aula_unica":
        instrucao_escopo = """ESCOPO: APENAS ESTA AULA (AULA ÚNICA).
1. Identifique, pelo nome do arquivo e pelos títulos dos slides enviados, qual unidade/aula/RA específico do Plano de Ensino esta apresentação aborda.
2. Extraia APENAS os tópicos, subtópicos e objetivos do Plano de Ensino que pertencem a ESTA aula/unidade (entre 3 e 6 itens específicos desta aula).
3. NÃO cobre nem marque como "ausente" conteúdos que claramente pertencem a outras aulas ou unidades futuras do semestre!"""
    else:
        instrucao_escopo = """ESCOPO: DISCIPLINA INTEIRA (PLANO COMPLETO).
1. Extraia os principais tópicos/unidades de TODO o Plano de Ensino (entre 3 e 10 itens representativos da disciplina inteira)."""

    return f"""Você é um curador acadêmico da PUCPR auditando a cobertura de materiais de aula em relação ao Plano de Ensino vigente.

PLANO DE ENSINO VIGENTE:
{plano_ensino[:12000]}

RESUMO DOS SLIDES ENVIADOS (POR DECK):
{json.dumps(resumo_decks, ensure_ascii=False, indent=2)}

{instrucao_escopo}

TAREFA:
- Para cada item extraído dentro do escopo acima, classifique a cobertura nos slides enviados:
  - `status`: "coberto" (bem atendido), "parcial" (existe mas está incompleto ou desatualizado), "ausente" (deveria estar neste escopo, mas não aparece em nenhum slide).
  - `slides_relacionados`: lista no formato ["deck-1:s2", ...] (vazia se ausente).
  - `observacao`: explicação objetiva para o professor.
- Para itens "ausente" dentro do escopo (até no máximo 3), crie um `novo_slide` sugerido com `titulo`, `topicos` (3 a 4 bullets concisos), `notas`, `justificativa` e `referencias` (citando a Bibliografia/Plano de Ensino com `tipo: "plano_ensino"` e/ou fonte real da busca `tipo: "web_verificada"` — nunca invente URLs).

Responda EXCLUSIVAMENTE em JSON válido no formato:
{{
  "itens": [
    {{
      "id": "plano-1",
      "unidade": "Unidade X",
      "topico": "...",
      "status": "coberto|parcial|ausente",
      "slides_relacionados": ["deck-1:s1"],
      "observacao": "...",
      "slide_sugerido_id": null
    }}
  ],
  "novos_slides": [
    {{
      "unidade": "Unidade X",
      "topico": "...",
      "titulo": "...",
      "topicos": ["..."],
      "notas": "...",
      "justificativa": "...",
      "referencias": [{{"titulo": "...", "url": null, "tipo": "plano_ensino", "trecho_evidencia": "..."}}]
    }}
  ]
}}"""


# --------------------------------------------------------------------------- funções principais


def _status_valido(status_ia: str, tem_alertas_acess: bool, alteracoes: list[AlteracaoSugerida]) -> str:
    tem_desatualizado = any(a.categoria in {"desatualizado", "alinhamento_plano"} for a in alteracoes)
    if tem_desatualizado and tem_alertas_acess:
        return "ambos"
    if tem_desatualizado or status_ia == "desatualizado":
        return "desatualizado"
    if tem_alertas_acess or status_ia == "acessibilidade":
        return "acessibilidade"
    return "ok"


def _chamar_e_validar_json(
    prompt: str,
    schema_cls: type[BaseModel],
    *,
    usar_grounding: bool = True,
) -> tuple[Any, dict[str, str]]:
    """Chama Gemini e valida JSON contra `schema_cls`, tentando no máximo 1 nova chamada se vier JSON inválido."""
    ultimo_erro: Exception | None = None
    for tentativa in range(2):
        texto_resp, urls_grounding = _chamar_gemini_com_grounding(prompt, usar_grounding=usar_grounding)
        try:
            return schema_cls.model_validate(_extrair_json(texto_resp)), urls_grounding
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            ultimo_erro = exc
            logger.warning("Resposta JSON inválida da IA (tentativa %d/2): %s", tentativa + 1, exc)
    assert ultimo_erro is not None
    raise ultimo_erro


def analisar_deck(
    nome_arquivo: str,
    slides_extraidos: list[SlideExtraido],
    plano_ensino: str | None = None,
    deck_id: str = "deck-1",
    *,
    usar_grounding: bool = True,
    on_progress: Callable[[str, int], None] | None = None,
    nivel_wcag: str = "AA",
) -> DeckAnalise:
    """Audita acessibilidade e analisa um deck completo via Gemini com blindagem anti-alucinação."""
    perfil = obter_perfil(nivel_wcag)
    auditoria_por_nivel: dict[str, tuple[dict[str, list[AlertaAcessibilidade]], int]] = {
        nv: auditar_deck(slides_extraidos, perfil=nv) for nv in NIVEIS
    }
    alertas_mapa, score_antes = auditoria_por_nivel[perfil.nivel]
    nivel_atingido = calcular_nivel_atingido(slides_extraidos)
    urls_plano = extrair_urls_texto(plano_ensino)

    slides_analisados: list[SlideAnalise] = []
    resumos_lotes: list[str] = []
    algum_lote_sem_busca = False

    for i in range(0, len(slides_extraidos), _MAX_SLIDES_POR_LOTE):
        lote = slides_extraidos[i : i + _MAX_SLIDES_POR_LOTE]
        if on_progress:
            inicio_n = i + 1
            fim_n = i + len(lote)
            on_progress(f"Analisando slides {inicio_n}–{fim_n} de {len(slides_extraidos)} ({nome_arquivo})", i)
        prompt = _montar_prompt_lote(lote, alertas_mapa, plano_ensino, nivel_wcag=perfil.nivel)
        lote_falhou_motivo: str | None = None
        _ESTADO_BUSCA_LOCAL.fallback_sem_busca = False
        try:
            dados, urls_grounding = _chamar_e_validar_json(prompt, _LoteIASaida, usar_grounding=usar_grounding)
            if getattr(_ESTADO_BUSCA_LOCAL, "fallback_sem_busca", False):
                algum_lote_sem_busca = True
        except (json.JSONDecodeError, ValidationError, ValueError, RuntimeError) as exc:
            lote_falhou_motivo = "timeout" if isinstance(exc, RuntimeError) else "json"
            dados = _LoteIASaida(resumo_parcial="", slides=[])
            urls_grounding = {}

        if dados.resumo_parcial:
            resumos_lotes.append(dados.resumo_parcial)

        mapa_ia = {item.slide_id: item for item in dados.slides}

        for s in lote:
            item_ia = mapa_ia.get(s.id)
            alertas_slide = list(alertas_mapa.get(s.id, []))
            alertas_slide_por_nivel = {
                nv: list(auditoria_por_nivel[nv][0].get(s.id, [])) for nv in NIVEIS
            }
            original = s.to_slide_conteudo()

            if item_ia is None:
                lay = verificar_transbordo_slide(
                    original.titulo, original.topicos, tem_imagem=bool(original.imagens)
                )
                if lay.transborda:
                    al_lay = AlertaAcessibilidade(tipo="excesso_texto", severidade="media", mensagem=lay.mensagem)
                    alertas_slide.append(al_lay)
                    alertas_slide_por_nivel[perfil.nivel].append(al_lay)
                if lote_falhou_motivo == "timeout":
                    justif_fallback = "A IA não respondeu a tempo para este lote; revise este slide manualmente."
                elif lote_falhou_motivo == "json":
                    justif_fallback = "A IA não devolveu uma resposta válida para este lote; revise este slide manualmente."
                else:
                    justif_fallback = "Slide mantido sem alterações sugeridas pela IA."
                slides_analisados.append(
                    SlideAnalise(
                        id=s.id,
                        numero=s.numero,
                        eh_novo=False,
                        status_analise="acessibilidade" if alertas_slide else "ok",
                        original=original,
                        sugerido=original.model_copy(deep=True),
                        justificativa=justif_fallback,
                        alteracoes=[],
                        alertas_acessibilidade=alertas_slide,
                        alertas_por_nivel=alertas_slide_por_nivel,
                        fontes=[],
                    )
                )
                continue

            alts_blindadas = blindar_alteracoes(
                item_ia.alteracoes, urls_grounding, urls_plano, texto_plano=plano_ensino
            )
            alts_blindadas = _anexar_referencias_wcag_deterministicas(alts_blindadas, alertas_slide)
            fontes_blindadas = blindar_fontes(
                item_ia.fontes, urls_grounding, urls_plano, texto_plano=plano_ensino
            )
            aceitas_web = 0
            rebaixadas_web = 0
            for alt_orig, alt_bl in zip(item_ia.alteracoes, alts_blindadas):
                for r_orig, r_bl in zip(alt_orig.referencias, alt_bl.referencias):
                    if r_orig.tipo == "web_verificada":
                        if r_bl.tipo == "web_verificada":
                            aceitas_web += 1
                        else:
                            rebaixadas_web += 1
            for r_orig, r_bl in zip(item_ia.fontes, fontes_blindadas):
                if r_orig.tipo == "web_verificada":
                    if r_bl.tipo == "web_verificada":
                        aceitas_web += 1
                    else:
                        rebaixadas_web += 1
            if aceitas_web or rebaixadas_web:
                logger.info(
                    "Blindagem web [%s]: aceitas=%d rebaixadas=%d",
                    s.id,
                    aceitas_web,
                    rebaixadas_web,
                )

            imagens_sugeridas = []
            for img in original.imagens:
                novo_alt = item_ia.alts_imagens.get(img.id) or img.alt
                imagens_sugeridas.append(img.model_copy(update={"alt": novo_alt}))

            sugerido = SlideConteudo(
                titulo=item_ia.titulo_sugerido or original.titulo,
                topicos=item_ia.topicos_sugeridos or list(original.topicos),
                notas=item_ia.notas_sugeridas or original.notas,
                imagens=imagens_sugeridas,
                termos_estrangeiros=[t.strip() for t in item_ia.termos_estrangeiros if t and t.strip()],
            )

            # Item 2.5: verifica transbordo na proposta sugerida
            lay = verificar_transbordo_slide(
                sugerido.titulo, sugerido.topicos, tem_imagem=bool(sugerido.imagens)
            )
            if lay.transborda:
                al_lay = AlertaAcessibilidade(tipo="excesso_texto", severidade="media", mensagem=lay.mensagem)
                alertas_slide.append(al_lay)
                alertas_slide_por_nivel[perfil.nivel].append(al_lay)

            status_final = _status_valido(item_ia.status_analise, bool(alertas_slide), alts_blindadas)

            slides_analisados.append(
                SlideAnalise(
                    id=s.id,
                    numero=s.numero,
                    eh_novo=False,
                    status_analise=status_final,  # type: ignore[arg-type]
                    original=original,
                    sugerido=sugerido,
                    justificativa=item_ia.justificativa or "Análise concluída.",
                    alteracoes=alts_blindadas,
                    alertas_acessibilidade=alertas_slide,
                    alertas_por_nivel=alertas_slide_por_nivel,
                    fontes=fontes_blindadas,
                )
            )
        if on_progress:
            on_progress(f"Concluído lote até slide {i + len(lote)} de {len(slides_extraidos)}", i + len(lote))

    resumo_geral = " ".join(resumos_lotes).strip() or (
        f"Analisados {len(slides_analisados)} slides com score inicial de acessibilidade {score_antes}/100."
    )
    if algum_lote_sem_busca:
        resumo_geral = (
            f"{resumo_geral} A busca do Google não respondeu; as fontes web deste material precisam de conferência manual."
        ).strip()

    return DeckAnalise(
        deck_id=deck_id,
        nome_arquivo=nome_arquivo,
        resumo_geral=resumo_geral,
        lacunas_plano=[],
        score_acessibilidade_antes=score_antes,
        nivel_wcag_alvo=perfil.nivel,
        nivel_atingido=nivel_atingido,
        slides=slides_analisados,
    )


def auditar_cobertura_plano(
    decks: list[DeckAnalise],
    plano_ensino: str,
    *,
    usar_grounding: bool = True,
    escopo_analise: str = "plano_inteiro",
) -> CoberturaPlano | None:
    """Cruza os decks com o Plano de Ensino (aula única ou plano inteiro), monta CoberturaPlano e sugere novos slides."""
    urls_plano = extrair_urls_texto(plano_ensino)
    resumo_decks = [
        {
            "deck_id": d.deck_id,
            "nome_arquivo": d.nome_arquivo,
            "slides": [
                {
                    "id": s.id,
                    "numero": s.numero,
                    "titulo": s.sugerido.titulo,
                    "topicos": s.sugerido.topicos[:5],
                    "status": s.status_analise,
                }
                for s in d.slides
                if not s.eh_novo
            ],
        }
        for d in decks
    ]

    prompt = _montar_prompt_curadoria_plano(resumo_decks, plano_ensino, escopo_analise=escopo_analise)
    try:
        dados, urls_grounding = _chamar_e_validar_json(
            prompt, _CuradoriaPlanoIASaida, usar_grounding=usar_grounding
        )
    except (json.JSONDecodeError, ValidationError, ValueError, RuntimeError):
        if decks:
            aviso = "Aviso: a IA não devolveu uma resposta válida para a matriz de cobertura do Plano de Ensino; revise a cobertura manualmente."
            decks[0].resumo_geral = f"{decks[0].resumo_geral} {aviso}".strip()
        return None

    itens = list(dados.itens)
    ids_reais = {s.id for d in decks for s in d.slides}
    for item in itens:
        if item.slide_sugerido_id and item.slide_sugerido_id not in ids_reais:
            item.slide_sugerido_id = None

    deck_alvo = decks[0] if decks else None
    seq_novo = (len(deck_alvo.slides) + 1) if deck_alvo else 1

    for idx_novo, ns in enumerate(dados.novos_slides, start=1):
        if deck_alvo is None:
            break
        novo_id = f"s-novo-{idx_novo}"
        refs_blindadas = blindar_fontes(
            ns.referencias, urls_grounding, urls_plano, texto_plano=plano_ensino
        )
        if not refs_blindadas:
            refs_blindadas = [
                Fonte(
                    titulo=f"Plano de Ensino — {ns.unidade}",
                    url=None,
                    tipo="plano_ensino",
                    trecho_evidencia=ns.topico,
                    status_biblioteca="plano_ensino",
                )
            ]

        alt_nova = AlteracaoSugerida(
            id=f"alt-{novo_id}",
            categoria="alinhamento_plano",
            o_que_muda="(Conteúdo ausente nos slides enviados)",
            para_o_que_muda=f"Novo slide: {ns.titulo}",
            motivo=ns.justificativa,
            referencias=refs_blindadas,
            verificada=any(r.tipo in {"web_verificada", "plano_ensino"} for r in refs_blindadas),
        )

        deck_alvo.slides.append(
            SlideAnalise(
                id=novo_id,
                numero=seq_novo,
                eh_novo=True,
                status_analise="novo_slide",
                original=None,
                sugerido=SlideConteudo(
                    titulo=ns.titulo,
                    topicos=ns.topicos,
                    notas=ns.notas,
                    imagens=[],
                ),
                justificativa=ns.justificativa,
                alteracoes=[alt_nova],
                alertas_acessibilidade=[],
                fontes=refs_blindadas,
            )
        )
        deck_alvo.lacunas_plano.append(f"{ns.unidade}: {ns.topico}")
        seq_novo += 1

        # Vincula o novo slide ao item ausente correspondente (match por texto ou próximo ausente livre)
        vinculado = False
        for item in itens:
            if item.status == "ausente" and item.slide_sugerido_id is None:
                if ns.topico.lower()[:18] in item.topico.lower() or item.unidade.lower() == ns.unidade.lower():
                    item.slide_sugerido_id = novo_id
                    vinculado = True
                    break
        if not vinculado:
            for item in itens:
                if item.status == "ausente" and item.slide_sugerido_id is None:
                    item.slide_sugerido_id = novo_id
                    break

    total = len(itens)
    cobertos = sum(1 for i in itens if i.status == "coberto")
    parciais = sum(1 for i in itens if i.status == "parcial")
    ausentes = sum(1 for i in itens if i.status == "ausente")
    percentual = round(((cobertos + 0.5 * parciais) / total) * 100) if total > 0 else 100

    return CoberturaPlano(
        percentual_cobertura=percentual,
        total_itens=total,
        cobertos=cobertos,
        parciais=parciais,
        ausentes=ausentes,
        itens=itens,
    )


def analisar_materiais(
    decks_entrada: list[tuple[str, str, list[SlideExtraido]]],
    plano_ensino: str | None = None,
    sessao_id: str | None = None,
    *,
    usar_grounding: bool = True,
    escopo_analise: str = "plano_inteiro",
    on_progress: Callable[[str, int, int], None] | None = None,
    nivel_wcag: str = "AA",
) -> AnaliseResponse:
    """Pipeline completo da Pessoa 1: analisa 1+ decks e audita cobertura contra o Plano de Ensino."""
    sid = sessao_id or str(uuid.uuid4())[:8]
    plano_limpo = plano_ensino.strip() if plano_ensino and plano_ensino.strip() else None
    total_slides = max(1, sum(len(slides) for _, _, slides in decks_entrada))
    acumulado = 0

    decks_analisados: list[DeckAnalise] = []
    for deck_id, nome, slides in decks_entrada:
        base_acum = acumulado

        def _cb(etapa: str, feitos_no_deck: int) -> None:
            if on_progress:
                on_progress(etapa, base_acum + feitos_no_deck, total_slides)

        deck_res = analisar_deck(
            nome_arquivo=nome,
            slides_extraidos=slides,
            plano_ensino=plano_limpo,
            deck_id=deck_id,
            usar_grounding=usar_grounding,
            on_progress=_cb,
            nivel_wcag=nivel_wcag,
        )
        decks_analisados.append(deck_res)
        acumulado += len(slides)

    cobertura = None
    if plano_limpo and decks_analisados:
        if on_progress:
            msg_cob = (
                "Auditando cobertura desta aula no Plano de Ensino"
                if escopo_analise == "aula_unica"
                else "Auditando cobertura do Plano de Ensino completo"
            )
            on_progress(msg_cob, total_slides, total_slides)
        cobertura = auditar_cobertura_plano(
            decks_analisados,
            plano_limpo,
            usar_grounding=usar_grounding,
            escopo_analise=escopo_analise,
        )

    return AnaliseResponse(
        sessao_id=sid,
        tem_plano_ensino=bool(plano_limpo),
        cobertura_plano=cobertura,
        decks=decks_analisados,
    )


class _AquisicaoIASaida(BaseModel):
    onde_adquirir: str
    url_aquisicao: str | None = None
    justificativa_pedagogica: str


def gerar_solicitacao_aquisicao(
    req: SolicitacaoAquisicaoRequest,
    *,
    usar_grounding: bool = True,
) -> SolicitacaoAquisicaoResponse:
    """Gera ficha de solicitação de aquisição para a Biblioteca PUCPR com blindagem anti-alucinação."""
    prompt = f"""Você está ajudando um professor da PUCPR a preencher uma solicitação de aquisição de obra/referência que não consta na Biblioteca da PUCPR.

OBRA SOLICITADA: {req.titulo_obra}
AUTOR / INSTITUIÇÃO: {req.autor_ou_instituicao or "Não informado"}
UNIDADE DO PLANO DE ENSINO: {req.unidade_plano or "Não informada"}
MOTIVO DE USO EM AULA: {req.motivo_uso_aula or "Atualização de material didático"}
PLANO DE ENSINO (RESUMO): {req.plano_ensino_resumo[:2000] or "Não informado"}

REGRAS ESTRITAS:
1. Use a busca para encontrar onde adquirir/acessar oficialmente a obra (editora oficial, livraria acadêmica ou portal oficial).
2. NUNCA invente ISBN, preço ou URL. Só preencha `url_aquisicao` com uma URL real retornada pela busca; se não encontrar, deixe `url_aquisicao: null` e indique em `onde_adquirir` para conferir diretamente no site da editora/livraria.
3. Escreva `justificativa_pedagogica` clara, formal e direta (2 a 4 frases) explicando por que a obra é necessária para a disciplina e alinhada ao Plano de Ensino.

Responda EXCLUSIVAMENTE em JSON:
{{
  "onde_adquirir": "...",
  "url_aquisicao": "https://... ou null",
  "justificativa_pedagogica": "..."
}}"""

    texto_resp, urls_grounding = _chamar_gemini_com_grounding(prompt, usar_grounding=usar_grounding)
    dados = _AquisicaoIASaida.model_validate(_extrair_json(texto_resp))

    url_orig = (dados.url_aquisicao or "").strip().rstrip(".,;)") or None
    url_norm = _normalizar_url(url_orig)
    grounding_set = {_normalizar_url(u) or u for u in urls_grounding.keys()}
    url_valida = url_orig if _url_permitida(url_norm, grounding_set, set()) else None
    verificada = bool(url_valida)

    onde = dados.onde_adquirir.strip()
    if dados.url_aquisicao and not url_valida:
        onde += " (URL externa não confirmada pelo buscador — conferir link oficial antes de enviar)"

    texto_copiar = (
        f"SOLICITAÇÃO DE AQUISIÇÃO — BIBLIOTECA PUCPR\n"
        f"Obra: {req.titulo_obra}\n"
        f"Autor/Instituição: {req.autor_ou_instituicao or 'A confirmar'}\n"
        f"Unidade do Plano de Ensino: {req.unidade_plano or 'Conforme ementa vigente'}\n"
        f"Onde adquirir: {onde}\n"
        f"Link oficial: {url_valida or 'Conferir no site da editora'}\n\n"
        f"Justificativa pedagógica:\n{dados.justificativa_pedagogica.strip()}"
    )

    return SolicitacaoAquisicaoResponse(
        titulo_obra=req.titulo_obra,
        onde_adquirir=onde,
        url_aquisicao=url_valida,
        justificativa_pedagogica=dados.justificativa_pedagogica.strip(),
        verificada=verificada,
        texto_pronto_copiar=texto_copiar,
    )


_PROMPT_INSTRUCAO_RE = re.compile(
    r"\b(?:crie|gere|fa[çc]a|monte|elabore|escreva|prepare|construa)\s+(?:uma?\s+)?(?:aula|apresenta[çc][ãa]o|deck|slides?)\b",
    re.IGNORECASE,
)


def _parece_prompt_ou_invalido(candidato: str, prompt_usuario: str) -> bool:
    """Retorna True se o título parece ser o prompt/instrução do usuário ou ultrapassa 80 chars."""
    cand = (candidato or "").strip()
    if not cand or len(cand) > 80:
        return True
    p_norm = re.sub(r"\s+", " ", (prompt_usuario or "").strip().lower())
    c_norm = re.sub(r"\s+", " ", cand.lower())
    if p_norm and (c_norm == p_norm or (len(p_norm) >= 24 and p_norm[:24] in c_norm)):
        return True
    if _PROMPT_INSTRUCAO_RE.search(cand):
        return True
    return False


def extrair_titulo_tema_do_plano(
    tema_aula: str,
    plano_ensino: str,
    *,
    titulo_ia: str = "",
    nome_materia: str = "",
) -> str:
    """Extrai um título limpo (<= 80 chars) do Plano de Ensino ou da IA, nunca usando o prompt como fallback."""
    # 1) Se a IA devolveu um título válido (curto, não é prompt), usa-o
    if titulo_ia and not _parece_prompt_ou_invalido(titulo_ia, tema_aula):
        return titulo_ia.strip()

    # 2) Busca no Plano de Ensino uma linha de TE/Unidade/Tema correspondente ao tema pedido
    linhas_plano = [l.strip() for l in (plano_ensino or "").splitlines() if l.strip()]
    m_cod = re.search(r"\b(TE\s*[-–:]?\s*\d+|Unidade\s+\d+|Aula\s+\d+)\b", tema_aula or "", re.IGNORECASE)
    if m_cod:
        cod_norm = re.sub(r"[\s\-–:]+", "", m_cod.group(1)).lower()
        for linha in linhas_plano:
            linha_norm = re.sub(r"[\s\-–:]+", "", linha).lower()
            if cod_norm in linha_norm and 6 <= len(linha) <= 95:
                limpa = re.sub(r"^[\-\•\*\s]+", "", linha).strip()
                if len(limpa) > 80:
                    limpa = limpa[:77].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
                return limpa

    # 3) Tenta limpar o tema_aula caso seja um nome curto real (ex.: "TE3 – Análise de Requisitos")
    tema_limpo = (tema_aula or "").strip()
    if tema_limpo and not _PROMPT_INSTRUCAO_RE.search(tema_limpo) and len(tema_limpo) <= 80:
        return tema_limpo

    # 4) Se o usuário escreveu um prompt longo ("Crie uma aula sobre X"), extrai apenas o assunto após "sobre/de/para"
    m_sobre = re.search(r"\b(?:sobre|de|para)\s+([^.;!\n]{4,70})", tema_limpo, re.IGNORECASE)
    if m_sobre:
        assunto = m_sobre.group(1).strip(" ,;:-")
        if assunto and not _PROMPT_INSTRUCAO_RE.search(assunto):
            return assunto[:1].upper() + assunto[1:]

    # 5) Primeira linha de TE/Unidade do plano de ensino ou nome da matéria (NUNCA o prompt!)
    for linha in linhas_plano:
        if re.match(r"^(?:TE\s*\d+|Unidade\s+\d+|Tema\s+\d+)\b", linha, re.IGNORECASE):
            limpa = linha[:77].rsplit(" ", 1)[0] + "…" if len(linha) > 80 else linha
            return limpa
    return (nome_materia or "Apresentação de Aula").strip()[:80]


class _SlideGeradoIA(BaseModel):
    titulo: str
    topicos: list[str] = Field(default_factory=list)
    notas: str = ""
    referencias: list[Fonte] = Field(default_factory=list)
    termos_estrangeiros: list[str] = Field(default_factory=list)


class _DeckNovoIASaida(BaseModel):
    titulo_apresentacao: str = ""
    resumo_geral: str = ""
    slides: list[_SlideGeradoIA] = Field(default_factory=list)


def gerar_apresentacao_do_plano(
    tema_aula: str,
    plano_ensino: str,
    *,
    nome_materia: str = "",
    sessao_id: str | None = None,
    usar_grounding: bool = True,
    on_progress: Callable[[str, int, int], None] | None = None,
    nivel_wcag: str = "AA",
) -> AnaliseResponse:
    """Itens 4, 5 e 6: Gera um deck novo aprofundado (8–12 slides) com RAs/IDs, conceitos,
    exemplos práticos, atividade, bibliografia real do plano e notas detalhadas do apresentador."""
    perfil = obter_perfil(nivel_wcag)
    sid = sessao_id or str(uuid.uuid4())[:8]
    if on_progress:
        on_progress("Lendo Plano de Ensino e extraindo bibliografia", 1, 10)
    biblio = extrair_bibliografia_plano(plano_ensino)
    urls_plano = extrair_urls_texto(plano_ensino)
    biblio_txt = "\n".join(f"- {b}" for b in biblio) if biblio else "(extrair do plano acima)"

    regras_wcag_bloco = _bloco_regras_wcag_prompt(perfil.nivel)

    prompt = f"""Você é um professor universitário e curador acadêmico sênior da PUCPR criando uma apresentação didática NOVA, aprofundada e pronta para uma aula universitária completa.

MATÉRIA: {nome_materia or "Disciplina universitária PUCPR"}
AULA / TEMA SOLICITADO: {tema_aula}

{regras_wcag_bloco}

PLANO DE ENSINO VIGENTE:
{plano_ensino[:12000]}

BIBLIOGRAFIA DO PLANO DE ENSINO (FONTE OBRIGATÓRIA — NÃO INVENTE OBRAS):
{biblio_txt}

ESTRUTURA OBRIGATÓRIA (crie entre 8 e 12 slides bem distribuídos, sem lotar um único slide):
- Slide 1: Capa da aula (título da aula, matéria e contexto no semestre).
- Slide 2: Objetivos de Aprendizagem citando literalmente os RAs / IDs e competências correspondentes do Plano de Ensino.
- Slides 3 a 8 (ou 9): Desenvolvimento aprofundado dos conceitos da ementa para esta aula:
  * Cada slide deve abordar UM subconceito claro com explicação substancial e/ou exemplo prático real do domínio.
  * Máximo de {min(4, perfil.max_topicos)} tópicos objetivos por slide (até {min(65, perfil.max_palavras)} palavras no slide, sem marcadores "•" ou "-" digitados no início do texto) para caber em fonte 22–24pt sem transbordar.
  * Distribua o conteúdo em mais slides em vez de condensar tudo em um só.
- Penúltimo slide: Atividade prática estruturada para a turma (objetivo, passos, tempo sugerido e critério de entrega).
- Último slide: Referências bibliográficas da aula usando exclusivamente obras reais presentes na Bibliografia do Plano de Ensino.

REGRAS ESTRITAS:
1. NÃO invente conteúdo, estatísticas, autores, obras ou URLs. Baseie tudo no Plano de Ensino e na bibliografia indicada nele (`tipo: "plano_ensino"`, `url: null`).
2. Preencha `notas` de CADA slide com uma explicação detalhada para o professor (3 a 5 frases: roteiro de fala, conexões conceituais, exemplo extra e citação da obra da bibliografia).
3. NÃO coloque marcadores ("•", "-", "*") no início das strings de `topicos`.

Responda EXCLUSIVAMENTE em JSON válido:
{{
  "titulo_apresentacao": "Título limpo e curto da aula (ex.: TE3 – Análise de Requisitos, máximo 70 caracteres)",
  "resumo_geral": "Apresentação aprofundada criada para ...",
  "slides": [
    {{
      "titulo": "...",
      "topicos": ["Tópico 1 completo e objetivo", "Tópico 2..."],
      "notas": "Explicação detalhada para o professor falar em sala, citando a bibliografia do plano.",
      "referencias": [{{"titulo": "...", "url": null, "tipo": "plano_ensino", "trecho_evidencia": "..."}}],
      "termos_estrangeiros": ["termo em inglês se houver"]
    }}
  ]
}}"""

    if on_progress:
        on_progress("Gerando estrutura e conteúdo aprofundado com Gemini", 3, 10)
    try:
        dados, urls_grounding = _chamar_e_validar_json(
            prompt, _DeckNovoIASaida, usar_grounding=usar_grounding
        )
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise RuntimeError(
            "A IA não devolveu uma resposta válida para gerar a apresentação. Tente novamente em instantes."
        ) from exc

    titulo_deck_limpo = extrair_titulo_tema_do_plano(
        tema_aula, plano_ensino, titulo_ia=dados.titulo_apresentacao, nome_materia=nome_materia
    )

    total_gerados = max(1, len(dados.slides))
    slides_out: list[SlideAnalise] = []
    num_slide = 1
    for idx, sg in enumerate(dados.slides, start=1):
        if on_progress:
            on_progress(f"Verificando layout e fontes do slide {idx} de {total_gerados}", idx, total_gerados)
        refs = blindar_fontes(
            sg.referencias, urls_grounding, urls_plano, texto_plano=plano_ensino
        )
        # Valida título de cada slide: nunca pode ser igual ao prompt ou > 80 chars
        tit_slide_limpo = sg.titulo.strip()
        if _parece_prompt_ou_invalido(tit_slide_limpo, tema_aula):
            tit_slide_limpo = titulo_deck_limpo if idx == 1 else f"{titulo_deck_limpo} — Parte {idx}"
        # Valida notas para nunca ecoar o prompt literalmente
        notas_limpas = (sg.notas or "").strip()
        if _parece_prompt_ou_invalido(notas_limpas, tema_aula) and len(notas_limpas) <= len(tema_aula) + 15:
            notas_limpas = ""

        # Item 4: Divide automaticamente slides densos de forma equilibrada sem pedir aprovação
        blocos, fonte_efetiva = dividir_topicos_equilibrado(
            sg.topicos, LARGURA_CORPO_SEM_IMG_IN, ALTURA_CORPO_IN, 24
        )
        total_partes = len(blocos)
        for p_idx, topicos_parte in enumerate(blocos, start=1):
            tit_parte = formatar_titulo_parte(tit_slide_limpo, p_idx, total_partes)
            # Item 1 (v9): Recalcula layout na caixa recomendada; slides divididos começam com status limpo
            lay = verificar_transbordo_slide(tit_parte, topicos_parte, tamanho_corpo_pt=24)
            alertas = (
                [AlertaAcessibilidade(tipo="excesso_texto", severidade="media", mensagem=lay.mensagem)]
                if (total_partes == 1 and lay.transborda and lay.sugerir_dividir)
                else []
            )
            justif = f"Slide gerado a partir do Plano de Ensino para '{titulo_deck_limpo}'."
            if total_partes > 1:
                justif = f"Dividido automaticamente em {total_partes} slides · {justif}"
            slides_out.append(
                SlideAnalise(
                    id=f"s{num_slide}",
                    numero=num_slide,
                    eh_novo=True,
                    status_analise="acessibilidade" if alertas else "ok",
                    original=None,
                    sugerido=SlideConteudo(
                        titulo=tit_parte,
                        topicos=topicos_parte,
                        notas=notas_limpas,
                        imagens=[],
                        termos_estrangeiros=[t.strip() for t in sg.termos_estrangeiros if t and t.strip()],
                    ),
                    justificativa=justif,
                    alteracoes=[],
                    alertas_acessibilidade=alertas,
                    fontes=refs,
                )
            )
            num_slide += 1

    nome_arq = re.sub(r"[^\w\-]+", "_", titulo_deck_limpo)[:48].strip("_") or "Nova_Apresentacao"
    deck = DeckAnalise(
        deck_id="deck-1",
        nome_arquivo=f"{nome_arq}.pptx",
        resumo_geral=dados.resumo_geral or f"Apresentação criada com {len(slides_out)} slides para '{titulo_deck_limpo}'.",
        lacunas_plano=[],
        score_acessibilidade_antes=100,
        nivel_wcag_alvo=perfil.nivel,
        nivel_atingido=None,
        slides=slides_out,
    )

    return AnaliseResponse(
        sessao_id=sid,
        tem_plano_ensino=True,
        tem_arquivo_base=False,
        cobertura_plano=None,
        decks=[deck],
    )


class _SlideDivididoIA(BaseModel):
    titulo_1: str
    topicos_1: list[str]
    notas_1: str = ""
    termos_estrangeiros_1: list[str] = Field(default_factory=list)
    titulo_2: str
    topicos_2: list[str]
    notas_2: str = ""
    termos_estrangeiros_2: list[str] = Field(default_factory=list)


def _dividir_slide_deterministico(titulo: str, topicos: list[str], notas: str) -> tuple[SlideConteudo, SlideConteudo]:
    titulo_limpo = (titulo or "Slide").strip()
    itens = [t.strip() for t in topicos if t and t.strip()]

    if len(itens) >= 2:
        meio = max(1, (len(itens) + 1) // 2)
        p1, p2 = itens[:meio], itens[meio:]
    elif len(itens) == 1:
        partes = [p.strip() for p in re.split(r"(?<=[.;!?])\s+", itens[0]) if p.strip()]
        if len(partes) >= 2:
            meio = (len(partes) + 1) // 2
            p1, p2 = [" ".join(partes[:meio])], [" ".join(partes[meio:])]
        else:
            p1, p2 = [itens[0]], ["Continuação e discussão em sala"]
    else:
        p1, p2 = ["Conceito principal"], ["Aplicação e exemplos"]

    return (
        SlideConteudo(titulo=f"{titulo_limpo} (1/2)", topicos=p1, notas=notas),
        SlideConteudo(titulo=f"{titulo_limpo} (2/2)", topicos=p2, notas=""),
    )


def dividir_slide_em_dois(req: DividirSlideRequest, *, nivel_wcag: str = "AA") -> DividirSlideResponse:
    """Divide um slide muito denso em 2 slides equilibrados via Gemini (com fallback determinístico)."""
    perfil = obter_perfil(nivel_wcag or req.nivel_wcag)
    regras_wcag_bloco = _bloco_regras_wcag_prompt(perfil.nivel)
    topicos_limpos = [t.strip() for t in req.topicos if t and t.strip()]
    prompt = (
        "Você é um designer instrucional da PUCPR. Divida o conteúdo abaixo em EXATAMENTE 2 slides "
        f"equilibrados e legíveis para projeção em sala de aula (máximo {min(4, perfil.max_topicos)} tópicos curtos e até {perfil.max_palavras} palavras por slide).\n"
        f"{regras_wcag_bloco}\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "- NÃO invente dados, estatísticas, autores, datas ou URLs.\n"
        "- Apenas reorganize e torne mais concisos os tópicos já fornecidos.\n"
        "- Dê títulos claros indicando a sequência (ex.: '(1/2)' e '(2/2)' ou subtítulos fiéis).\n\n"
        f"Título original: {req.titulo}\n"
        f"Tópicos:\n- " + ("\n- ".join(topicos_limpos) if topicos_limpos else "(sem tópicos)") + "\n"
        f"Notas do apresentador: {req.notas or '(nenhuma)'}"
    )

    try:
        resp = ia.cliente().models.generate_content(
            model=ia.MODELOS["texto"],
            contents=prompt,
            config=ia.config(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=_SlideDivididoIA,
                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
            ),
        )
        dados = _SlideDivididoIA.model_validate_json(ia.texto_da_resposta(resp))
        if dados.topicos_1 and dados.topicos_2:
            return DividirSlideResponse(
                parte_1=SlideConteudo(
                    titulo=dados.titulo_1.strip() or f"{req.titulo} (1/2)",
                    topicos=[t.strip() for t in dados.topicos_1 if t.strip()],
                    notas=dados.notas_1.strip(),
                    termos_estrangeiros=[t.strip() for t in dados.termos_estrangeiros_1 if t and t.strip()],
                ),
                parte_2=SlideConteudo(
                    titulo=dados.titulo_2.strip() or f"{req.titulo} (2/2)",
                    topicos=[t.strip() for t in dados.topicos_2 if t.strip()],
                    notas=dados.notas_2.strip(),
                    termos_estrangeiros=[t.strip() for t in dados.termos_estrangeiros_2 if t and t.strip()],
                ),
                usou_ia=True,
            )
    except Exception:
        pass

    p1, p2 = _dividir_slide_deterministico(req.titulo, topicos_limpos, req.notas)
    return DividirSlideResponse(parte_1=p1, parte_2=p2, usou_ia=False)
