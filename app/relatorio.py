"""Geração do Relatório de Curadoria em Markdown e HTML."""

from html import escape

from app.gerador_pptx import _formatar_lista_slides_ref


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
    titulo = str(dados.get("titulo") or "Relatório de Curadoria — Lúmen")
    tema = str(dados.get("tema") or "academico_pucpr")
    matriz = dados.get("matriz_cobertura") or {}
    cobertura_pct = matriz.get("percentual_cobertura", 0)
    itens_matriz = matriz.get("itens") or []
    slides = dados.get("slides") or []
    alertas = dados.get("alertas_acessibilidade") or []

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

    linhas.extend(["", "## Alertas de Acessibilidade", ""])
    if alertas:
        for alerta in alertas:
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
    titulo = escape(str(dados.get("titulo") or "Relatório de Curadoria — Lúmen"))
    tema = escape(str(dados.get("tema") or "academico_pucpr"))
    matriz = dados.get("matriz_cobertura") or {}
    cobertura_pct = escape(str(matriz.get("percentual_cobertura", 0)))
    itens_matriz = matriz.get("itens") or []
    slides = dados.get("slides") or []
    alertas = dados.get("alertas_acessibilidade") or []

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

    itens_alertas = "".join(f"<li>{escape(str(a))}</li>" for a in alertas) or "<li>Nenhum alerta pendente.</li>"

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
  <h2>Alertas de Acessibilidade</h2>
  <ul>{itens_alertas}</ul>
  {secao_aquisicao}
</body>
</html>
"""
