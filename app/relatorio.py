"""Geração do Relatório de Curadoria em Markdown e HTML."""

from html import escape


def _formatar_referencias_md(referencias: list) -> list[str]:
    linhas: list[str] = []
    for ref in referencias:
        if isinstance(ref, dict):
            titulo = str(ref.get("titulo") or ref.get("fonte") or "Fonte").strip()
            url = str(ref.get("url") or "").strip()
            linhas.append(f"  - [{titulo}]({url})" if url else f"  - {titulo}")
        else:
            linhas.append(f"  - {str(ref).strip()}")
    return linhas


def gerar_relatorio_markdown(dados: dict) -> str:
    """Gera o Relatório de Curadoria completo em formato Markdown."""
    titulo = str(dados.get("titulo") or "Relatório de Curadoria — AtualizaAula")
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
            topico = str(item.get("topico") or "-")
            status = str(item.get("status") or "-")
            obs = str(item.get("observacao") or "-")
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

    linhas.extend(["## Alertas de Acessibilidade", ""])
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


def gerar_relatorio_html(dados: dict) -> str:
    """Gera o Relatório de Curadoria completo em HTML autocontido."""
    titulo = escape(str(dados.get("titulo") or "Relatório de Curadoria — AtualizaAula"))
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
        refs_html = ""
        for ref in slide.get("referencias") or []:
            if isinstance(ref, dict):
                r_titulo = escape(str(ref.get("titulo") or ref.get("fonte") or "Fonte"))
                r_url = _url_segura_html(str(ref.get("url") or ""))
                if r_url:
                    refs_html += f"<li><a href='{escape(r_url)}' target='_blank' rel='noopener'>{r_titulo}</a></li>"
                else:
                    refs_html += f"<li>{r_titulo}</li>"
            else:
                refs_html += f"<li>{escape(str(ref))}</li>"

        aviso_manual = (
            "<p class='aviso'><strong>verificacao_manual:</strong> confirmar dado/fonte manualmente.</p>"
            if slide.get("verificacao_manual")
            else ""
        )
        blocos_slides += (
            "<section class='card'>"
            f"<h3>Slide {idx}: {escape(str(slide.get('titulo') or f'Slide {idx}'))} "
            f"<span class='badge'>{escape(str(slide.get('decisao') or 'aprovado'))}</span></h3>"
            f"<p><strong>De:</strong> {escape(str(slide.get('de') or '-'))}</p>"
            f"<p><strong>Para:</strong> {escape(str(slide.get('para') or '-'))}</p>"
            f"<p><strong>Motivo:</strong> {escape(str(slide.get('motivo') or '-'))}</p>"
            f"{aviso_manual}"
            f"{'<ul>' + refs_html + '</ul>' if refs_html else ''}"
            "</section>"
        )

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
  <h2>Alertas de Acessibilidade</h2>
  <ul>{itens_alertas}</ul>
  {secao_aquisicao}
</body>
</html>
"""
