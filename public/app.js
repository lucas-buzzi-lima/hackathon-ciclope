// AtualizaAula — Frontend (Fatia 2 + integração Fatia 4)
// Mantém estado em memória da sessão, sem login/BD e sem chamadas diretas ao Gemini.

const state = {
  step: 1,
  analise: null,
  deckIndex: 0,
  slideIndex: 0,
  // decisões por chave `${deck_id}:${slide_id}` -> 'aprovado' | 'original' | 'descartado'
  decisoes: {},
  // edições por chave `${deck_id}:${slide_id}` -> { titulo, topicos, notas }
  edicoes: {},
  // solicitações de aquisição geradas por chave de referência
  solicitacoesAquisicao: {},
  tema: "pucpr",
};

const $ = (id) => document.getElementById(id);

function showAlert(msg, type = "error") {
  const box = $("global-alert");
  const text = $("global-alert-text");
  const styles = {
    error: "bg-rose-50 border-rose-200 text-rose-800",
    success: "bg-emerald-50 border-emerald-200 text-emerald-800",
    info: "bg-sky-50 border-sky-200 text-sky-800",
  };
  box.className = `mb-6 rounded-xl border p-4 text-sm flex items-start justify-between gap-3 ${styles[type] || styles.info}`;
  text.textContent = msg;
  box.classList.remove("hidden");
}

function hideAlert() {
  $("global-alert").classList.add("hidden");
}

function slideKey(deckId, slideId) {
  return `${deckId}:${slideId}`;
}

function currentDeck() {
  if (!state.analise || !state.analise.decks.length) return null;
  return state.analise.decks[state.deckIndex] || state.analise.decks[0];
}

function currentSlide() {
  const deck = currentDeck();
  if (!deck || !deck.slides.length) return null;
  return deck.slides[state.slideIndex] || deck.slides[0];
}

// ==================== NAVEGAÇÃO DE ETAPAS ====================
function goToStep(step) {
  if (step > 1 && !state.analise) {
    showAlert("Envie seus materiais ou carregue o exemplo pronto antes de avançar.", "info");
    return;
  }
  hideAlert();
  state.step = step;

  [1, 2, 3].forEach((n) => {
    const sec = $(`step-${n}`);
    if (sec) sec.classList.toggle("hidden", n !== step);
  });

  document.querySelectorAll("[data-step-btn]").forEach((btn) => {
    const n = Number(btn.dataset.stepBtn);
    const circle = btn.querySelector("span");
    if (n === step) {
      btn.className = "step-pill flex items-center gap-2 px-3.5 py-1.5 rounded-full font-semibold bg-slate-100 text-slate-900 border border-slate-300 shadow-xs transition";
      circle.className = "w-5 h-5 rounded-full text-xs flex items-center justify-center font-bold bg-pucpr-maroon text-white";
      btn.setAttribute("aria-current", "step");
    } else if (n < step) {
      btn.className = "step-pill flex items-center gap-2 px-3 py-1.5 rounded-full font-medium text-emerald-700 opacity-50 hover:opacity-85 hover:bg-emerald-50 transition";
      circle.className = "w-5 h-5 rounded-full text-xs flex items-center justify-center font-bold bg-emerald-600 text-white";
      btn.removeAttribute("aria-current");
    } else {
      btn.className = "step-pill flex items-center gap-2 px-3 py-1.5 rounded-full font-medium text-slate-400 opacity-40 hover:opacity-75 hover:bg-slate-100 transition";
      circle.className = "w-5 h-5 rounded-full text-xs flex items-center justify-center font-bold bg-slate-200 text-slate-500";
      btn.removeAttribute("aria-current");
    }
  });

  if (step === 2) renderStep2();
  if (step === 3) renderStep3();
}

// ==================== INICIALIZAÇÃO DE DADOS ====================
function carregarAnalise(data) {
  state.analise = data;
  state.deckIndex = 0;
  state.slideIndex = 0;
  state.decisoes = {};
  state.edicoes = {};

  data.decks.forEach((deck) => {
    deck.slides.forEach((slide) => {
      const k = slideKey(deck.deck_id, slide.id);
      // Por padrão, nada é aplicado sem revisão, mas slides 'ok' podem iniciar como 'original'
      state.decisoes[k] = slide.status_analise === "ok" ? "original" : "aprovado";
      state.edicoes[k] = {
        titulo: slide.sugerido.titulo || "",
        topicos: [...(slide.sugerido.topicos || [])],
        notas: slide.sugerido.notas || "",
      };
    });
  });

  $("status-badge").textContent = `Sessão: ${data.sessao_id}`;
  goToStep(2);
}

// ==================== ETAPA 1: UPLOAD E EXEMPLO ====================
function setupStep1() {
  $("input-plano-arquivo").addEventListener("change", (e) => {
    const file = e.target.files[0];
    $("label-plano-arquivo").textContent = file ? `Selecionado: ${file.name}` : "Clique para selecionar PDF ou DOCX";
  });

  $("input-decks").addEventListener("change", (e) => {
    const files = Array.from(e.target.files || []);
    const lista = $("lista-decks-selecionados");
    lista.innerHTML = "";
    files.forEach((f) => {
      const li = document.createElement("li");
      li.className = "px-3 py-1.5 rounded-lg bg-slate-100 flex items-center justify-between";
      li.innerHTML = `<span class="truncate font-medium">${escapeHtml(f.name)}</span><span class="text-slate-400 ml-2">${(f.size / 1024).toFixed(0)} KB</span>`;
      lista.appendChild(li);
    });
  });

  $("btn-analisar").addEventListener("click", async () => {
    const decksInput = $("input-decks");
    if (!decksInput.files || decksInput.files.length === 0) {
      showAlert("Selecione pelo menos 1 arquivo PPTX ou PDF para analisar.", "error");
      return;
    }

    const btn = $("btn-analisar");
    btn.disabled = true;
    btn.textContent = "Analisando materiais…";
    hideAlert();

    try {
      const fd = new FormData();
      const planoFile = $("input-plano-arquivo").files[0];
      if (planoFile) fd.append("plano_arquivo", planoFile);
      const planoTexto = $("input-plano-texto").value.trim();
      if (planoTexto) fd.append("plano_texto", planoTexto);
      Array.from(decksInput.files).forEach((f) => fd.append("decks", f));

      const res = await fetch("/api/analisar", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao analisar materiais.");
      carregarAnalise(data);
    } catch (err) {
      showAlert(`Erro na análise: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Analisar materiais";
    }
  });

  $("btn-exemplo").addEventListener("click", async () => {
    const btn = $("btn-exemplo");
    btn.disabled = true;
    btn.textContent = "Carregando…";
    hideAlert();
    try {
      let res = await fetch("/api/exemplo");
      if (!res.ok) {
        res = await fetch("/exemplos/resposta_exemplo.json");
      }
      if (!res.ok) throw new Error("Não foi possível carregar o exemplo pronto.");
      const data = await res.json();
      carregarAnalise(data);
    } catch (err) {
      showAlert(`Erro ao carregar exemplo: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Carregar exemplo pronto";
    }
  });
}

// ==================== ETAPA 2: CURADORIA & REVISÃO ====================
function renderStep2() {
  const deck = currentDeck();
  if (!deck) return;

  // Seletor de decks quando há mais de 1
  const selectDeck = $("select-deck");
  if (state.analise.decks.length > 1) {
    selectDeck.classList.remove("hidden");
    selectDeck.innerHTML = state.analise.decks
      .map((d, i) => `<option value="${i}" ${i === state.deckIndex ? "selected" : ""}>${escapeHtml(d.nome_arquivo)}</option>`)
      .join("");
  } else {
    selectDeck.classList.add("hidden");
  }

  $("deck-titulo").textContent = deck.nome_arquivo;
  $("deck-resumo").textContent = deck.resumo_geral;
  $("score-acessibilidade-badge").textContent = `Acessibilidade antes: ${deck.score_acessibilidade_antes}/100`;

  renderMatrizCobertura();
  renderListaSlidesNav();
  renderSlideAtual();
}

function renderMatrizCobertura() {
  const cob = state.analise.cobertura_plano;
  const card = $("matriz-cobertura-card");
  if (!cob) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");

  $("cobertura-percentual").textContent = `${cob.percentual_cobertura}%`;
  $("cobertura-cobertos").textContent = `${cob.cobertos} ${cob.cobertos <= 1 ? "coberto" : "cobertos"}`;
  $("cobertura-parciais").textContent = `${cob.parciais} ${cob.parciais <= 1 ? "parcial" : "parciais"}`;
  $("cobertura-ausentes").textContent = `${cob.ausentes} ${cob.ausentes <= 1 ? "ausente" : "ausentes"}`;

  const statusBadge = {
    coberto: "bg-emerald-50 text-emerald-700 border-emerald-200",
    parcial: "bg-amber-50 text-amber-700 border-amber-200",
    ausente: "bg-rose-50 text-rose-700 border-rose-200",
  };
  const statusLabel = { coberto: "Coberto", parcial: "Parcial", ausente: "Ausente" };

  $("matriz-cobertura-lista").innerHTML = cob.itens
    .map((item) => `
      <div class="rounded-xl border border-slate-200 p-3.5 bg-slate-50/60 space-y-1.5">
        <div class="flex items-start justify-between gap-2">
          <div>
            <span class="text-[11px] font-semibold text-slate-500 uppercase">${escapeHtml(item.unidade)}</span>
            <h4 class="text-sm font-semibold text-slate-900">${escapeHtml(item.topico)}</h4>
          </div>
          <span class="shrink-0 text-xs px-2 py-0.5 rounded-full border font-semibold ${statusBadge[item.status] || ""}">
            ${statusLabel[item.status] || item.status}
          </span>
        </div>
        <p class="text-xs text-slate-600">${escapeHtml(item.observacao)}</p>
      </div>
    `)
    .join("");
}

function renderListaSlidesNav() {
  const deck = currentDeck();
  const nav = $("lista-slides-nav");

  const statusColors = {
    ok: "bg-emerald-100 text-emerald-800",
    desatualizado: "bg-amber-100 text-amber-800",
    acessibilidade: "bg-sky-100 text-sky-800",
    ambos: "bg-rose-100 text-rose-800",
    novo_slide: "bg-purple-100 text-purple-800",
  };

  let aprovados = 0;
  nav.innerHTML = deck.slides
    .map((s, idx) => {
      const k = slideKey(deck.deck_id, s.id);
      const dec = state.decisoes[k] || "aprovado";
      if (dec === "aprovado") aprovados++;
      const active = idx === state.slideIndex;
      return `
        <button onclick="selecionarSlide(${idx})"
          class="w-full text-left p-2.5 rounded-xl border transition ${active ? "border-pucpr-maroon bg-pucpr-light/60" : "border-slate-200 hover:bg-slate-50"}">
          <div class="flex items-center justify-between gap-1">
            <span class="text-xs font-bold text-slate-800">${s.eh_novo ? "Novo Slide" : `Slide ${s.numero}`}</span>
            <span class="text-[10px] px-1.5 py-0.5 rounded font-semibold ${statusColors[s.status_analise] || "bg-slate-100"}">${s.status_analise}</span>
          </div>
          <p class="text-xs text-slate-600 truncate mt-1">${escapeHtml(s.sugerido.titulo)}</p>
          <span class="text-[10px] text-slate-400">Decisão: <strong>${dec}</strong></span>
        </button>
      `;
    })
    .join("");

  $("contador-decisoes").textContent = `${aprovados}/${deck.slides.length} aprovados`;
}

window.selecionarSlide = function (idx) {
  state.slideIndex = idx;
  renderListaSlidesNav();
  renderSlideAtual();
};

function renderSlideAtual() {
  const deck = currentDeck();
  const slide = currentSlide();
  if (!deck || !slide) return;

  const k = slideKey(deck.deck_id, slide.id);
  const dec = state.decisoes[k] || "aprovado";
  const ed = state.edicoes[k];

  $("slide-numero-badge").textContent = slide.eh_novo ? "Novo Slide Sugerido" : `Slide ${slide.numero}`;
  $("slide-status-badge").textContent = `Status: ${slide.status_analise}`;
  $("slide-status-badge").className = "px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700";

  const decStyles = {
    aprovado: "bg-emerald-100 text-emerald-800",
    original: "bg-slate-200 text-slate-800",
    descartado: "bg-rose-100 text-rose-800",
  };
  $("slide-decisao-badge").textContent = `Decisão: ${dec}`;
  $("slide-decisao-badge").className = `px-2.5 py-1 rounded-lg text-xs font-semibold ${decStyles[dec] || ""}`;

  // Painel Original
  const origEl = $("painel-original-conteudo");
  if (!slide.original) {
    origEl.innerHTML = `<div class="rounded-xl bg-purple-50 border border-purple-200 p-4 text-xs text-purple-800">
      Este slide não existia no material original. Foi proposto para cobrir uma lacuna do Plano de Ensino.
    </div>`;
  } else {
    origEl.innerHTML = `
      <h5 class="font-bold text-slate-900">${escapeHtml(slide.original.titulo)}</h5>
      <ul class="list-disc pl-5 space-y-1 text-sm text-slate-700">
        ${(slide.original.topicos || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
      </ul>
      ${slide.original.notas ? `<p class="text-xs text-slate-500 italic">Notas: ${escapeHtml(slide.original.notas)}</p>` : ""}
    `;
  }

  // Alertas de Acessibilidade
  const alertasEl = $("painel-alertas-acessibilidade");
  if (!slide.alertas_acessibilidade || slide.alertas_acessibilidade.length === 0) {
    alertasEl.innerHTML = `<p class="text-xs text-emerald-700">Nenhum alerta de acessibilidade neste slide.</p>`;
  } else {
    alertasEl.innerHTML = `<p class="text-xs font-semibold text-slate-600">Alertas de Acessibilidade:</p>` +
      slide.alertas_acessibilidade.map((a) => `
        <div class="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
          <span class="font-bold uppercase">[${escapeHtml(a.severidade)}] ${escapeHtml(a.tipo)}:</span> ${escapeHtml(a.mensagem)}
        </div>
      `).join("");
  }

  // Campos editáveis (Sugerido)
  $("edit-sugerido-titulo").value = ed.titulo;
  $("edit-sugerido-topicos").value = ed.topicos.join("\n");
  $("edit-sugerido-notas").value = ed.notas;

  // Ilustração
  const prev = $("preview-ilustracao");
  if (slide.ilustracao_url) {
    prev.classList.remove("hidden");
    $("img-ilustracao").src = slide.ilustracao_url;
    $("img-ilustracao").alt = slide.ilustracao_alt || "Ilustração gerada";
    $("alt-ilustracao").textContent = `Alt-text: ${slide.ilustracao_alt || "—"}`;
  } else {
    prev.classList.add("hidden");
  }

  // Alterações De -> Para + Motivo + Referências REAIS
  $("justificativa-geral-slide").textContent = slide.justificativa || "";
  const altEl = $("lista-alteracoes-slide");
  if (!slide.alteracoes || slide.alteracoes.length === 0) {
    altEl.innerHTML = `<p class="text-xs text-slate-500">Nenhuma alteração de conteúdo sugerida para este slide.</p>`;
  } else {
    altEl.innerHTML = slide.alteracoes.map((alt) => `
      <div class="rounded-xl border border-slate-200 p-4 space-y-2.5 bg-slate-50/50">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-xs font-bold uppercase px-2 py-0.5 rounded bg-slate-200 text-slate-700">${escapeHtml(alt.categoria)}</span>
          ${alt.verificada
            ? `<span class="text-xs font-semibold text-emerald-700">✓ Fonte verificada</span>`
            : `<span class="text-xs font-semibold text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">⚠ verificacao_manual</span>`
          }
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div class="rounded-lg bg-rose-50/70 border border-rose-200 p-2.5">
            <span class="font-bold text-rose-800 block mb-1">De:</span>
            <p class="text-slate-800">${escapeHtml(alt.o_que_muda)}</p>
          </div>
          <div class="rounded-lg bg-emerald-50/70 border border-emerald-200 p-2.5">
            <span class="font-bold text-emerald-800 block mb-1">Para:</span>
            <p class="text-slate-800">${escapeHtml(alt.para_o_que_muda)}</p>
          </div>
        </div>
        <p class="text-xs text-slate-700"><strong>Motivo:</strong> ${escapeHtml(alt.motivo)}</p>
        ${alt.referencias && alt.referencias.length ? `
          <div class="text-xs space-y-2 pt-2 border-t border-slate-200/70">
            <span class="font-semibold text-slate-600 block">Referências &amp; Biblioteca PUCPR:</span>
            ${alt.referencias.map((ref, refIdx) => renderReferenciaCard(ref, alt.id, refIdx, alt.motivo)).join("")}
          </div>
        ` : ""}
      </div>
    `).join("");
  }
}

function getStatusBiblioteca(ref) {
  if (ref.status_biblioteca) return ref.status_biblioteca;
  return ref.tipo === "plano_ensino" ? "plano_ensino" : "pendente_conferencia";
}

function getUrlBuscaBiblioteca(ref) {
  if (ref.url_busca_biblioteca) return ref.url_busca_biblioteca;
  const q = encodeURIComponent(ref.titulo || "");
  return `https://pergamum.pucpr.br/acervo?termo=${q}`;
}

function renderReferenciaCard(ref, altId, refIdx, motivoUso) {
  const status = getStatusBiblioteca(ref);
  const urlBusca = getUrlBuscaBiblioteca(ref);
  const refKey = `${altId}:${refIdx}`;

  let seloHtml = "";
  if (status === "plano_ensino") {
    seloHtml = `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-50 text-sky-700 border border-sky-200">Na Bibliografia do Plano</span>`;
  } else if (status === "no_acervo") {
    seloHtml = `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">✓ Consta no acervo</span>`;
  } else if (status === "solicitar_aquisicao") {
    seloHtml = `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-purple-50 text-purple-700 border border-purple-200">Aquisição solicitada</span>`;
  } else {
    seloHtml = `<a href="${escapeHtml(urlBusca)}" target="_blank" rel="noopener noreferrer" class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 transition">Conferir na Biblioteca PUCPR ↗</a>`;
  }

  const botoesHtml = status !== "plano_ensino" ? `
    <div class="flex flex-wrap items-center gap-1.5 mt-1.5">
      <button type="button" onclick="marcarNoAcervo('${escapeAttr(altId)}', ${refIdx})"
        class="px-2 py-1 rounded-lg text-[11px] font-semibold border transition ${status === "no_acervo" ? "bg-emerald-600 text-white border-emerald-600" : "bg-white hover:bg-emerald-50 text-emerald-700 border-emerald-200"}">
        Consta no acervo
      </button>
      <button type="button" onclick="solicitarAquisicao('${escapeAttr(altId)}', ${refIdx})"
        class="px-2 py-1 rounded-lg text-[11px] font-semibold border transition ${status === "solicitar_aquisicao" ? "bg-pucpr-maroon text-white border-pucpr-maroon" : "bg-white hover:bg-pucpr-light text-pucpr-maroon border-pucpr-maroon/30"}">
        Não consta → Solicitar aquisição
      </button>
    </div>
  ` : "";

  return `
    <div class="rounded-lg bg-white border border-slate-200 p-2.5 space-y-1">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-1.5 text-slate-700">
          <span class="px-1.5 py-0.5 rounded bg-slate-200 text-[10px] font-semibold">${escapeHtml(ref.tipo)}</span>
          ${ref.url
            ? `<a href="${escapeHtml(ref.url)}" target="_blank" rel="noopener noreferrer" class="text-pucpr-maroon font-medium underline hover:text-pucpr-dark">${escapeHtml(ref.titulo)}</a>`
            : `<span class="font-medium">${escapeHtml(ref.titulo)}</span>`
          }
        </div>
        ${seloHtml}
      </div>
      ${ref.trecho_evidencia ? `<p class="text-[11px] text-slate-500 italic">"${escapeHtml(ref.trecho_evidencia)}"</p>` : ""}
      ${botoesHtml}
    </div>
  `;
}

function encontrarReferenciaNoSlideAtual(altId, refIdx) {
  const slide = currentSlide();
  if (!slide) return null;
  const alt = (slide.alteracoes || []).find((a) => a.id === altId);
  if (!alt || !alt.referencias || !alt.referencias[refIdx]) return null;
  return { alt, ref: alt.referencias[refIdx] };
}

window.marcarNoAcervo = function (altId, refIdx) {
  const found = encontrarReferenciaNoSlideAtual(altId, refIdx);
  if (!found) return;
  found.ref.status_biblioteca = "no_acervo";
  renderSlideAtual();
};

function abrirModalAquisicao(loading, dados) {
  const modal = $("modal-aquisicao");
  modal.classList.remove("hidden");
  $("modal-aq-loading").classList.toggle("hidden", !loading);
  $("modal-aq-conteudo").classList.toggle("hidden", loading);

  if (!loading && dados) {
    $("modal-aq-titulo").textContent = `Solicitação de Aquisição — ${dados.titulo_obra}`;
    $("modal-aq-onde").textContent = dados.onde_adquirir || "Conferir diretamente com a editora.";
    $("modal-aq-verificada").textContent = dados.verificada ? "✓ Link verificado" : "⚠ verificacao_manual";
    $("modal-aq-verificada").className = dados.verificada
      ? "text-xs font-semibold text-emerald-700"
      : "text-xs font-semibold text-amber-700";

    const linkEl = $("modal-aq-link");
    if (dados.url_aquisicao) {
      linkEl.href = dados.url_aquisicao;
      linkEl.textContent = dados.url_aquisicao;
      linkEl.classList.remove("hidden");
    } else {
      linkEl.classList.add("hidden");
    }

    $("modal-aq-justificativa").textContent = dados.justificativa_pedagogica || "";
    $("modal-aq-texto-copiar").value = dados.texto_pronto_copiar || "";
    $("btn-copiar-aquisicao").textContent = "Copiar solicitação";
  }
}

window.solicitarAquisicao = async function (altId, refIdx) {
  const found = encontrarReferenciaNoSlideAtual(altId, refIdx);
  const deck = currentDeck();
  const slide = currentSlide();
  if (!found || !deck || !slide) return;

  const { alt, ref } = found;
  const cacheKey = `${deck.deck_id}:${slide.id}:${altId}:${refIdx}`;
  if (state.solicitacoesAquisicao[cacheKey]) {
    abrirModalAquisicao(false, state.solicitacoesAquisicao[cacheKey]);
    return;
  }

  abrirModalAquisicao(true, null);
  try {
    const res = await fetch("/api/biblioteca/solicitar-aquisicao", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        titulo_obra: ref.titulo,
        autor_ou_instituicao: "",
        unidade_plano: slide.sugerido.titulo || "",
        motivo_uso_aula: alt.motivo || slide.justificativa || "",
        plano_ensino_resumo: deck.resumo_geral || "",
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Falha ao gerar solicitação de aquisição.");

    ref.status_biblioteca = "solicitar_aquisicao";
    state.solicitacoesAquisicao[cacheKey] = data;
    renderSlideAtual();
    abrirModalAquisicao(false, data);
  } catch (err) {
    $("modal-aquisicao").classList.add("hidden");
    showAlert(`Erro ao solicitar aquisição: ${err.message}`, "error");
  }
};

function setupStep2() {
  $("select-deck").addEventListener("change", (e) => {
    state.deckIndex = Number(e.target.value);
    state.slideIndex = 0;
    renderStep2();
  });

  const salvarEdicaoAtual = () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    const k = slideKey(deck.deck_id, slide.id);
    state.edicoes[k] = {
      titulo: $("edit-sugerido-titulo").value,
      topicos: $("edit-sugerido-topicos").value.split("\n").map((l) => l.trim()).filter(Boolean),
      notas: $("edit-sugerido-notas").value,
    };
  };

  ["edit-sugerido-titulo", "edit-sugerido-topicos", "edit-sugerido-notas"].forEach((id) => {
    $(id).addEventListener("input", salvarEdicaoAtual);
  });

  const definirDecisao = (dec) => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    state.decisoes[slideKey(deck.deck_id, slide.id)] = dec;
    renderListaSlidesNav();
    renderSlideAtual();
  };

  $("btn-decisao-aprovar").addEventListener("click", () => definirDecisao("aprovado"));
  $("btn-decisao-original").addEventListener("click", () => definirDecisao("original"));
  $("btn-decisao-descartar").addEventListener("click", () => definirDecisao("descartado"));

  $("btn-aprovar-todos").addEventListener("click", () => {
    const deck = currentDeck();
    if (!deck) return;
    deck.slides.forEach((s) => {
      state.decisoes[slideKey(deck.deck_id, s.id)] = "aprovado";
    });
    renderListaSlidesNav();
    renderSlideAtual();
    showAlert("Todos os slides do deck atual foram marcados como aprovados.", "success");
  });

  $("btn-gerar-ilustracao").addEventListener("click", async () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    const ed = state.edicoes[slideKey(deck.deck_id, slide.id)];

    const btn = $("btn-gerar-ilustracao");
    btn.disabled = true;
    btn.textContent = "Gerando…";
    try {
      const res = await fetch("/api/ilustrar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sessao_id: state.analise.sessao_id,
          deck_id: deck.deck_id,
          slide_id: slide.id,
          titulo: ed.titulo,
          topicos: ed.topicos,
          tema: state.tema,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao gerar ilustração.");
      slide.ilustracao_url = data.ilustracao_url;
      slide.ilustracao_alt = data.ilustracao_alt;
      renderSlideAtual();
    } catch (err) {
      showAlert(`Erro ao gerar ilustração: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Gerar ilustração com IA";
    }
  });

  $("btn-ir-exportar").addEventListener("click", () => goToStep(3));
}

// ==================== ETAPA 3: EXPORTAÇÃO ====================
function renderStep3() {
  const deck = currentDeck();
  if (!deck) return;

  let aprovados = 0, originais = 0, descartados = 0, novos = 0;
  deck.slides.forEach((s) => {
    const dec = state.decisoes[slideKey(deck.deck_id, s.id)] || "aprovado";
    if (dec === "aprovado") aprovados++;
    else if (dec === "original") originais++;
    else if (dec === "descartado") descartados++;
    if (s.eh_novo && dec === "aprovado") novos++;
  });

  $("resumo-exportacao").innerHTML = `
    <div class="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-center">
      <div class="text-2xl font-bold text-emerald-700">${aprovados}</div>
      <div class="text-xs text-emerald-800">Aprovados</div>
    </div>
    <div class="rounded-xl bg-slate-100 border border-slate-200 p-3 text-center">
      <div class="text-2xl font-bold text-slate-700">${originais}</div>
      <div class="text-xs text-slate-600">Originais mantidos</div>
    </div>
    <div class="rounded-xl bg-purple-50 border border-purple-200 p-3 text-center">
      <div class="text-2xl font-bold text-purple-700">${novos}</div>
      <div class="text-xs text-purple-800">Novos slides</div>
    </div>
    <div class="rounded-xl bg-rose-50 border border-rose-200 p-3 text-center">
      <div class="text-2xl font-bold text-rose-700">${descartados}</div>
      <div class="text-xs text-rose-800">Descartados</div>
    </div>
  `;

  atualizarCardsTema();
}

function atualizarCardsTema() {
  document.querySelectorAll(".tema-card").forEach((card) => {
    const selected = card.dataset.tema === state.tema;
    card.className = `tema-card cursor-pointer rounded-xl border-2 p-4 space-y-2 transition ${
      selected ? "border-pucpr-maroon bg-pucpr-light/40" : "border-slate-200 hover:border-slate-300"
    }`;
  });
}

function buildSlidesExportacao(deck) {
  return deck.slides.map((s) => {
    const k = slideKey(deck.deck_id, s.id);
    const dec = state.decisoes[k] || "aprovado";
    const ed = state.edicoes[k];
    const usarOriginal = dec === "original" && s.original;
    return {
      id: s.id,
      decisao: dec,
      titulo: usarOriginal ? s.original.titulo : ed.titulo,
      topicos: usarOriginal ? s.original.topicos : ed.topicos,
      notas: usarOriginal ? s.original.notas : ed.notas,
      alteracoes: s.alteracoes || [],
      fontes: s.fontes || [],
      ilustracao_url: s.ilustracao_url || null,
      ilustracao_alt: s.ilustracao_alt || null,
      imagens_originais: s.original ? (s.original.imagens || []) : [],
    };
  });
}

async function baixarArquivo(url, payload, nomeFallback) {
  hideAlert();
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Falha ao gerar arquivo.");
    }
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = nomeFallback;
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (err) {
    showAlert(`Erro ao exportar: ${err.message}`, "error");
  }
}

function setupStep3() {
  $("btn-voltar-revisao").addEventListener("click", () => goToStep(2));

  document.querySelectorAll(".tema-card").forEach((card) => {
    card.addEventListener("click", () => {
      state.tema = card.dataset.tema;
      atualizarCardsTema();
    });
  });

  $("btn-baixar-pptx").addEventListener("click", () => {
    const deck = currentDeck();
    if (!deck) return;
    baixarArquivo("/api/exportar", {
      sessao_id: state.analise.sessao_id,
      deck_id: deck.deck_id,
      nome_arquivo: deck.nome_arquivo,
      tema: state.tema,
      slides: buildSlidesExportacao(deck),
    }, deck.nome_arquivo.replace(/\.(pptx|pdf)$/i, "") + "_atualizado.pptx");
  });

  const exportarRelatorio = (formato) => {
    const deck = currentDeck();
    if (!deck) return;
    const ext = formato === "html" ? "html" : "md";
    baixarArquivo("/api/relatorio", {
      sessao_id: state.analise.sessao_id,
      deck_id: deck.deck_id,
      nome_arquivo: deck.nome_arquivo,
      formato,
      score_acessibilidade_antes: deck.score_acessibilidade_antes,
      cobertura_plano: state.analise.cobertura_plano,
      slides: buildSlidesExportacao(deck),
      solicitacoes_aquisicao: Object.values(state.solicitacoesAquisicao),
    }, `relatorio_curadoria.${ext}`);
  };

  $("btn-baixar-relatorio-html").addEventListener("click", () => exportarRelatorio("html"));
  $("btn-baixar-relatorio-md").addEventListener("click", () => exportarRelatorio("markdown"));
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeAttr(str) {
  return String(str ?? "").replace(/\\/g, "\\\\").replace(/'/g, "\\'");
}

function setupModalAquisicao() {
  const modal = $("modal-aquisicao");
  $("btn-fechar-modal-aq").addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });
  $("btn-copiar-aquisicao").addEventListener("click", async () => {
    const texto = $("modal-aq-texto-copiar").value;
    try {
      await navigator.clipboard.writeText(texto);
      $("btn-copiar-aquisicao").textContent = "Copiado!";
      setTimeout(() => {
        $("btn-copiar-aquisicao").textContent = "Copiar solicitação";
      }, 2000);
    } catch {
      $("modal-aq-texto-copiar").select();
      document.execCommand("copy");
      $("btn-copiar-aquisicao").textContent = "Copiado!";
    }
  });
}

// ==================== BOOT ====================
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-step-btn]").forEach((btn) => {
    btn.addEventListener("click", () => goToStep(Number(btn.dataset.stepBtn)));
  });
  setupStep1();
  setupStep2();
  setupStep3();
  setupModalAquisicao();
  goToStep(1);
});
