"""Geração do Relatório de Curadoria e Conformidade WCAG em Markdown e HTML."""

from html import escape

from app.cores_acessiveis import NIVEL_PADRAO, normalizar_nivel_wcag
from app.gerador_pptx import _formatar_lista_slides_ref

try:
    from app.acessibilidade import CRITERIOS_WCAG as _CRITERIOS_EXT
except Exception:
    _CRITERIOS_EXT = None

_CRITERIOS_FALLBACK: list[dict[str, str]] = [
        {
            "codigo": "1.1.1",
            "nome": "Conteúdo não textual (alt-text em imagens)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.3.1",
            "nome": "Informações e relações (títulos e listas reais)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.3.2",
            "nome": "Sequência com significado (ordem de leitura no spTree)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.4.1",
            "nome": "Uso de cor (não depender apenas da cor para transmitir sentido)",
            "nivel": "A",
            "verificacao": "manual",
            "checklist": "Conferir se gráficos, tabelas e destaques não dependem apenas de cor para diferenciar categorias.",
        },
        {
            "codigo": "2.1.1",
            "nome": "Teclado (navegação interativa de formulários/controles)",
            "nivel": "A",
            "verificacao": "nao_se_aplica",
            "checklist": "",
        },
        {
            "codigo": "2.4.2",
            "nome": "Página com título (todos os slides com placeholder de título)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "2.4.4",
            "nome": "Finalidade do link (hyperlinks com texto descritivo)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "3.1.1",
            "nome": "Idioma da página (lang='pt-BR' e metadados do arquivo)",
            "nivel": "A",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.4.3",
            "nome": "Contraste mínimo (4,5:1 texto normal / 3:1 texto grande)",
            "nivel": "AA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.4.4",
            "nome": "Redimensionamento / legibilidade de texto (fonte mínima >= 18pt)",
            "nivel": "AA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.4.5",
            "nome": "Imagens de texto (evitar texto embutido em imagens)",
            "nivel": "AA",
            "verificacao": "manual",
            "checklist": "Verificar se diagramas e capturas de tela com texto possuem transcrição ou descrição completa no alt-text/notas.",
        },
        {
            "codigo": "1.4.12",
            "nome": "Espaçamento de texto (entrelinha e espaço entre parágrafos)",
            "nivel": "AA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "3.1.2",
            "nome": "Idioma de partes (termos estrangeiros)",
            "nivel": "AA",
            "verificacao": "manual",
            "checklist": "Sinalizar ou contextualizar expressões longas em outro idioma (ex.: citações em inglês) durante a exposição.",
        },
        {
            "codigo": "1.4.6",
            "nome": "Contraste aprimorado (7:1 texto normal / 4,5:1 texto grande)",
            "nivel": "AAA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "1.4.8",
            "nome": "Apresentação visual (alinhamento à esquerda, <=80 chars/linha, densidade)",
            "nivel": "AAA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "2.4.10",
            "nome": "Cabeçalhos de seção (slides divisores e seções nativas)",
            "nivel": "AAA",
            "verificacao": "automatico",
            "checklist": "",
        },
        {
            "codigo": "3.1.5",
            "nome": "Nível de leitura (linguagem clara e objetiva)",
            "nivel": "AAA",
            "verificacao": "manual",
            "checklist": "Revisar se siglas, jargões técnicos e fórmulas têm explicação clara para o perfil da turma.",
        },
]


def _normalizar_criterios_wcag(
    ext: object,
    fallback: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Normaliza CRITERIOS_WCAG externo (dict[str, CriterioWCAG] ou list[dict]) e completa com fallback."""
    fallback_por_cod = {c["codigo"]: c for c in fallback}
    resultado: list[dict[str, str]] = []
    vistos: set[str] = set()

    itens = list(ext.values()) if isinstance(ext, dict) else (list(ext) if isinstance(ext, (list, tuple)) else [])
    for item in itens:
        if isinstance(item, dict):
            codigo = str(item.get("codigo") or item.get("id") or "").strip()
            nome = str(item.get("nome") or item.get("nome_pt") or "").strip()
            nivel = str(item.get("nivel") or "A").strip().upper()
            verif_raw = str(item.get("verificacao") or "automatico").strip().lower()
            se_aplica = item.get("se_aplica_a_slides", True)
            checklist = str(item.get("checklist") or "").strip()
        else:
            codigo = str(getattr(item, "id", None) or getattr(item, "codigo", "") or "").strip()
            nome = str(getattr(item, "nome_pt", None) or getattr(item, "nome", "") or "").strip()
            nivel = str(getattr(item, "nivel", "A") or "A").strip().upper()
            verif_raw = str(getattr(item, "verificacao", "automatico") or "automatico").strip().lower()
            se_aplica = getattr(item, "se_aplica_a_slides", True)
            checklist = str(getattr(item, "checklist", "") or "").strip()

        if not codigo or codigo in vistos:
            continue
        if se_aplica is False or verif_raw == "nao_se_aplica":
            verif = "nao_se_aplica"
        elif verif_raw in ("automatica", "automatico", "ia"):
            verif = "automatico"
        else:
            verif = "manual"

        fb = fallback_por_cod.get(codigo)
        if not checklist and fb:
            checklist = fb.get("checklist", "")
        resultado.append(
            {
                "codigo": codigo,
                "nome": nome or (fb["nome"] if fb else codigo),
                "nivel": nivel,
                "verificacao": verif,
                "checklist": checklist,
            }
        )
        vistos.add(codigo)

    for fb in fallback:
        if fb["codigo"] not in vistos:
            resultado.append(dict(fb))
            vistos.add(fb["codigo"])

    return resultado


CRITERIOS_WCAG: list[dict[str, str]] = _normalizar_criterios_wcag(_CRITERIOS_EXT, _CRITERIOS_FALLBACK)

_ORDEM_NIVEIS = {"A": 1, "AA": 2, "AAA": 3}

_MAPA_TIPO_ALERTA_CRITERIOS: dict[str, list[str]] = {
    "sem_alt_text": ["1.1.1"],
    "contraste": ["1.4.3", "1.4.6"],
    "fonte_pequena": ["1.4.4"],
    "sem_titulo": ["2.4.2"],
    "excesso_texto": ["1.4.8"],
    "visual": ["1.4.1"],
}


def _normalizar_dados_relatorio(dados: dict) -> dict:
    """Aceita tanto o dicionário direto de relatório quanto um JSON de análise (`resposta_exemplo.json`)."""
    if "slides" in dados or "decks" not in dados:
        return dados

    decks = dados.get("decks") or []
    deck0 = decks[0] if decks else {}
    slides_norm: list[dict] = []
    alertas_extraidos: list[dict] = []

    for sl in deck0.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        sug = sl.get("sugerido") or {}
        orig = sl.get("original") or {}
        titulo_sl = str(sl.get("titulo") or sug.get("titulo") or orig.get("titulo") or "Slide")
        alertas_sl = sl.get("alertas_acessibilidade") or []
        for al in alertas_sl:
            if isinstance(al, dict):
                al_copia = dict(al)
                al_copia.setdefault("slide", titulo_sl)
                alertas_extraidos.append(al_copia)
            elif al:
                alertas_extraidos.append({"mensagem": str(al), "slide": titulo_sl})
        slides_norm.append(
            {
                "titulo": titulo_sl,
                "decisao": sl.get("decisao") or "aprovado",
                "alteracoes": sl.get("alteracoes") or [],
                "referencias": sl.get("fontes") or sl.get("referencias") or [],
                "alertas_acessibilidade": alertas_sl,
            }
        )

    return {
        "titulo": str(dados.get("titulo") or f"Relatório de Curadoria — {deck0.get('nome_arquivo') or 'Lúmen'}"),
        "tema": str(dados.get("tema") or "academico_pucpr"),
        "nivel_wcag": str(dados.get("nivel_wcag") or NIVEL_PADRAO),
        "matriz_cobertura": dados.get("matriz_cobertura") or dados.get("cobertura_plano") or {},
        "slides": slides_norm,
        "alertas_acessibilidade": dados.get("alertas_acessibilidade") or alertas_extraidos,
        "solicitacoes_aquisicao": dados.get("solicitacoes_aquisicao") or [],
    }


def _coletar_alertas_por_criterio(dados: dict) -> dict[str, list[str]]:
    """Agrupa alertas recebidos por código de critério WCAG (aceitando campo `criterio`, `tipo` ou texto)."""
    por_criterio: dict[str, list[str]] = {}

    def _registrar(cod: str, msg: str) -> None:
        if not cod:
            return
        lista = por_criterio.setdefault(cod.strip(), [])
        if msg and msg not in lista:
            lista.append(msg)

    todos_alertas: list = list(dados.get("alertas_acessibilidade") or [])
    for sl in dados.get("slides") or []:
        if isinstance(sl, dict):
            for al in sl.get("alertas_acessibilidade") or []:
                todos_alertas.append(al)

    for al in todos_alertas:
        if isinstance(al, dict):
            msg = str(al.get("mensagem") or al.get("descricao") or al.get("tipo") or "").strip()
            crit = str(al.get("criterio") or "").strip()
            if crit:
                _registrar(crit, msg)
                continue
            tipo = str(al.get("tipo") or "").strip().lower()
            for c in _MAPA_TIPO_ALERTA_CRITERIOS.get(tipo, []):
                _registrar(c, msg)
        elif isinstance(al, str) and al.strip():
            txt = al.strip()
            low = txt.lower()
            if "contraste" in low:
                _registrar("1.4.3", txt)
                _registrar("1.4.6", txt)
            if "alt-text" in low or "texto alternativo" in low:
                _registrar("1.1.1", txt)
            if "fonte" in low and ("pequena" in low or "18pt" in low or "14pt" in low):
                _registrar("1.4.4", txt)
            if "sem título" in low or "sem titulo" in low:
                _registrar("2.4.2", txt)
            if "denso" in low or "excesso" in low or "palavras" in low:
                _registrar("1.4.8", txt)

    return por_criterio


def montar_tabela_conformidade_wcag(
    dados: dict,
    *,
    nivel_wcag: str | None = None,
) -> tuple[str, list[dict[str, str]], list[dict[str, str]], str]:
    """Monta a tabela de conformidade WCAG a partir de CRITERIOS_WCAG + alertas recebidos.

    Retorna: (nivel_normalizado, linhas_tabela, checklist_manual, frase_honesta).
    """
    nivel = normalizar_nivel_wcag(nivel_wcag or dados.get("nivel_wcag"))
    max_ord = _ORDEM_NIVEIS[nivel]
    alertas_por_crit = _coletar_alertas_por_criterio(dados)

    linhas: list[dict[str, str]] = []
    checklist: list[dict[str, str]] = []
    tem_nao_atende_auto = False

    for crit in CRITERIOS_WCAG:
        c_nivel = str(crit.get("nivel") or "A").strip().upper()
        if _ORDEM_NIVEIS.get(c_nivel, 1) > max_ord:
            continue

        codigo = str(crit.get("codigo") or "").strip()
        nome = str(crit.get("nome") or "").strip()
        verif = str(crit.get("verificacao") or "automatico").strip().lower()
        dica = str(crit.get("checklist") or "").strip()
        msgs_alerta = alertas_por_crit.get(codigo) or []

        if verif == "nao_se_aplica":
            status = "Não se aplica"
            detalhe = "Critério não aplicável a slides estáticos."
        elif msgs_alerta:
            status = "Não atende"
            detalhe = "; ".join(msgs_alerta[:3])
            if verif == "automatico":
                tem_nao_atende_auto = True
        elif verif == "manual":
            status = "Verificar manualmente"
            detalhe = dica or "Requer conferência manual do professor."
            checklist.append({"codigo": codigo, "nome": nome, "orientacao": detalhe})
        else:
            status = "Atende"
            detalhe = "Nenhum alerta detectado na verificação automática."

        linhas.append(
            {
                "codigo": codigo,
                "nome": nome,
                "nivel": c_nivel,
                "status": status,
                "detalhe": detalhe,
            }
        )

    if not tem_nao_atende_auto:
        frase = (
            f"Este material atende aos critérios verificáveis automaticamente para o nível {nivel}. "
            "Critérios marcados como 'Verificar manualmente' exigem conferência do professor."
        )
    else:
        frase = (
            f"Foram identificados alertas em critérios verificáveis automaticamente para o nível {nivel}. "
            f"Após aplicar as correções sugeridas na exportação, o material atende aos critérios verificáveis automaticamente para o nível {nivel}."
        )

    return nivel, linhas, checklist, frase


def _escapar_celula_md(texto: str) -> str:
    return (texto or "-").replace("|", "\\|").replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip() or "-"


def _coletar_indice_e_pendencias(slides: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa referências comprovadas (Índice de referências) e pendências manuais."""
    ordem_idx: list[str] = []
    mapa_idx: dict[str, dict] = {}
    pendencias: list[dict] = []
    pend_vistos: set[tuple[int, str]] = set()

    for idx_s, slide in enumerate(slides, start=1):
        decisao_s = str(slide.get("decisao") or "aprovado").strip().lower()
        if decisao_s != "aprovado":
            continue
        st_titulo = str(slide.get("titulo") or f"Slide {idx_s}")
        alteracoes = slide.get("alteracoes") or []
        achou_pendencia_slide = False

        def _processar_ref(ref, contexto: str = "") -> None:
            nonlocal achou_pendencia_slide
            if isinstance(ref, dict):
                titulo = str(ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
                url = str(ref.get("url") or "").strip()
                tipo = str(ref.get("tipo") or "").strip()
                if tipo == "verificacao_manual":
                    achou_pendencia_slide = True
                    desc = f"{titulo} ({contexto})" if contexto else titulo
                    chave_p = (idx_s, desc.lower())
                    if chave_p not in pend_vistos:
                        pend_vistos.add(chave_p)
                        pendencias.append({"slide": idx_s, "slide_titulo": st_titulo, "descricao": desc})
                    return
                chave = f"{titulo.lower()}|{url.lower()}"
                if chave not in mapa_idx:
                    ordem_idx.append(chave)
                    mapa_idx[chave] = {"titulo": titulo, "url": url, "tipo": tipo, "slides": []}
                if idx_s not in mapa_idx[chave]["slides"]:
                    mapa_idx[chave]["slides"].append(idx_s)
            else:
                texto = str(ref).strip()
                if not texto:
                    return
                chave = texto.lower()
                if chave not in mapa_idx:
                    ordem_idx.append(chave)
                    mapa_idx[chave] = {"titulo": texto, "url": "", "tipo": "", "slides": []}
                if idx_s not in mapa_idx[chave]["slides"]:
                    mapa_idx[chave]["slides"].append(idx_s)

        if alteracoes:
            for idx_a, alt in enumerate(alteracoes, start=1):
                if not isinstance(alt, dict):
                    continue
                cat = str(alt.get("categoria") or "atualização").strip()
                ctx = f"Alteração {idx_a} — {cat}"
                for ref in alt.get("referencias") or []:
                    _processar_ref(ref, ctx)
                if not alt.get("verificada", True) and not any(
                    isinstance(r, dict) and r.get("tipo") == "verificacao_manual"
                    for r in (alt.get("referencias") or [])
                ):
                    achou_pendencia_slide = True
                    desc = f"{ctx}: {str(alt.get('motivo') or 'confirmar dado/fonte manualmente').strip()}"
                    chave_p = (idx_s, desc.lower())
                    if chave_p not in pend_vistos:
                        pend_vistos.add(chave_p)
                        pendencias.append({"slide": idx_s, "slide_titulo": st_titulo, "descricao": desc})
        else:
            for ref in slide.get("referencias") or []:
                _processar_ref(ref)

        if slide.get("verificacao_manual") and not achou_pendencia_slide:
            desc = "Confirmar dado/fonte manualmente neste slide."
            chave_p = (idx_s, desc.lower())
            if chave_p not in pend_vistos:
                pend_vistos.add(chave_p)
                pendencias.append({"slide": idx_s, "slide_titulo": st_titulo, "descricao": desc})

    indice = [mapa_idx[k] for k in ordem_idx]
    return indice, pendencias


def _formatar_referencias_md(referencias: list, indent: str = "  ") -> list[str]:
    linhas: list[str] = []
    for ref in referencias:
        if isinstance(ref, dict):
            titulo = str(ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
            url = str(ref.get("url") or "").strip()
            tipo = str(ref.get("tipo") or "").strip()
            trecho = str(ref.get("trecho_evidencia") or "").strip()
            sufixo = " _(a conferir manualmente)_" if tipo == "verificacao_manual" else ""
            linhas.append(f"{indent}- [{titulo}]({url}){sufixo}" if url else f"{indent}- {titulo}{sufixo}")
            if trecho:
                linhas.append(f"{indent}  - Trecho usado como evidência: {trecho}")
        else:
            linhas.append(f"{indent}- {str(ref).strip()}")
    return linhas


def gerar_relatorio_markdown(dados: dict) -> str:
    """Gera o Relatório de Curadoria completo em formato Markdown."""
    dados = _normalizar_dados_relatorio(dados)
    titulo = str(dados.get("titulo") or "Relatório de Curadoria — Lúmen")
    tema = str(dados.get("tema") or "academico_pucpr")
    matriz = dados.get("matriz_cobertura") or {}
    cobertura_pct = matriz.get("percentual_cobertura", 0)
    itens_matriz = matriz.get("itens") or []
    slides = dados.get("slides") or []
    alertas = dados.get("alertas_acessibilidade") or []
    nivel_wcag, linhas_wcag, checklist_manual, frase_honesta = montar_tabela_conformidade_wcag(dados)

    linhas = [
        f"# {titulo}",
        "",
        f"- **Tema selecionado:** `{tema}`",
        f"- **Cobertura do Plano de Ensino:** {cobertura_pct}%",
        "",
        "## Matriz de Cobertura do Plano de Ensino",
        "",
    ]

    if itens_matriz:
        linhas.append("| Tópico do Plano | Status | Observação |")
        linhas.append("|---|---|---|")
        for item in itens_matriz:
            topico = _escapar_celula_md(str(item.get("topico") or "-"))
            status = _escapar_celula_md(str(item.get("status") or "-"))
            obs = _escapar_celula_md(str(item.get("observacao") or "-"))
            linhas.append(f"| {topico} | {status} | {obs} |")
    else:
        linhas.append("_Nenhum tópico de Plano de Ensino informado._")

    linhas.extend(["", "## Revisão por Slide (De → Para)", ""])

    for idx, slide in enumerate(slides, start=1):
        st_titulo = str(slide.get("titulo") or f"Slide {idx}")
        decisao = str(slide.get("decisao") or "aprovado")
        de_texto = str(slide.get("de") or "-")
        para_texto = str(slide.get("para") or "-")
        motivo = str(slide.get("motivo") or "-")
        linhas.append(f"### Slide {idx}: {st_titulo} ({decisao})")
        nao_aplicada = decisao != "aprovado"
        alteracoes = slide.get("alteracoes") or []
        if alteracoes:
            if nao_aplicada:
                linhas.append("- _Sugestão não aplicada (slide mantido original)_")
            for idx_a, alt in enumerate(alteracoes, start=1):
                if not isinstance(alt, dict):
                    continue
                cat = str(alt.get("categoria") or "atualização").strip()
                rotulo_na = " — Sugestão não aplicada (slide mantido original)" if nao_aplicada else ""
                linhas.append(f"- **Alteração {idx_a} ({cat}){rotulo_na}:**")
                linhas.append(f"  - **De:** {str(alt.get('o_que_muda') or '-')}")
                linhas.append(f"  - **Para:** {str(alt.get('para_o_que_muda') or '-')}")
                linhas.append(f"  - **Motivo:** {str(alt.get('motivo') or '-')}")
                refs_a = alt.get("referencias") or []
                if refs_a:
                    linhas.append("  - **Referências desta alteração:**")
                    linhas.extend(_formatar_referencias_md(refs_a, indent="    "))
                if not alt.get("verificada", True):
                    linhas.append("  - **Atenção:** `verificacao_manual` — confirmar dado/fonte manualmente.")
        else:
            linhas.append(f"- **De:** {de_texto}")
            linhas.append(f"- **Para:** {para_texto}")
            linhas.append(f"- **Motivo:** {motivo}")
            if slide.get("verificacao_manual"):
                linhas.append("- **Atenção:** `verificacao_manual` — confirmar dado/fonte manualmente.")
            refs = slide.get("referencias") or []
            if refs:
                linhas.append("- **Referências:**")
                linhas.extend(_formatar_referencias_md(refs))
        linhas.append("")

    indice_refs, pendencias = _coletar_indice_e_pendencias(slides)

    linhas.extend(["## Índice de referências", ""])
    if indice_refs:
        for item in indice_refs:
            slides_lbl = _formatar_lista_slides_ref(item["slides"])
            suf = f" ({slides_lbl})" if slides_lbl else ""
            if item["url"]:
                linhas.append(f"- [{item['titulo']}]({item['url']}){suf}")
            else:
                linhas.append(f"- {item['titulo']}{suf}")
    else:
        linhas.append("- Nenhuma referência comprovada vinculada.")

    linhas.extend(["", "## Pendências de verificação manual", ""])
    if pendencias:
        for p in pendencias:
            linhas.append(f"- **Slide {p['slide']} ({p['slide_titulo']}):** {p['descricao']}")
    else:
        linhas.append("- Nenhuma pendência de verificação manual.")

    linhas.extend(["", f"## Conformidade WCAG 2.1 (Nível {nivel_wcag})", "", frase_honesta, ""])
    linhas.append("| Critério | Descrição | Nível | Status | Detalhe |")
    linhas.append("|---|---|---|---|---|")
    for row in linhas_wcag:
        linhas.append(
            f"| {_escapar_celula_md(row['codigo'])} "
            f"| {_escapar_celula_md(row['nome'])} "
            f"| {_escapar_celula_md(row['nivel'])} "
            f"| **{_escapar_celula_md(row['status'])}** "
            f"| {_escapar_celula_md(row['detalhe'])} |"
        )

    linhas.extend(["", "### Checklist manual para o professor", ""])
    if checklist_manual:
        for item_c in checklist_manual:
            linhas.append(f"- [ ] **{item_c['codigo']} — {item_c['nome']}:** {item_c['orientacao']}")
    else:
        linhas.append("- Nenhum item manual adicional para este nível.")

    linhas.extend(["", "## Alertas de Acessibilidade", ""])
    if alertas:
        for alerta in alertas:
            if isinstance(alerta, dict):
                linhas.append(f"- {alerta.get('mensagem') or alerta}")
            else:
                linhas.append(f"- {alerta}")
    else:
        linhas.append("- Nenhum alerta pendente.")

    solicitacoes = dados.get("solicitacoes_aquisicao") or []
    if solicitacoes:
        linhas.extend(["", "## Solicitações de Aquisição (Biblioteca)", ""])
        for sol in solicitacoes:
            obra = str(sol.get("titulo_obra") or "-")
            onde = str(sol.get("onde_adquirir") or "-")
            url = str(sol.get("url_aquisicao") or "").strip()
            just = str(sol.get("justificativa_pedagogica") or "-")
            linhas.append(f"- **{obra}** — {onde}" + (f" ([link]({url}))" if url else ""))
            linhas.append(f"  - Justificativa: {just}")

    return "\n".join(linhas).strip() + "\n"


def _url_segura_html(url: str) -> str:
    """Permite apenas URLs http:// ou https:// em links HTML (bloqueia javascript:, data:, etc.)."""
    u = (url or "").strip()
    if u.lower().startswith(("http://", "https://")):
        return u
    return ""


def _render_refs_html(refs: list) -> str:
    itens = ""
    for ref in refs:
        if isinstance(ref, dict):
            r_titulo = escape(str(ref.get("titulo") or ref.get("fonte") or "Fonte"))
            r_url = _url_segura_html(str(ref.get("url") or ""))
            r_tipo = str(ref.get("tipo") or "").strip()
            r_trecho = str(ref.get("trecho_evidencia") or "").strip()
            tag_manual = " <em>(a conferir manualmente)</em>" if r_tipo == "verificacao_manual" else ""
            trecho_html = (
                f"<br /><small><strong>Trecho usado como evidência:</strong> {escape(r_trecho)}</small>"
                if r_trecho
                else ""
            )
            if r_url:
                itens += f"<li><a href='{escape(r_url)}' target='_blank' rel='noopener'>{r_titulo}</a>{tag_manual}{trecho_html}</li>"
            else:
                itens += f"<li>{r_titulo}{tag_manual}{trecho_html}</li>"
        else:
            itens += f"<li>{escape(str(ref))}</li>"
    return f"<ul>{itens}</ul>" if itens else ""


def gerar_relatorio_html(dados: dict) -> str:
    """Gera o Relatório de Curadoria completo em HTML autocontido."""
    dados = _normalizar_dados_relatorio(dados)
    titulo = escape(str(dados.get("titulo") or "Relatório de Curadoria — Lúmen"))
    tema = escape(str(dados.get("tema") or "academico_pucpr"))
    matriz = dados.get("matriz_cobertura") or {}
    cobertura_pct = escape(str(matriz.get("percentual_cobertura", 0)))
    itens_matriz = matriz.get("itens") or []
    slides = dados.get("slides") or []
    alertas = dados.get("alertas_acessibilidade") or []
    nivel_wcag, linhas_wcag, checklist_manual, frase_honesta = montar_tabela_conformidade_wcag(dados)

    linhas_matriz = ""
    for item in itens_matriz:
        linhas_matriz += (
            "<tr>"
            f"<td>{escape(str(item.get('topico') or '-'))}</td>"
            f"<td><strong>{escape(str(item.get('status') or '-'))}</strong></td>"
            f"<td>{escape(str(item.get('observacao') or '-'))}</td>"
            "</tr>"
        )
    if not linhas_matriz:
        linhas_matriz = "<tr><td colspan='3'>Nenhum tópico de Plano de Ensino informado.</td></tr>"

    blocos_slides = ""
    for idx, slide in enumerate(slides, start=1):
        decisao_s = str(slide.get("decisao") or "aprovado")
        nao_aplicada = decisao_s != "aprovado"
        alteracoes = slide.get("alteracoes") or []
        if alteracoes:
            corpo_slide = (
                "<p><em>Sugestão não aplicada (slide mantido original)</em></p>"
                if nao_aplicada
                else ""
            )
            for idx_a, alt in enumerate(alteracoes, start=1):
                if not isinstance(alt, dict):
                    continue
                cat = escape(str(alt.get("categoria") or "atualização"))
                rotulo_na = " — Sugestão não aplicada (slide mantido original)" if nao_aplicada else ""
                refs_a_html = _render_refs_html(alt.get("referencias") or [])
                aviso_a = (
                    "<p class='aviso'><strong>verificacao_manual:</strong> confirmar dado/fonte manualmente.</p>"
                    if not alt.get("verificada", True)
                    else ""
                )
                corpo_slide += (
                    "<div class='alteracao'>"
                    f"<p><strong>Alteração {idx_a} ({cat}){rotulo_na}</strong></p>"
                    f"<p><strong>De:</strong> {escape(str(alt.get('o_que_muda') or '-'))}</p>"
                    f"<p><strong>Para:</strong> {escape(str(alt.get('para_o_que_muda') or '-'))}</p>"
                    f"<p><strong>Motivo:</strong> {escape(str(alt.get('motivo') or '-'))}</p>"
                    f"{aviso_a}"
                    f"{('<p><strong>Referências desta alteração:</strong></p>' + refs_a_html) if refs_a_html else ''}"
                    "</div>"
                )
        else:
            refs_html = _render_refs_html(slide.get("referencias") or [])
            aviso_manual = (
                "<p class='aviso'><strong>verificacao_manual:</strong> confirmar dado/fonte manualmente.</p>"
                if slide.get("verificacao_manual")
                else ""
            )
            corpo_slide = (
                f"<p><strong>De:</strong> {escape(str(slide.get('de') or '-'))}</p>"
                f"<p><strong>Para:</strong> {escape(str(slide.get('para') or '-'))}</p>"
                f"<p><strong>Motivo:</strong> {escape(str(slide.get('motivo') or '-'))}</p>"
                f"{aviso_manual}"
                f"{refs_html}"
            )

        blocos_slides += (
            "<section class='card'>"
            f"<h3>Slide {idx}: {escape(str(slide.get('titulo') or f'Slide {idx}'))} "
            f"<span class='badge'>{escape(str(slide.get('decisao') or 'aprovado'))}</span></h3>"
            f"{corpo_slide}"
            "</section>"
        )

    indice_refs, pendencias = _coletar_indice_e_pendencias(slides)
    itens_indice = ""
    for item in indice_refs:
        slides_lbl = _formatar_lista_slides_ref(item["slides"])
        suf = f" ({escape(slides_lbl)})" if slides_lbl else ""
        r_url = _url_segura_html(item["url"])
        r_tit = escape(item["titulo"])
        if r_url:
            itens_indice += f"<li><a href='{escape(r_url)}' target='_blank' rel='noopener'>{r_tit}</a>{suf}</li>"
        else:
            itens_indice += f"<li>{r_tit}{suf}</li>"
    if not itens_indice:
        itens_indice = "<li>Nenhuma referência comprovada vinculada.</li>"

    itens_pendencias = "".join(
        f"<li><strong>Slide {p['slide']} ({escape(p['slide_titulo'])}):</strong> {escape(p['descricao'])}</li>"
        for p in pendencias
    ) or "<li>Nenhuma pendência de verificação manual.</li>"

    itens_alertas = "".join(
        f"<li>{escape(str(a.get('mensagem') if isinstance(a, dict) else a))}</li>" for a in alertas
    ) or "<li>Nenhum alerta pendente.</li>"

    linhas_wcag_html = "".join(
        "<tr>"
        f"<td><code>{escape(row['codigo'])}</code></td>"
        f"<td>{escape(row['nome'])}</td>"
        f"<td>{escape(row['nivel'])}</td>"
        f"<td><strong>{escape(row['status'])}</strong></td>"
        f"<td>{escape(row['detalhe'])}</td>"
        "</tr>"
        for row in linhas_wcag
    )
    itens_checklist_html = "".join(
        f"<li><strong>{escape(c['codigo'])} — {escape(c['nome'])}:</strong> {escape(c['orientacao'])}</li>"
        for c in checklist_manual
    ) or "<li>Nenhum item manual adicional para este nível.</li>"

    solicitacoes = dados.get("solicitacoes_aquisicao") or []
    secao_aquisicao = ""
    if solicitacoes:
        itens_sol = ""
        for sol in solicitacoes:
            obra = escape(str(sol.get("titulo_obra") or "-"))
            onde = escape(str(sol.get("onde_adquirir") or "-"))
            url = _url_segura_html(str(sol.get("url_aquisicao") or ""))
            just = escape(str(sol.get("justificativa_pedagogica") or "-"))
            link_html = f" (<a href='{escape(url)}' target='_blank' rel='noopener'>link</a>)" if url else ""
            itens_sol += f"<li><strong>{obra}</strong> — {onde}{link_html}<br /><small>{just}</small></li>"
        secao_aquisicao = f"<h2>Solicitações de Aquisição (Biblioteca)</h2><ul>{itens_sol}</ul>"

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <title>{titulo}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; color: #1e293b; line-height: 1.5; }}
    h1, h2 {{ color: #6b1d2f; }}
    table {{ width: 100%; border-collapse: collapse; margin: 1rem 0 2rem; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 0.6rem; text-align: left; }}
    th {{ background: #f8fafc; }}
    .card {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 1rem 1.2rem; margin-bottom: 1rem; background: #fff; }}
    .alteracao {{ border-top: 1px solid #e2e8f0; padding-top: 0.75rem; margin-top: 0.75rem; }}
    .alteracao:first-of-type {{ border-top: none; padding-top: 0; margin-top: 0; }}
    .badge {{ font-size: 0.8rem; background: #e2e8f0; padding: 0.15rem 0.5rem; border-radius: 4px; }}
    .aviso {{ color: #9a3412; background: #ffedd5; padding: 0.4rem 0.6rem; border-radius: 4px; }}
  </style>
</head>
<body>
  <h1>{titulo}</h1>
  <p><strong>Tema selecionado:</strong> {tema} | <strong>Cobertura do Plano de Ensino:</strong> {cobertura_pct}%</p>
  <h2>Matriz de Cobertura do Plano de Ensino</h2>
  <table>
    <thead><tr><th>Tópico</th><th>Status</th><th>Observação</th></tr></thead>
    <tbody>{linhas_matriz}</tbody>
  </table>
  <h2>Revisão por Slide (De → Para)</h2>
  {blocos_slides}
  <h2>Índice de referências</h2>
  <ul>{itens_indice}</ul>
  <h2>Pendências de verificação manual</h2>
  <ul>{itens_pendencias}</ul>
  <h2>Conformidade WCAG 2.1 (Nível {escape(nivel_wcag)})</h2>
  <p>{escape(frase_honesta)}</p>
  <table>
    <thead><tr><th>Critério</th><th>Descrição</th><th>Nível</th><th>Status</th><th>Detalhe</th></tr></thead>
    <tbody>{linhas_wcag_html}</tbody>
  </table>
  <h3>Checklist manual para o professor</h3>
  <ul>{itens_checklist_html}</ul>
  <h2>Alertas de Acessibilidade</h2>
  <ul>{itens_alertas}</ul>
  {secao_aquisicao}
</body>
</html>
"""
