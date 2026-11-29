// Lúmen — Frontend limpo (Lucide SVG, 3 cores semânticas, divulgação progressiva,
// progresso real com polling/ETA, Biblioteca PUCPR corrigida, controles de fonte + transbordo ao vivo)

const LIMITE_LER_MAIS = 220;
const FONTE_TITULO_PADRAO = 36;
const FONTE_CORPO_PADRAO = 24;
const FONTE_MINIMA = 18;

const state = {
  step: 1,
  token: localStorage.getItem("atualizaaula_token") || "",
  professor: null,
  turmas: [],
  turmaAtivaId: null,
  revisaoSalvaId: null,
  analise: null,
  analisando: false,
  deckIndex: 0,
  slideIndex: 0,
  decisoes: {},
  edicoes: {},
  // fontes por chave `${deck_id}:${slide_id}` -> { tituloPt, corpoPt }
  fontesSlide: {},
  // transbordo calculado por chave -> resultado da verificação de layout
  layoutSlide: {},
  // links antigos verificados por chave -> { carregando, resultados }
  linksSlide: {},
  solicitacoesAquisicao: {},
  tema: "pucpr",
  nivelWcag: "AA",
  niveisWcagData: null,
  preservarDesign: false,
  modoAuth: "login",
  modoEnvio: "atualizar", // 'atualizar' | 'criar'
  usandoPlanoReaproveitado: false,
  dragSlideIndex: null,
  filtroSidebar: "todos",
  undoDivisaoLote: null,
  visibilidadeSlide: { original: true, atualizado: true },
  arquivosDecks: [],
  arquivoPlano: null,
};

const $ = (id) => document.getElementById(id);

function refreshIcons() {
  if (window.lucide && typeof window.lucide.createIcons === "function") {
    window.lucide.createIcons();
  }
}

// 3 cores semânticas: ok (verde), atencao (âmbar), problema (vermelho)
function nivelStatusSlide(slide, layoutInfo) {
  if (layoutInfo && layoutInfo.transborda) {
    return { nivel: "atencao", corPonto: "bg-amber-600", badge: "bg-amber-50 text-amber-800 border border-amber-200", icone: "alert-triangle", texto: "Atenção: ajuste de caixa" };
  }
  const st = slide.status_analise;
  if (st === "ok") {
    return { nivel: "ok", corPonto: "bg-emerald-700", badge: "bg-emerald-50 text-emerald-800 border border-emerald-200", icone: "check-circle-2", texto: "Sem pendências" };
  }
  if (st === "ambos" || st === "desatualizado") {
    return {
      nivel: "problema",
      corPonto: "bg-red-700",
      badge: "bg-red-50 text-red-800 border border-red-200",
      icone: "alert-circle",
      texto: st === "ambos" ? "Desatualizado e acessibilidade" : "Conteúdo desatualizado",
    };
  }
  if (st === "acessibilidade") {
    return { nivel: "atencao", corPonto: "bg-amber-600", badge: "bg-amber-50 text-amber-800 border border-amber-200", icone: "alert-triangle", texto: "Melhoria de acessibilidade" };
  }
  return { nivel: "atencao", corPonto: "bg-amber-600", badge: "bg-amber-50 text-amber-800 border border-amber-200", icone: "file-plus-2", texto: "Novo slide sugerido" };
}

const DECISAO_LABEL = {
  pendente: "Pendente de revisão",
  aprovado: "Atualização aprovada",
  original: "Original mantido",
  descartado: "Removido do PPTX",
};

const CATEGORIA_LABEL = {
  desatualizado: "Conteúdo desatualizado",
  alinhamento_plano: "Alinhamento ao Plano de Ensino",
  acessibilidade: "Acessibilidade",
  clareza: "Clareza pedagógica",
};

const TIPO_FONTE_LABEL = {
  web_verificada: "Fonte web verificada",
  plano_ensino: "Bibliografia do Plano",
  verificacao_manual: "Conferência manual",
};

const ORDEM_NIVEL_WCAG = { nenhum: 0, A: 1, AA: 2, AAA: 3 };

const PERFIS_WCAG_FALLBACK = {
  A: { nivel: "A", fonte_min_corpo_pt: 18, fonte_min_titulo_pt: 28, entrelinha_min: 1.0, max_palavras: 80, max_topicos: 7 },
  AA: { nivel: "AA", fonte_min_corpo_pt: 20, fonte_min_titulo_pt: 30, entrelinha_min: 1.0, max_palavras: 70, max_topicos: 6 },
  AAA: { nivel: "AAA", fonte_min_corpo_pt: 24, fonte_min_titulo_pt: 32, entrelinha_min: 1.5, max_palavras: 50, max_topicos: 5 },
};

const TIPO_ALERTA_INFO = {
  fonte_pequena: { icone: "type", label: "Tamanho de fonte (projeção)" },
  contraste: { icone: "contrast", label: "Contraste de cores" },
  excesso_texto: { icone: "align-left", label: "Densidade de texto" },
  sem_alt_text: { icone: "image-off", label: "Imagem sem texto alternativo" },
  sem_titulo: { icone: "heading", label: "Slide sem título" },
  visual: { icone: "eye", label: "Legibilidade visual" },
  entrelinha: { icone: "align-justify", label: "Entrelinha / espaçamento" },
  texto_justificado: { icone: "align-justify", label: "Texto justificado" },
  linha_longa: { icone: "move-horizontal", label: "Linha muito longa" },
  titulo_duplicado: { icone: "copy", label: "Título duplicado" },
  link_nao_descritivo: { icone: "link-2", label: "Link não descritivo" },
  imagem_de_texto: { icone: "image", label: "Possível imagem de texto" },
  siglas: { icone: "book-a", label: "Siglas / abreviações" },
};

function perfilAtualWcag() {
  const nv = state.nivelWcag || "AA";
  return state.niveisWcagData?.perfis?.[nv] || PERFIS_WCAG_FALLBACK[nv] || PERFIS_WCAG_FALLBACK.AA;
}

function mapaCriteriosWcag() {
  const mapa = {};
  (state.niveisWcagData?.criterios || []).forEach((c) => {
    mapa[c.id] = c;
  });
  return mapa;
}

async function carregarNiveisWcag() {
  try {
    const res = await fetch("/api/niveis-wcag");
    if (!res.ok) return;
    state.niveisWcagData = await res.json();
    atualizarCardsTema();
    if (state.step === 2 && state.analise) {
      renderStep2();
    }
  } catch (_) {}
}

function atualizarSeletoresNivelWcag() {
  const nv = state.nivelWcag || "AA";
  document.querySelectorAll(".nivel-wcag-card, .nivel-wcag-card-export").forEach((card) => {
    const selected = card.dataset.nivelCard === nv;
    const radio = card.querySelector('input[type="radio"]');
    if (radio) radio.checked = selected;
    card.classList.toggle("border-puc-vinho", selected);
    card.classList.toggle("bg-puc-suave/60", selected);
    card.classList.toggle("border-zinc-200", !selected);
    card.classList.toggle("bg-white", !selected);
  });
}

function definirNivelWcag(nivel, { salvar = true } = {}) {
  if (!["A", "AA", "AAA"].includes(nivel)) return;
  state.nivelWcag = nivel;
  if (state.analise) {
    state.analise.nivel_wcag_selecionado = nivel;
  }
  atualizarSeletoresNivelWcag();
  atualizarCardsTema();
  if (state.step === 2 && state.analise) {
    const deck = currentDeck();
    if (deck) renderBadgeNivelWcag(deck);
    renderListaSlidesNav();
    renderSlideAtual();
    refreshIcons();
  }
  if (salvar) agendarAutoSave();
}

function setupSeletoresNivelWcag() {
  document.querySelectorAll('input[name="nivel_wcag_step3"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) {
        definirNivelWcag(radio.value);
      }
    });
  });
  atualizarSeletoresNivelWcag();
}

function obterAlertasSlideNivel(slide) {
  if (!slide) return [];
  const nv = state.nivelWcag || "AA";
  if (slide.alertas_por_nivel && Array.isArray(slide.alertas_por_nivel[nv])) {
    return slide.alertas_por_nivel[nv];
  }
  return slide.alertas_acessibilidade || [];
}

function inferirNivelAtingidoDeck(deck) {
  if (deck?.nivel_atingido) return deck.nivel_atingido;
  const alertas = (deck?.slides || []).flatMap((s) => obterAlertasSlideNivel(s));
  const criteriosAuto = alertas.filter((a) => a.criterio && (a.verificacao || "automatica") === "automatica");
  if (criteriosAuto.some((a) => (a.nivel || "A") === "A")) return "nenhum";
  if (criteriosAuto.some((a) => a.nivel === "AA")) return "A";
  if (criteriosAuto.some((a) => a.nivel === "AAA")) return "AA";
  return "AAA";
}

function renderBadgeNivelWcag(deck) {
  const el = $("badge-nivel-wcag");
  const avisoDiv = $("aviso-nivel-divergente");
  const avisoTxt = $("aviso-nivel-divergente-texto");
  if (!el || !deck) return;
  const alvo = state.nivelWcag || deck.nivel_wcag_alvo || "AA";
  const ehDeckNovoSemAuditoria = deck.nivel_atingido == null && state.analise?.tem_arquivo_base === false;

  if (ehDeckNovoSemAuditoria) {
    el.className = "inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full border border-zinc-300 bg-zinc-50 text-puc-tinta";
    el.innerHTML = `<i data-lucide="info"></i><span>Nível: será medido na exportação · alvo ${escapeHtml(alvo)}</span>`;
  } else {
    const atingido = inferirNivelAtingidoDeck(deck);
    const okAlvo = (ORDEM_NIVEL_WCAG[atingido] || 0) >= (ORDEM_NIVEL_WCAG[alvo] || 2);
    const labelAtingido = atingido === "nenhum" ? "Nenhum" : atingido;
    el.className = okAlvo
      ? "inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full border border-emerald-300 bg-emerald-50 text-emerald-900"
      : "inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full border border-amber-300 bg-amber-50 text-amber-900";
    el.innerHTML = `<i data-lucide="${okAlvo ? "shield-check" : "shield-alert"}"></i><span>Deck original atinge: ${escapeHtml(labelAtingido)} · alvo ${escapeHtml(alvo)}</span>`;
  }

  if (avisoDiv && avisoTxt) {
    const nivelGerado = deck.nivel_wcag_alvo;
    if (nivelGerado && alvo !== nivelGerado) {
      avisoTxt.textContent = `As sugestões da IA foram geradas para o nível ${nivelGerado}. Os alertas já mostram o nível ${alvo}; para sugestões no nível ${alvo}, refaça a análise.`;
      avisoDiv.classList.remove("hidden");
    } else {
      avisoDiv.classList.add("hidden");
    }
  }
}

function slideAbaixoDoNivelAlvo(slide) {
  const alvo = state.nivelWcag || "AA";
  const lim = ORDEM_NIVEL_WCAG[alvo] || 2;
  return obterAlertasSlideNivel(slide).some((a) => {
    if (!a.criterio) return false;
    if ((a.verificacao || "automatica") !== "automatica") return false;
    const nv = a.nivel || mapaCriteriosWcag()[a.criterio]?.nivel || "AA";
    return (ORDEM_NIVEL_WCAG[nv] || 2) <= lim;
  });
}

function authHeaders(extra = {}) {
  const h = { ...extra };
  if (state.token) h["Authorization"] = `Bearer ${state.token}`;
  return h;
}

function renderTextoExpansivel(texto, limite = LIMITE_LER_MAIS) {
  const limpo = String(texto ?? "").trim();
  if (!limpo) return "";
  if (limpo.length <= limite) return `<span>${escapeHtml(limpo)}</span>`;
  const curto = limpo.slice(0, limite).trimEnd() + "…";
  return `
    <span class="expansivel-wrap">
      <span class="expansivel-curto">${escapeHtml(curto)}</span>
      <span class="expansivel-completo hidden">${escapeHtml(limpo)}</span>
      <button type="button" onclick="toggleLerMais(this)" class="ml-1.5 text-puc-vinho font-semibold hover:underline text-sm">
        Ler mais
      </button>
    </span>
  `;
}

window.toggleLerMais = function (btn) {
  const wrap = btn.closest(".expansivel-wrap");
  if (!wrap) return;
  const curto = wrap.querySelector(".expansivel-curto");
  const completo = wrap.querySelector(".expansivel-completo");
  const expandido = !completo.classList.contains("hidden");
  curto.classList.toggle("hidden", !expandido);
  completo.classList.toggle("hidden", expandido);
  btn.textContent = expandido ? "Ler mais" : "Ler menos";
};

function showAlert(msg, type = "error") {
  const box = $("global-alert");
  const text = $("global-alert-text");
  const styles = {
    error: "bg-red-50 border-red-200 text-red-800",
    success: "bg-emerald-50 border-emerald-200 text-emerald-800",
    info: "bg-amber-50 border-amber-200 text-amber-900",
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

function currentTurma() {
  return state.turmas.find((t) => t.id === Number(state.turmaAtivaId)) || null;
}

// ==================== ITEM 2.2: LINK BIBLIOTECA PUCPR ====================
const _TITULO_GENERICO_RE = /^(?:fonte|sem fonte|recomenda[cç][aã]o pedag[oó]gica|plano de ensino|n[aã]o informad[ao]|conferir|verifica[cç][aã]o manual)/i;

function montarUrlBibliotecaPucpr(ref) {
  let titulo = String(ref?.titulo || "").replace(/\s+/g, " ").trim();
  titulo = titulo.replace(/\s*\(fonte externa[^)]*\)\s*/gi, "").trim();
  if (titulo.length < 4 || _TITULO_GENERICO_RE.test(titulo)) {
    return null;
  }
  return `https://pergamum-biblioteca.pucpr.br/pesquisa_geral?for=LIVRE&q=${encodeURIComponent(titulo.slice(0, 120))}&page=1&perPage=20`;
}

// ==================== ITEM 2.5: VERIFICADOR DE TRANSBORDO LOCAL (ESPELHO DO PYTHON) ====================
function verificarTransbordoLocal(titulo, topicos, tituloPt, corpoPt, temImagem) {
  const larguraIn = temImagem ? 6.2 : 11.2;
  const alturaCaixaIn = 4.45;

  const medir = (pt) => {
    const charW = (pt / 72) * 0.52;
    const charsPorLinha = Math.max(12, Math.floor(larguraIn / charW));
    const altLinha = (pt / 72) * 1.25;
    const espacoBullet = 12 / 72;
    let hOverflow = false;
    let altTotal = 0;

    for (const item of topicos) {
      const limpo = String(item || "").trim();
      if (!limpo) continue;
      const txt = `•  ${limpo}`;
      for (const palavra of txt.split(/\s+/)) {
        if (palavra.length * charW > larguraIn * 1.02) hOverflow = true;
      }
      let linhas = 1;
      let col = 0;
      for (const palavra of txt.split(/\s+/)) {
        const tam = palavra.length;
        if (col === 0) col = tam;
        else if (col + 1 + tam <= charsPorLinha) col += 1 + tam;
        else { linhas += 1; col = tam; }
        if (col > charsPorLinha) {
          linhas += Math.ceil(col / charsPorLinha) - 1;
          col = col % charsPorLinha;
        }
      }
      altTotal += linhas * altLinha + espacoBullet;
    }
    return { hOverflow, vOverflow: altTotal > alturaCaixaIn };
  };

  const charWTit = (tituloPt / 72) * 0.52;
  const charsTit = Math.max(10, Math.floor(10.4 / charWTit));
  const linhasTit = Math.max(1, Math.ceil((titulo || "").trim().length / charsTit));
  const titV = linhasTit * (tituloPt / 72) * 1.15 > 1.15;

  const res = medir(corpoPt);
  const transborda = res.hOverflow || res.vOverflow || titV;
  const avisoFontePequena = corpoPt < FONTE_MINIMA || tituloPt < FONTE_MINIMA;

  if (!transborda) {
    return { transborda: false, fonteSugerida: null, sugerirDividir: false, avisoFontePequena, mensagem: "" };
  }

  let fonteCabivel = null;
  for (let cand = Math.min(corpoPt - 1, 28); cand >= FONTE_MINIMA; cand--) {
    const r = medir(cand);
    if (!r.hOverflow && !r.vOverflow && !titV) {
      fonteCabivel = cand;
      break;
    }
  }

  if (fonteCabivel !== null) {
    return {
      transborda: true,
      fonteSugerida: fonteCabivel,
      sugerirDividir: false,
      avisoFontePequena,
      mensagem: `Texto não cabe na caixa em ${corpoPt}pt — sugerimos reduzir para ${fonteCabivel}pt.`,
    };
  }
  return {
    transborda: true,
    fonteSugerida: FONTE_MINIMA,
    sugerirDividir: true,
    avisoFontePequena,
    mensagem: "Texto não cabe na caixa mesmo em 18pt — sugerimos dividir em 2 slides ou resumir.",
  };
}

function calcularFonteRecomendadaLocal(titulo, topicos, temImagem) {
  let titPt = 36;
  for (const cand of [40, 36, 32]) {
    const charW = (cand / 72) * 0.52;
    const chars = Math.max(10, Math.floor(10.4 / charW));
    const linhas = Math.max(1, Math.ceil((titulo || "").trim().length / chars));
    if (linhas * (cand / 72) * 1.15 <= 1.15) {
      titPt = cand;
      break;
    }
  }
  let corpoPt = FONTE_MINIMA;
  for (const cand of [26, 24, 22, 20, 18]) {
    const res = verificarTransbordoLocal(titulo, topicos, titPt, cand, temImagem);
    if (!res.transborda) {
      corpoPt = cand;
      break;
    }
  }
  return { tituloPt: titPt, corpoPt };
}

// ==================== AUTENTICAÇÃO E TURMAS ====================
async function restaurarSessaoAuth() {
  if (!state.token) {
    atualizarUIAuth();
    return;
  }
  try {
    const res = await fetch("/api/auth/me", { headers: authHeaders() });
    if (!res.ok) throw new Error("sessao expirada");
    const data = await res.json();
    state.professor = data.professor;
    await carregarTurmas();
  } catch {
    state.token = "";
    state.professor = null;
    localStorage.removeItem("atualizaaula_token");
  }
  atualizarUIAuth();
}

function atualizarUIAuth() {
  const logado = Boolean(state.professor);
  const nomeEl = $("header-prof-nome");
  if (nomeEl) {
    nomeEl.textContent = logado ? state.professor.nome : "Visitante";
    nomeEl.disabled = !logado;
    nomeEl.title = logado ? "Abrir Meu perfil" : "";
  }
  $("btn-abrir-login").classList.toggle("hidden", logado);
  $("btn-abrir-cadastro")?.classList.toggle("hidden", logado);
  $("btn-sair").classList.toggle("hidden", !logado);
  $("painel-turmas-convite").classList.toggle("hidden", logado);
  $("painel-turmas-logado").classList.toggle("hidden", !logado);
  $("btn-salvar-plano-turma").classList.toggle("hidden", !logado);
  $("btn-salvar-revisao").classList.toggle("hidden", !logado);
}

async function loginDemo() {
  try {
    const res = await fetch("/api/auth/demo", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Falha no login demo.");
    state.token = data.token;
    state.professor = data.professor;
    localStorage.setItem("atualizaaula_token", state.token);
    $("modal-login").classList.add("hidden");
    await carregarTurmas();
    atualizarUIAuth();
    showAlert(`Sessão iniciada como ${state.professor.nome}.`, "success");
  } catch (err) {
    showAlert(err.message, "error");
  }
}

async function carregarTurmas() {
  if (!state.token) return;
  const res = await fetch("/api/turmas", { headers: authHeaders() });
  if (!res.ok) return;
  const data = await res.json();
  state.turmas = data.turmas || [];
  const sel = $("select-turma");
  if (!state.turmas.length) {
    sel.innerHTML = `<option value="">Nenhuma turma criada ainda</option>`;
    state.turmaAtivaId = null;
    $("turma-biblio-resumo").classList.add("hidden");
    $("lista-revisoes-salvas").innerHTML = `<p class="text-puc-apoio">Crie uma turma para salvar revisões.</p>`;
    return;
  }
  if (!state.turmaAtivaId || !state.turmas.some((t) => t.id === Number(state.turmaAtivaId))) {
    state.turmaAtivaId = state.turmas[0].id;
  }
  sel.innerHTML = state.turmas
    .map((t) => `<option value="${t.id}" ${t.id === Number(state.turmaAtivaId) ? "selected" : ""}>${escapeHtml(t.materia)}${t.codigo_turma ? ` · ${escapeHtml(t.codigo_turma)}` : ""} (${escapeHtml(t.semestre)})</option>`)
    .join("");
  await aplicarTurmaAtiva();
}

function formatarDataBr(isoStr) {
  if (!isoStr) return "data recente";
  const m = String(isoStr).match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : isoStr.slice(0, 10);
}

function resumirPlanoTextoLocal(texto, bibliografiaLista) {
  const txt = texto || "";
  const teMatches = txt.match(/\bTE\s*[-–:]?\s*\d+\b/gi) || [];
  let temasSet = new Set(teMatches.map((m) => m.toUpperCase().replace(/[^A-Z0-9]/g, "")));
  if (temasSet.size === 0) {
    const unidMatches = txt.match(/\b(?:Unidade|Tema|M[oó]dulo)\s+\d+\b/gi) || [];
    temasSet = new Set(unidMatches.map((m) => m.toUpperCase().replace(/\s+/g, "")));
  }
  const raMatches = txt.match(/\bRA\s*[-–:]?\s*\d+\b/gi) || [];
  const rasSet = new Set(raMatches.map((m) => m.toUpperCase().replace(/[^A-Z0-9]/g, "")));
  const bibCount = Array.isArray(bibliografiaLista) && bibliografiaLista.length
    ? bibliografiaLista.length
    : (txt.match(/^\s*(?:[-•*]|\d+[.)])\s+.{15,}/gm) || []).length;
  return { temas: temasSet.size, ras: rasSet.size, bibliografia: bibCount };
}

async function aplicarTurmaAtiva() {
  const turma = currentTurma();
  const bibBox = $("turma-biblio-resumo");
  const revBox = $("lista-revisoes-salvas");
  const reapBox = $("plano-reaproveitado-box");
  const uploadBox = $("plano-upload-container");
  const wrapPadrao = $("wrap-salvar-plano-padrao");

  if (!turma) {
    bibBox.classList.add("hidden");
    revBox.innerHTML = "";
    reapBox.classList.add("hidden");
    uploadBox.classList.remove("hidden");
    wrapPadrao.classList.add("hidden");
    state.usandoPlanoReaproveitado = false;
    return;
  }

  // Item 2: Reaproveitamento automático com bloco de arquivo + resumo extraído (TE, RA, Bibliografia)
  if (turma.plano_ensino_texto && turma.plano_ensino_texto.trim()) {
    state.usandoPlanoReaproveitado = true;
    $("input-plano-texto").value = turma.plano_ensino_texto;
    const dataFmt = formatarDataBr(turma.atualizado_em);
    const nomePlano = turma.plano_ensino_nome || "Plano de Ensino salvo";
    const elNome = $("plano-reaproveitado-nome");
    elNome.textContent = nomePlano;
    elNome.title = nomePlano;
    $("plano-reaproveitado-meta").textContent = `Último plano usado nesta turma · enviado em ${dataFmt}`;
    const stats = resumirPlanoTextoLocal(turma.plano_ensino_texto, turma.bibliografia);
    $("plano-stat-temas").textContent = String(stats.temas);
    $("plano-stat-ras").textContent = String(stats.ras);
    $("plano-stat-biblio").textContent = String(stats.bibliografia);
    const prevEl = $("plano-reaproveitado-preview");
    prevEl.textContent = turma.plano_ensino_texto;
    prevEl.classList.add("hidden");
    reapBox.classList.remove("hidden");
    uploadBox.classList.add("hidden");
    wrapPadrao.classList.add("hidden");
    $("chk-salvar-plano-padrao").checked = false;
  } else {
    state.usandoPlanoReaproveitado = false;
    $("input-plano-texto").value = "";
    reapBox.classList.add("hidden");
    uploadBox.classList.remove("hidden");
    wrapPadrao.classList.add("hidden");
  }
  refreshIcons();
  if (turma.bibliografia && turma.bibliografia.length) {
    bibBox.classList.remove("hidden");
    bibBox.innerHTML = `
      <details>
        <summary class="font-semibold text-puc-vinho hover:underline">
          ${turma.bibliografia.length} obras identificadas na bibliografia do plano (ver lista)
        </summary>
        <ul class="list-disc pl-5 space-y-1 mt-2 text-puc-tinta">
          ${turma.bibliografia.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}
        </ul>
      </details>
    `;
  } else {
    bibBox.classList.add("hidden");
  }

  const res = await fetch(`/api/turmas/${turma.id}/revisoes`, { headers: authHeaders() });
  if (!res.ok) return;
  const data = await res.json();
  const revs = data.revisoes || [];
  if (!revs.length) {
    revBox.innerHTML = `<p class="text-puc-apoio">Nenhuma revisão salva nesta turma ainda.</p>`;
  } else {
    revBox.innerHTML = revs
      .map((r) => `
        <button type="button" onclick="abrirRevisaoSalva(${r.id})"
          class="w-full text-left py-2 px-2.5 rounded-lg hover:bg-zinc-100 flex items-center justify-between gap-2 transition">
          <span class="font-medium text-puc-tinta truncate">${escapeHtml(r.nome_arquivo)}</span>
          <span class="text-puc-apoio shrink-0">${escapeHtml((r.atualizado_em || "").slice(0, 16))}</span>
        </button>
      `)
      .join("");
  }
}

window.abrirRevisaoSalva = async function (revisaoId) {
  try {
    const res = await fetch(`/api/revisoes/${revisaoId}`, { headers: authHeaders() });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Não foi possível abrir a revisão.");
    const rev = data.revisao;
    state.revisaoSalvaId = rev.id;
    state.analise = rev.analise;
    state.deckIndex = 0;
    state.slideIndex = 0;
    state.decisoes = rev.decisoes || {};
    state.edicoes = rev.edicoes || {};
    state.tema = rev.tema || "pucpr";
    state.nivelWcag = rev.analise?.nivel_wcag_selecionado || rev.analise?.decks?.[0]?.nivel_wcag_alvo || "AA";
    atualizarSeletoresNivelWcag();
    state.preservarDesign = Boolean(rev.preservar_design);
    state.solicitacoesAquisicao = rev.solicitacoes_aquisicao || {};
    inicializarFontesELayout(rev.analise);
    $("chk-preservar-design").checked = state.preservarDesign;
    goToStep(2);
    showAlert(`Revisão "${rev.nome_arquivo}" restaurada.`, "success");
  } catch (err) {
    showAlert(err.message, "error");
  }
};

let _autoSaveTimeout = null;
function agendarAutoSave() {
  if (!state.token || !state.turmaAtivaId || !state.analise) return;
  clearTimeout(_autoSaveTimeout);
  _autoSaveTimeout = setTimeout(() => salvarRevisaoAtual(true), 1400);
}

async function salvarRevisaoAtual(silencioso = false) {
  const deck = currentDeck();
  if (!state.token || !state.turmaAtivaId || !state.analise || !deck) return;
  try {
    state.analise.nivel_wcag_selecionado = state.nivelWcag;
    const res = await fetch("/api/revisoes", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        turma_id: Number(state.turmaAtivaId),
        revisao_id: state.revisaoSalvaId,
        sessao_id: state.analise.sessao_id,
        nome_arquivo: deck.nome_arquivo,
        analise: state.analise,
        decisoes: state.decisoes,
        edicoes: state.edicoes,
        tema: state.tema,
        nivel_wcag: state.nivelWcag || "AA",
        preservar_design: state.preservarDesign,
        solicitacoes_aquisicao: state.solicitacoesAquisicao,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Erro ao salvar.");
    state.revisaoSalvaId = data.revisao.id;
    const hora = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    const badge = $("badge-autosave");
    badge.textContent = `Salvo às ${hora}`;
    badge.classList.remove("hidden");
    if (!silencioso) showAlert("Alterações salvas na turma.", "success");
  } catch (err) {
    if (!silencioso) showAlert(`Não foi possível salvar: ${err.message}`, "error");
  }
}

// ==================== ITEM 2.1 & ITEM 4: PROGRESSO REAL REUTILIZÁVEL ====================
async function executarJobComProgressoReal(endpointIniciar, fd, tituloOverlay = "Analisando materiais") {
  state.analisando = true;
  const overlay = $("overlay-analise");
  const tituloEl = $("overlay-titulo");
  const bar = $("analise-progress-bar");
  const etapaEl = $("analise-etapa-atual");
  const slidesEl = $("analise-progresso-slides");
  const etaEl = $("analise-eta-texto");

  if (tituloEl) tituloEl.textContent = tituloOverlay;
  overlay.classList.remove("hidden");
  document.body.style.overflow = "hidden";
  bar.style.width = "8%";
  etapaEl.textContent = "Preparando dados…";
  slidesEl.textContent = "Iniciando…";
  etaEl.textContent = "Calculando tempo estimado…";
  refreshIcons();

  try {
    const resInit = await fetch(endpointIniciar, { method: "POST", body: fd });
    const initData = await resInit.json();
    if (!resInit.ok) throw new Error(initData.detail || "Falha ao iniciar processamento.");

    const jobId = initData.job_id;
    slidesEl.textContent = `0 de ${initData.total_slides} slides`;
    etaEl.textContent = "Calculando tempo estimado…";

    const prazoFinal = Date.now() + 20 * 60 * 1000; // 3.2: prazo máximo de 20 minutos
    while (true) {
      if (Date.now() > prazoFinal) {
        throw new Error("A análise excedeu o prazo limite de 20 minutos. Tente novamente com menos slides por vez.");
      }
      await new Promise((r) => setTimeout(r, 900));
      const resSt = await fetch(`/api/analisar/status/${jobId}`);
      const st = await resSt.json();
      if (!resSt.ok) throw new Error(st.detail || "Erro ao consultar progresso.");

      etapaEl.textContent = st.etapa || "Processando…";
      bar.style.width = `${Math.max(8, st.progresso_pct || 10)}%`;
      slidesEl.textContent = `${st.slides_processados} de ${st.total_slides} slides`;
      etaEl.textContent = st.eta_texto || "Calculando tempo estimado…";

      if (st.status === "concluido") {
        bar.style.width = "100%";
        return st.resultado;
      }
      if (st.status === "erro") {
        throw new Error(st.erro || "Falha durante o processamento.");
      }
    }
  } finally {
    state.analisando = false;
    overlay.classList.add("hidden");
    document.body.style.overflow = "";
  }
}

async function executarAnaliseComProgressoReal(fd) {
  return executarJobComProgressoReal("/api/analisar/iniciar", fd, "Analisando materiais");
}

// ==================== STATUS DO SISTEMA ====================
async function carregarStatusSistema() {
  try {
    const res = await fetch("/api/status-sistema");
    const data = await res.json();
    const dot = $("dot-status-sistema");
    if (dot) dot.className = `w-2 h-2 rounded-full ${data.ok ? "bg-emerald-600" : "bg-amber-600"}`;
    const lista = $("lista-status-modulos");
    if (lista && Array.isArray(data.modulos)) {
      lista.innerHTML = data.modulos
        .map((m) => {
          const ativo = m.status === "ativo";
          return `
            <div class="py-3 flex items-center justify-between gap-4">
              <div>
                <div class="font-semibold text-puc-tinta">${escapeHtml(m.nome)}</div>
                <div class="text-puc-apoio">${escapeHtml(m.detalhe || "")}</div>
              </div>
              <span class="shrink-0 font-semibold ${ativo ? "text-emerald-700" : "text-amber-700"}">
                ${ativo ? "Ativo" : "Pendente"}
              </span>
            </div>
          `;
        })
        .join("");
    }
  } catch {
    const dot = $("dot-status-sistema");
    if (dot) dot.className = "w-2 h-2 rounded-full bg-red-700";
  }
}

// ==================== NAVEGAÇÃO ====================
function goToStep(step) {
  if (state.analisando) return;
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
    if (n === step) {
      btn.className = "step-pill shrink-0 px-3.5 py-1.5 rounded-lg font-semibold bg-white text-puc-vinho shadow-xs transition";
      btn.setAttribute("aria-current", "step");
    } else if (n < step) {
      btn.className = "step-pill shrink-0 px-3.5 py-1.5 rounded-lg font-medium text-white/85 hover:bg-white/15 transition";
      btn.removeAttribute("aria-current");
    } else {
      btn.className = "step-pill shrink-0 px-3.5 py-1.5 rounded-lg font-medium text-white/55 hover:text-white hover:bg-white/10 transition";
      btn.removeAttribute("aria-current");
    }
  });

  if (step === 2) renderStep2();
  if (step === 3) renderStep3();
  refreshIcons();
}

function inicializarFontesELayout(data) {
  state.fontesSlide = {};
  state.layoutSlide = {};
  data.decks.forEach((deck) => {
    deck.slides.forEach((slide) => {
      const k = slideKey(deck.deck_id, slide.id);
      const ed = state.edicoes[k] || slide.sugerido;
      const temImg = Boolean(slide.ilustracao_url || (slide.original?.imagens || []).some((i) => i.url));
      // Item 9: calcula e aplica automaticamente o tamanho de fonte recomendado
      const rec = calcularFonteRecomendadaLocal(ed.titulo, ed.topicos || [], temImg);
      state.fontesSlide[k] = { tituloPt: rec.tituloPt, corpoPt: rec.corpoPt, manual: false };
      state.layoutSlide[k] = verificarTransbordoLocal(
        ed.titulo, ed.topicos || [], rec.tituloPt, rec.corpoPt, temImg
      );
    });
  });
}

function carregarAnalise(data) {
  state.analise = data;
  state.revisaoSalvaId = null;
  state.deckIndex = 0;
  state.slideIndex = 0;
  state.filtroSidebar = "todos";
  state.decisoes = {};
  state.edicoes = {};
  state.linksSlide = {};

  data.decks.forEach((deck) => {
    deck.slides.forEach((slide) => {
      const k = slideKey(deck.deck_id, slide.id);
      state.decisoes[k] = !slide.eh_novo && slide.status_analise === "ok" ? "original" : "pendente";
      state.edicoes[k] = {
        titulo: slide.sugerido.titulo || "",
        topicos: [...(slide.sugerido.topicos || [])],
        notas: slide.sugerido.notas || "",
      };
    });
  });

  inicializarFontesELayout(data);
  goToStep(2);
  agendarAutoSave();
}

function renderListaDecksSelecionados() {
  const lista = $("lista-decks-selecionados");
  if (!lista) return;
  lista.innerHTML = "";
  state.arquivosDecks.forEach((f, idx) => {
    const li = document.createElement("li");
    li.className = "py-1.5 flex items-center justify-between gap-2";
    li.innerHTML = `
      <span class="truncate font-medium text-puc-tinta">${escapeHtml(f.name)}</span>
      <div class="flex items-center gap-2 shrink-0">
        <span class="text-puc-apoio text-xs">${Math.max(1, Math.round(f.size / 1024))} KB</span>
        <button type="button" onclick="removerArquivoDeck(${idx})" aria-label="Remover ${escapeHtml(f.name)}"
          class="min-h-[44px] min-w-[44px] px-3 inline-flex items-center justify-center rounded-lg text-xs font-semibold text-red-700 hover:bg-red-50 transition">
          Remover
        </button>
      </div>
    `;
    lista.appendChild(li);
  });
  const escopoAuto = state.arquivosDecks.length > 1 ? "plano_inteiro" : "aula_unica";
  const radio = document.querySelector(`input[name="escopo_analise"][value="${escopoAuto}"]`);
  if (radio) radio.checked = true;
}

function adicionarArquivosDecks(fileList) {
  const recebidos = Array.from(fileList || []);
  const invalidos = [];
  recebidos.forEach((f) => {
    const nome = (f.name || "").toLowerCase();
    if (!nome.endsWith(".pptx") && !nome.endsWith(".pdf")) {
      invalidos.push(f.name || "arquivo");
      return;
    }
    const jaExiste = state.arquivosDecks.some(
      (ex) => ex.name === f.name && ex.size === f.size && ex.lastModified === f.lastModified
    );
    if (!jaExiste) state.arquivosDecks.push(f);
  });
  const inp = $("input-decks");
  if (inp) inp.value = "";
  if (invalidos.length) {
    showAlert(`Formato inválido ignorado (${invalidos.join(", ")}). Envie apenas .pptx ou .pdf.`, "info");
  }
  renderListaDecksSelecionados();
}

window.removerArquivoDeck = function (idx) {
  state.arquivosDecks.splice(idx, 1);
  renderListaDecksSelecionados();
};

function definirArquivoPlano(file) {
  const bar = $("plano-arquivo-selecionado");
  const nomeEl = $("plano-arquivo-nome");
  const tamEl = $("plano-arquivo-tamanho");
  const lbl = $("label-plano-arquivo");
  const inp = $("input-plano-arquivo");
  if (inp) inp.value = "";

  if (!file) {
    state.arquivoPlano = null;
    if (bar) bar.classList.add("hidden");
    if (lbl) lbl.textContent = "Arraste ou selecione PDF / DOCX do Plano de Ensino";
    return;
  }
  const nomeLow = (file.name || "").toLowerCase();
  if (![".pdf", ".docx", ".txt"].some((ext) => nomeLow.endsWith(ext))) {
    showAlert("Formato inválido para o Plano de Ensino. Use .pdf, .docx ou .txt.", "error");
    return;
  }
  state.arquivoPlano = file;
  if (lbl) lbl.textContent = `Selecionado: ${file.name}`;
  if (nomeEl) nomeEl.textContent = file.name;
  if (tamEl) tamEl.textContent = `${Math.max(1, Math.round(file.size / 1024))} KB`;
  if (bar) bar.classList.remove("hidden");
  refreshIcons();
}

function limparArquivosSelecionados() {
  state.arquivosDecks = [];
  renderListaDecksSelecionados();
  definirArquivoPlano(null);
}

// ==================== ETAPA 1 ====================
function setupStep1() {
  $("select-turma").addEventListener("change", (e) => {
    state.turmaAtivaId = Number(e.target.value);
    aplicarTurmaAtiva();
  });

  // Item 1: Botão "Enviar outro plano de ensino"
  $("btn-trocar-plano").addEventListener("click", () => {
    state.usandoPlanoReaproveitado = false;
    $("plano-upload-container").classList.remove("hidden");
    $("wrap-salvar-plano-padrao").classList.remove("hidden");
    $("wrap-salvar-plano-padrao").classList.add("flex");
    $("input-plano-texto").value = "";
    definirArquivoPlano(null);
  });

  $("btn-remover-plano-arquivo")?.addEventListener("click", () => {
    definirArquivoPlano(null);
  });

  // Item 5: Alternância Atualizar antiga vs Criar apresentação nova
  const setModoEnvio = (modo) => {
    state.modoEnvio = modo;
    const criar = modo === "criar";
    $("painel-modo-atualizar").classList.toggle("hidden", criar);
    $("painel-modo-criar").classList.toggle("hidden", !criar);
    $("btn-analisar").classList.toggle("hidden", criar);
    $("btn-gerar-apresentacao").classList.toggle("hidden", !criar);
    $("tab-modo-atualizar").className = !criar
      ? "flex-1 py-2 rounded-md bg-white text-puc-tinta shadow-xs transition"
      : "flex-1 py-2 rounded-md text-puc-apoio hover:text-puc-tinta transition";
    $("tab-modo-criar").className = criar
      ? "flex-1 py-2 rounded-md bg-white text-puc-tinta shadow-xs transition"
      : "flex-1 py-2 rounded-md text-puc-apoio hover:text-puc-tinta transition";
  };
  $("tab-modo-atualizar").addEventListener("click", () => setModoEnvio("atualizar"));
  $("tab-modo-criar").addEventListener("click", () => setModoEnvio("criar"));

  $("btn-gerar-apresentacao").addEventListener("click", async () => {
    const tema = $("input-tema-nova-aula").value.trim();
    const planoFile = state.arquivoPlano;
    const planoTexto = $("input-plano-texto").value.trim();
    if (!tema) {
      showAlert("Informe a aula ou tema do Plano de Ensino para criar a apresentação.", "error");
      return;
    }
    if (!planoFile && !planoTexto) {
      showAlert("Selecione uma turma com Plano de Ensino salvo ou envie/cole o plano ao lado.", "error");
      return;
    }
    const btn = $("btn-gerar-apresentacao");
    btn.disabled = true;
    hideAlert();
    try {
      const fd = new FormData();
      fd.append("tema_aula", tema);
      if (planoFile) fd.append("plano_arquivo", planoFile);
      if (planoTexto) fd.append("plano_texto", planoTexto);
      const turma = currentTurma();
      if (turma?.materia) fd.append("nome_materia", turma.materia);
      fd.append("nivel_wcag", state.nivelWcag || "AA");

      const data = await executarJobComProgressoReal(
        "/api/gerar-apresentacao/iniciar",
        fd,
        "Criando apresentação nova"
      );
      limparArquivosSelecionados();
      carregarAnalise(data);
    } catch (err) {
      showAlert(`Erro ao criar apresentação: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      refreshIcons();
    }
  });

  $("btn-salvar-plano-turma").addEventListener("click", async () => {
    if (!state.turmaAtivaId) return;
    const fd = new FormData();
    const planoFile = state.arquivoPlano;
    if (planoFile) fd.append("plano_arquivo", planoFile);
    fd.append("plano_texto", $("input-plano-texto").value.trim());
    try {
      const res = await fetch(`/api/turmas/${state.turmaAtivaId}/plano`, {
        method: "PUT",
        headers: authHeaders(),
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao salvar plano.");
      definirArquivoPlano(null);
      await carregarTurmas();
      showAlert("Plano de Ensino e bibliografia salvos na turma.", "success");
    } catch (err) {
      showAlert(err.message, "error");
    }
  });

  $("input-plano-arquivo").addEventListener("change", (e) => {
    const file = e.target.files?.[0] || null;
    if (file) definirArquivoPlano(file);
  });

  $("input-decks").addEventListener("change", (e) => {
    adicionarArquivosDecks(e.target.files);
  });

  $("btn-analisar").addEventListener("click", async () => {
    if (!state.arquivosDecks.length) {
      showAlert("Selecione pelo menos 1 arquivo PPTX ou PDF para analisar.", "error");
      return;
    }

    const btn = $("btn-analisar");
    btn.disabled = true;
    hideAlert();

    try {
      const fd = new FormData();
      const planoFile = state.arquivoPlano;
      if (planoFile) fd.append("plano_arquivo", planoFile);
      const planoTexto = $("input-plano-texto").value.trim();
      if (planoTexto) fd.append("plano_texto", planoTexto);

      // Item 1: Se o professor enviou outro plano e marcou "Salvar como padrão da turma"
      if (state.token && state.turmaAtivaId && $("chk-salvar-plano-padrao").checked && (planoFile || planoTexto)) {
        const fdPlano = new FormData();
        if (planoFile) fdPlano.append("plano_arquivo", planoFile);
        fdPlano.append("plano_texto", planoTexto);
        await fetch(`/api/turmas/${state.turmaAtivaId}/plano`, {
          method: "PUT",
          headers: authHeaders(),
          body: fdPlano,
        }).catch(() => {});
      }
      const escopoEl = document.querySelector('input[name="escopo_analise"]:checked');
      fd.append("escopo_analise", escopoEl ? escopoEl.value : "aula_unica");
      fd.append("nivel_wcag", state.nivelWcag || "AA");
      state.arquivosDecks.forEach((f) => fd.append("decks", f));

      const data = await executarAnaliseComProgressoReal(fd);
      limparArquivosSelecionados();
      carregarAnalise(data);
    } catch (err) {
      showAlert(`Erro na análise: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
    }
  });

  $("btn-exemplo").addEventListener("click", async () => {
    const btn = $("btn-exemplo");
    btn.disabled = true;
    btn.textContent = "Carregando…";
    hideAlert();
    try {
      let res = await fetch("/api/exemplo");
      if (!res.ok) res = await fetch("/exemplos/resposta_exemplo.json");
      if (!res.ok) throw new Error("Não foi possível carregar o exemplo pronto.");
      const data = await res.json();
      limparArquivosSelecionados();
      carregarAnalise(data);
    } catch (err) {
      showAlert(`Erro ao carregar exemplo: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Carregar exemplo pronto";
    }
  });
}

// ==================== ETAPA 2 ====================
function renderStep2() {
  const deck = currentDeck();
  if (!deck) return;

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
  $("deck-resumo").innerHTML = renderTextoExpansivel(deck.resumo_geral);
  $("score-acessibilidade-badge").textContent = `Acessibilidade original: ${deck.score_acessibilidade_antes}/100`;
  renderBadgeNivelWcag(deck);

  renderMatrizCobertura();
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
}

window.irParaSlidePorId = function (deckId, slideId) {
  const dIdx = state.analise.decks.findIndex((d) => d.deck_id === deckId);
  if (dIdx >= 0) state.deckIndex = dIdx;
  const deck = currentDeck();
  if (!deck) return;
  const sIdx = deck.slides.findIndex((s) => s.id === slideId);
  if (sIdx >= 0) {
    state.slideIndex = sIdx;
    renderListaSlidesNav();
    renderSlideAtual();
    refreshIcons();
    $("slide-header-bar").scrollIntoView({ behavior: "smooth", block: "center" });
  }
};

window.abrirItemCobertura = function (itemIdx, ev) {
  if (ev) {
    ev.stopPropagation();
    ev.preventDefault();
  }
  const cob = state.analise?.cobertura_plano;
  const item = cob?.itens?.[itemIdx];
  if (!item) return;

  // 1. Tenta localizar pelo slide_sugerido_id ou slides_relacionados em qualquer deck
  const alvos = [];
  if (item.slide_sugerido_id) alvos.push([currentDeck()?.deck_id || "deck-1", item.slide_sugerido_id]);
  if (item.slides_relacionados && item.slides_relacionados.length) {
    item.slides_relacionados.forEach((ref) => {
      const partes = String(ref).split(":");
      if (partes.length === 2) alvos.push([partes[0], partes[1]]);
      else alvos.push([currentDeck()?.deck_id || "deck-1", partes[0]]);
    });
  }

  for (const [dId, sId] of alvos) {
    const dIdx = state.analise.decks.findIndex((d) => d.deck_id === dId);
    const deckCand = dIdx >= 0 ? state.analise.decks[dIdx] : currentDeck();
    if (!deckCand) continue;
    const sIdx = deckCand.slides.findIndex((s) => s.id === sId);
    if (sIdx >= 0) {
      if (dIdx >= 0) state.deckIndex = dIdx;
      state.slideIndex = sIdx;
      if (state.step !== 2) goToStep(2);
      renderListaSlidesNav();
      renderSlideAtual();
      refreshIcons();
      $("slide-header-bar").scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
  }

  // 2. Antes de criar, procura slide novo já existente não vinculado a outro item cujo título compartilhe >=2 palavras (4+ letras)
  const deck = currentDeck();
  if (!deck) return;
  const extrairPalavras4 = (txt) =>
    new Set(
      String(txt || "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .split(/[^a-z0-9]+/)
        .filter((w) => w.length >= 4)
    );
  const palavrasTopico = extrairPalavras4(item.topico);
  const idsUsados = new Set(
    (cob?.itens || [])
      .filter((it) => it !== item && it.slide_sugerido_id)
      .map((it) => it.slide_sugerido_id)
  );
  if (palavrasTopico.size >= 2) {
    const idxExistente = deck.slides.findIndex((s) => {
      if (!s.eh_novo || idsUsados.has(s.id)) return false;
      const kCand = slideKey(deck.deck_id, s.id);
      const titCand = state.edicoes[kCand]?.titulo || s.sugerido?.titulo || "";
      const palavrasTit = extrairPalavras4(titCand);
      let comuns = 0;
      palavrasTopico.forEach((p) => {
        if (palavrasTit.has(p)) comuns++;
      });
      return comuns >= 2;
    });
    if (idxExistente >= 0) {
      item.slide_sugerido_id = deck.slides[idxExistente].id;
      state.slideIndex = idxExistente;
      if (state.step !== 2) goToStep(2);
      renderMatrizCobertura();
      renderListaSlidesNav();
      renderSlideAtual();
      refreshIcons();
      agendarAutoSave();
      $("slide-header-bar").scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
  }

  // 3. Se o slide sugerido ainda não existe na lista, cria como pendente e abre direto no editor
  const novoId = `s-cob-${Date.now().toString(36)}`;
  const novoSlide = {
    id: novoId,
    numero: deck.slides.length + 1,
    eh_novo: true,
    status_analise: "novo_slide",
    original: null,
    sugerido: {
      titulo: item.topico || "Novo slide sugerido",
      topicos: [
        `Unidade: ${item.unidade || "Plano de Ensino"}`,
        item.observacao || "Conteúdo adicionado para cobrir lacuna identificada no Plano de Ensino.",
      ],
      notas: `Slide criado a partir da Matriz de Cobertura para cobrir: ${item.topico}.`,
      imagens: [],
    },
    justificativa: item.observacao || "Lacuna identificada no Plano de Ensino.",
    alteracoes: [],
    alertas_acessibilidade: [],
    fontes: [{ titulo: `Plano de Ensino — ${item.unidade || item.topico}`, url: null, tipo: "plano_ensino" }],
    ilustracao_url: null,
    ilustracao_alt: null,
    ajustes_layout: [],
  };

  deck.slides.push(novoSlide);
  renumerarSlides(deck);
  item.slide_sugerido_id = novoId;

  const k = slideKey(deck.deck_id, novoId);
  state.decisoes[k] = "pendente";
  state.edicoes[k] = {
    titulo: novoSlide.sugerido.titulo,
    topicos: [...novoSlide.sugerido.topicos],
    notas: novoSlide.sugerido.notas,
  };
  const rec = calcularFonteRecomendadaLocal(novoSlide.sugerido.titulo, novoSlide.sugerido.topicos, false);
  state.fontesSlide[k] = { tituloPt: rec.tituloPt, corpoPt: rec.corpoPt, manual: false };

  state.slideIndex = deck.slides.length - 1;
  renderMatrizCobertura();
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
  agendarAutoSave();
  $("slide-header-bar").scrollIntoView({ behavior: "smooth", block: "center" });
  showAlert(`Novo slide criado para "${item.topico}" e aberto para edição.`, "success");
};

function renderMatrizCobertura() {
  const cob = state.analise.cobertura_plano;
  const card = $("matriz-cobertura-card");
  if (!cob) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");

  const txtCob = cob.cobertos <= 1 ? "coberto" : "cobertos";
  const txtPar = cob.parciais <= 1 ? "parcial" : "parciais";
  const txtAus = cob.ausentes <= 1 ? "ausente" : "ausentes";
  $("cobertura-resumo-texto").textContent =
    `${cob.percentual_cobertura}% · ${cob.cobertos} ${txtCob} · ${cob.parciais} ${txtPar} · ${cob.ausentes} ${txtAus}`;
  $("cobertura-barra").style.width = `${cob.percentual_cobertura}%`;

  const corStatus = {
    coberto: "text-emerald-700",
    parcial: "text-amber-700",
    ausente: "text-red-700",
  };
  const labelStatus = { coberto: "Coberto", parcial: "Parcial", ausente: "Ausente" };

  $("matriz-cobertura-lista").innerHTML = cob.itens
    .map((item, idx) => {
      const textoBtn = item.status === "ausente"
        ? (item.slide_sugerido_id ? "Ver novo slide" : "Criar novo slide")
        : "Ver slide";
      const acaoHtml = `<button type="button" onclick="abrirItemCobertura(${idx}, event)" class="text-sm font-semibold text-puc-vinho hover:underline shrink-0">${textoBtn}</button>`;

      return `
        <details class="py-3">
          <summary class="flex items-center justify-between gap-4">
            <span class="text-sm font-medium text-puc-tinta truncate">${escapeHtml(item.topico)}</span>
            <div class="flex items-center gap-4 shrink-0">
              <span class="text-sm font-semibold ${corStatus[item.status] || "text-puc-apoio"}">${labelStatus[item.status] || item.status}</span>
              ${acaoHtml}
              <i data-lucide="chevron-down" class="chevron-rot text-puc-apoio"></i>
            </div>
          </summary>
          <p class="text-sm text-puc-apoio mt-2 prose-limit">
            <strong class="text-puc-tinta">${escapeHtml(item.unidade)}:</strong> ${escapeHtml(item.observacao)}
          </p>
        </details>
      `;
    })
    .join("");
}

function renumerarSlides(deck) {
  deck.slides.forEach((s, idx) => {
    s.numero = idx + 1;
  });
}

window.moverSlide = function (idx, delta) {
  const deck = currentDeck();
  if (!deck) return;
  const alvo = idx + delta;
  if (alvo < 0 || alvo >= deck.slides.length) return;
  const [movido] = deck.slides.splice(idx, 1);
  deck.slides.splice(alvo, 0, movido);
  renumerarSlides(deck);
  if (state.slideIndex === idx) state.slideIndex = alvo;
  else if (state.slideIndex === alvo) state.slideIndex = idx;
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
  agendarAutoSave();
};

function limparIndicadoresDragSlide() {
  document.querySelectorAll("#lista-slides-nav .slide-nav-item").forEach((el) => {
    el.classList.remove("drop-before", "drop-after", "is-dragging");
  });
}

window.onDragStartSlide = function (e, idx) {
  state.dragSlideIndex = idx;
  state.dragDropPos = null;
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", String(idx));
  }
  const el = e.currentTarget;
  requestAnimationFrame(() => el.classList.add("is-dragging"));
};

window.onDragOverSlide = function (e, alvoIdx) {
  e.preventDefault();
  if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
  const origemIdx = state.dragSlideIndex;
  if (origemIdx === null) return;

  const el = e.currentTarget;
  const rect = el.getBoundingClientRect();
  const pos = e.clientY < rect.top + rect.height / 2 ? "before" : "after";
  state.dragDropPos = pos;

  document.querySelectorAll("#lista-slides-nav .slide-nav-item").forEach((item) => {
    item.classList.remove("drop-before", "drop-after");
  });

  // Evita mostrar linha quando soltar não mudaria a posição do slide
  const destinoSimulado = pos === "after" ? alvoIdx + 1 : alvoIdx;
  const semMudanca = destinoSimulado === origemIdx || destinoSimulado === origemIdx + 1;
  if (!semMudanca) {
    el.classList.add(pos === "before" ? "drop-before" : "drop-after");
  }
};

window.onDragEndSlide = function () {
  state.dragSlideIndex = null;
  state.dragDropPos = null;
  limparIndicadoresDragSlide();
};

window.onDropSlide = function (e, alvoIdx) {
  e.preventDefault();
  const origemIdx = state.dragSlideIndex;
  const pos = state.dragDropPos || "before";
  state.dragSlideIndex = null;
  state.dragDropPos = null;
  limparIndicadoresDragSlide();

  const deck = currentDeck();
  if (!deck || origemIdx === null) return;

  let destino = pos === "after" ? alvoIdx + 1 : alvoIdx;
  if (origemIdx < destino) destino -= 1;
  if (destino === origemIdx || destino < 0 || destino >= deck.slides.length) return;

  const [movido] = deck.slides.splice(origemIdx, 1);
  deck.slides.splice(destino, 0, movido);
  renumerarSlides(deck);
  state.slideIndex = destino;
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
  agendarAutoSave();
};

function adicionarSlideEmBranco() {
  const deck = currentDeck();
  if (!deck) return;
  const novoId = `s-blank-${Date.now().toString(36)}`;
  const novoSlide = {
    id: novoId,
    numero: deck.slides.length + 1,
    eh_novo: true,
    status_analise: "novo_slide",
    original: null,
    sugerido: { titulo: "", topicos: [], notas: "", imagens: [] },
    justificativa: "Slide em branco adicionado manualmente pelo professor.",
    alteracoes: [],
    alertas_acessibilidade: [],
    fontes: [],
    ilustracao_url: null,
    ilustracao_alt: null,
    ajustes_layout: [],
  };
  const posInserir = deck.slides.length ? Math.min(deck.slides.length, state.slideIndex + 1) : 0;
  deck.slides.splice(posInserir, 0, novoSlide);
  renumerarSlides(deck);

  const k = slideKey(deck.deck_id, novoId);
  state.decisoes[k] = "aprovado";
  state.edicoes[k] = { titulo: "", topicos: [], notas: "" };
  state.fontesSlide[k] = { tituloPt: FONTE_TITULO_PADRAO, corpoPt: FONTE_CORPO_PADRAO, manual: false };
  state.layoutSlide[k] = verificarTransbordoLocal("", [], FONTE_TITULO_PADRAO, FONTE_CORPO_PADRAO, false);

  state.filtroSidebar = "todos";
  state.slideIndex = posInserir;
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
  agendarAutoSave();
  const inputTit = $("edit-sugerido-titulo");
  if (inputTit) inputTit.focus();
}

function slideCorrespondeFiltro(deck, slide, filtro) {
  if (filtro === "todos") return true;
  const k = slideKey(deck.deck_id, slide.id);
  const st = slide.status_analise;
  if (filtro === "desatualizado") {
    return st === "desatualizado" || st === "ambos";
  }
  if (filtro === "acessibilidade") {
    return (
      st === "acessibilidade" ||
      st === "ambos" ||
      Boolean(state.layoutSlide[k]?.transborda) ||
      obterAlertasSlideNivel(slide).length > 0
    );
  }
  if (filtro === "abaixo_alvo") {
    return slideAbaixoDoNivelAlvo(slide);
  }
  if (filtro === "pendente") {
    return (state.decisoes[k] || "pendente") === "pendente";
  }
  if (filtro === "novos") {
    return Boolean(slide.eh_novo);
  }
  return true;
}

window.definirFiltroSidebar = function (filtro) {
  state.filtroSidebar = filtro;
  renderListaSlidesNav();
  refreshIcons();
};
function slidePrecisaDividir(deck, slide) {
  if (!deck || !slide) return false;
  const k = slideKey(deck.deck_id, slide.id);
  if ((state.decisoes[k] || "pendente") === "descartado") return false;
  const ed = state.edicoes[k] || { titulo: slide.sugerido?.titulo || "", topicos: slide.sugerido?.topicos || [] };
  const itens = (ed.topicos || []).filter((t) => String(t || "").trim());
  if (itens.length < 4) return false;
  const temImg = Boolean(slide.ilustracao_url || (slide.original?.imagens || []).some((i) => i.url));
  const med = verificarTransbordoLocal(ed.titulo, itens, FONTE_TITULO_PADRAO, FONTE_CORPO_PADRAO, temImg);
  return Boolean(med.transborda);
}

function atualizarBotaoDividirTodos() {
  const deck = currentDeck();
  const btn = $("btn-dividir-todos");
  const lbl = $("label-btn-dividir-todos");
  if (!deck || !btn || !lbl) return;
  const excedentes = deck.slides.filter((s) => slidePrecisaDividir(deck, s));
  const n = excedentes.length;
  btn.disabled = n === 0;
  lbl.textContent = n > 0
    ? `Dividir slides com excesso de texto (${n})`
    : "Nenhum slide com excesso de texto";
}

function renderListaSlidesNav() {
  const deck = currentDeck();
  const nav = $("lista-slides-nav");
  const filtrosEl = $("filtros-sidebar-slides");
  const mobileSel = $("select-slide-mobile");

  const opcoesFiltro = [
    { id: "todos", label: "Todos" },
    { id: "pendente", label: "Pendente" },
    { id: "desatualizado", label: "Conteúdo" },
    { id: "acessibilidade", label: "Acessibilidade" },
    { id: "abaixo_alvo", label: "Abaixo do nível alvo" },
    { id: "novos", label: "Novos" },
  ];

  if (filtrosEl) {
    filtrosEl.innerHTML = opcoesFiltro
      .map((op) => {
        const qtd = deck.slides.filter((s) => slideCorrespondeFiltro(deck, s, op.id)).length;
        const ativo = state.filtroSidebar === op.id;
        return `
          <button type="button" onclick="definirFiltroSidebar('${op.id}')"
            class="px-2 py-1 rounded-md text-xs font-medium transition ${
              ativo
                ? "bg-puc-vinho text-white"
                : "bg-zinc-100 text-puc-apoio hover:bg-zinc-200 hover:text-puc-tinta"
            }">
            ${op.label} <span class="${ativo ? "opacity-85" : "text-zinc-400"}">(${qtd})</span>
          </button>
        `;
      })
      .join("");
  }

  let aprovados = 0;
  const itensFiltrados = [];
  deck.slides.forEach((s, idx) => {
    const k = slideKey(deck.deck_id, s.id);
    const dec = state.decisoes[k] || "pendente";
    if (dec === "aprovado") aprovados++;
    if (slideCorrespondeFiltro(deck, s, state.filtroSidebar)) {
      itensFiltrados.push({ s, idx, k });
    }
  });

  if (itensFiltrados.length === 0) {
    nav.innerHTML = `
      <div class="py-6 px-3 text-center space-y-2">
        <p class="text-xs text-puc-apoio">Nenhum slide neste filtro.</p>
        <button type="button" onclick="definirFiltroSidebar('todos')" class="text-xs font-semibold text-puc-vinho hover:underline">
          Mostrar todos
        </button>
      </div>
    `;
  } else {
    nav.innerHTML = itensFiltrados
      .map(({ s, idx, k }) => {
        const active = idx === state.slideIndex;
        const st = nivelStatusSlide(s, state.layoutSlide[k]);
        const decItem = state.decisoes[k] || "pendente";
        const numTxt = String(idx + 1).padStart(2, "0");
        const titDisplay = state.edicoes[k]?.titulo || s.sugerido.titulo || "Slide em branco";
        return `
          <div draggable="true"
               ondragstart="onDragStartSlide(event, ${idx})"
               ondragover="onDragOverSlide(event, ${idx})"
               ondragend="onDragEndSlide()"
               ondrop="onDropSlide(event, ${idx})"
               class="slide-nav-item group flex items-center gap-1 rounded-lg transition ${active ? "bg-puc-suave" : "hover:bg-zinc-100"}">
            <span class="pl-1.5 text-zinc-300 group-hover:text-zinc-500 transition shrink-0" aria-hidden="true" title="Arraste para reordenar">
              <i data-lucide="grip-vertical"></i>
            </span>
            <button type="button" onclick="selecionarSlide(${idx})"
              class="flex-1 min-w-0 text-left px-1.5 py-2.5 flex items-center gap-2 ${active ? "text-puc-vinho font-semibold" : "text-puc-tinta"}">
              <span class="w-2 h-2 rounded-full shrink-0 ${st.corPonto}" title="${escapeHtml(st.texto)}"></span>
              <span class="text-sm text-puc-apoio shrink-0">${numTxt}</span>
              <span class="text-sm truncate flex-1">${escapeHtml(titDisplay)}</span>
              ${decItem === "pendente" ? `<span class="text-[11px] font-medium text-amber-800 shrink-0">Pendente</span>` : ""}
            </button>
            <div class="flex items-center pr-1 opacity-70 group-hover:opacity-100">
              <button type="button" onclick="moverSlide(${idx}, -1)" aria-label="Mover slide ${idx + 1} para cima" title="Mover para cima"
                class="p-1 rounded hover:bg-zinc-200 text-puc-apoio disabled:opacity-25" ${idx === 0 ? "disabled" : ""}>
                <i data-lucide="arrow-up"></i>
              </button>
              <button type="button" onclick="moverSlide(${idx}, 1)" aria-label="Mover slide ${idx + 1} para baixo" title="Mover para baixo"
                class="p-1 rounded hover:bg-zinc-200 text-puc-apoio disabled:opacity-25" ${idx === deck.slides.length - 1 ? "disabled" : ""}>
                <i data-lucide="arrow-down"></i>
              </button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  if (mobileSel) {
    mobileSel.innerHTML = deck.slides
      .map((s, idx) => `<option value="${idx}" ${idx === state.slideIndex ? "selected" : ""}>${s.eh_novo ? "Novo Slide" : `Slide ${s.numero}`} — ${escapeHtml(s.sugerido.titulo)}</option>`)
      .join("");
  }

  $("contador-decisoes").textContent = `${aprovados}/${deck.slides.length}`;
  atualizarBotaoDividirTodos();
}

window.selecionarSlide = function (idx) {
  state.slideIndex = idx;
  renderListaSlidesNav();
  renderSlideAtual();
  refreshIcons();
};

function extrairUrlsOriginais(slide) {
  if (!slide || !slide.original) return [];
  const textos = [
    slide.original.titulo || "",
    ...(slide.original.topicos || []),
    slide.original.notas || "",
  ];
  const encontradas = [];
  const vistas = new Set();
  const re = /https?:\/\/[^\s<>"'\])]+/gi;
  textos.forEach((txt) => {
    const matches = txt.match(re) || [];
    matches.forEach((m) => {
      const limpa = m.replace(/[.,;:!?)]+$/, "");
      if (limpa && !vistas.has(limpa)) {
        vistas.add(limpa);
        encontradas.push(limpa);
      }
    });
  });
  return encontradas;
}

function renderBlocoLinksAntigos(k) {
  const info = state.linksSlide[k];
  if (!info) return "";
  if (info.carregando) {
    return `<div class="mt-3 pt-3 border-t border-zinc-200 text-xs text-puc-apoio">Verificando links do slide original…</div>`;
  }
  const resultados = info.resultados || [];
  if (!resultados.length) return "";
  const itens = resultados
    .map((r) => {
      const badge = r.ok
        ? `<span class="text-emerald-700 font-semibold shrink-0">Ativo (${r.status_code || 200})</span>`
        : `<span class="text-red-700 font-semibold shrink-0">Link quebrado (${escapeHtml(r.erro || String(r.status_code || "erro"))})</span>`;
      return `
        <li class="flex items-center justify-between gap-2 text-xs">
          <a href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer" class="truncate text-puc-vinho underline">${escapeHtml(r.url)}</a>
          ${badge}
        </li>
      `;
    })
    .join("");
  return `
    <div class="mt-3 pt-3 border-t border-zinc-200 space-y-1.5">
      <p class="text-xs font-semibold text-puc-tinta">Verificação de links antigos:</p>
      <ul class="space-y-1">${itens}</ul>
    </div>
  `;
}

async function verificarLinksSlideSeNecessario(deck, slide) {
  const k = slideKey(deck.deck_id, slide.id);
  if (state.linksSlide[k]) return;
  const urls = extrairUrlsOriginais(slide);
  if (!urls.length) return;

  state.linksSlide[k] = { carregando: true, resultados: [] };
  const atual = currentSlide();
  if (atual && atual.id === slide.id) {
    $("painel-original-conteudo").innerHTML = renderDiffOriginal(slide, state.edicoes[k]);
  }

  try {
    const res = await fetch("/api/links/verificar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    const data = await res.json();
    state.linksSlide[k] = {
      carregando: false,
      resultados: res.ok ? (data.resultados || []) : [],
    };
  } catch (_) {
    state.linksSlide[k] = { carregando: false, resultados: [] };
  }

  const aindaAtual = currentSlide();
  const deckAtual = currentDeck();
  if (aindaAtual && deckAtual && slideKey(deckAtual.deck_id, aindaAtual.id) === k) {
    $("painel-original-conteudo").innerHTML = renderDiffOriginal(aindaAtual, state.edicoes[k]);
  }
}

function renderDiffOriginal(slide, ed) {
  const justif = String(slide.justificativa || "");
  const avisoDivisao = justif.match(/Dividido automaticamente em \d+ slides?/i)?.[0] || "";
  const avisoImagem =
    justif.includes("ocupado por uma imagem") ||
    (slide.ajustes_layout || []).some((a) => String(a).toLowerCase().includes("diagrama") || String(a).toLowerCase().includes("imagem"))
      ? "Conteúdo movido para um slide novo porque o slide original é ocupado por uma imagem."
      : "";

  if (!slide.original) {
    return `
      <div class="space-y-2 text-sm text-puc-apoio">
        ${avisoDivisao ? `<p class="font-semibold text-puc-vinho">${escapeHtml(avisoDivisao)}</p>` : ""}
        <p>Este slide não existia no material original.</p>
        ${avisoImagem ? `<p class="text-xs font-medium text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">${escapeHtml(avisoImagem)}</p>` : ""}
      </div>
    `;
  }

  const deck = currentDeck();
  const k = deck ? slideKey(deck.deck_id, slide.id) : "";
  const titMudou = (slide.original.titulo || "").trim() !== (ed.titulo || "").trim();
  const topicosSugSet = new Set((ed.topicos || []).map((t) => t.trim().toLowerCase()));
  const imgsOrig = (slide.original.imagens || []).filter((im) => im.url);

  const listaHtml = (slide.original.topicos || [])
    .map((t) => {
      const mudou = !topicosSugSet.has(t.trim().toLowerCase());
      return `<li class="${mudou ? "bg-red-50 text-red-900 px-2 py-0.5 rounded" : "text-puc-tinta"}">${renderTextoExpansivel(t)}</li>`;
    })
    .join("");

  return `
    ${avisoImagem ? `<p class="text-xs font-medium text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 mb-3">${escapeHtml(avisoImagem)}</p>` : ""}
    ${avisoDivisao ? `<p class="text-xs font-semibold text-puc-vinho mb-2">${escapeHtml(avisoDivisao)}</p>` : ""}
    <h5 class="text-base font-bold ${titMudou ? "bg-red-50 text-red-900 px-2 py-1 rounded" : "text-puc-tinta"}">${escapeHtml(slide.original.titulo)}</h5>
    <ul class="list-disc pl-5 space-y-2">${listaHtml}</ul>
    ${imgsOrig.length ? `
      <div class="grid grid-cols-2 gap-2 pt-2">
        ${imgsOrig.map((im) => `<img src="${escapeHtml(im.url)}" alt="${escapeHtml(im.alt || "Imagem original")}" class="rounded-lg border border-zinc-200 max-h-32 w-full object-contain bg-puc-papel">`).join("")}
      </div>
    ` : ""}
    ${slide.original.notas ? `<p class="text-sm text-puc-apoio pt-2">Notas: ${renderTextoExpansivel(slide.original.notas)}</p>` : ""}
    ${k ? renderBlocoLinksAntigos(k) : ""}
  `;
}

function atualizarPreviewEVerificacaoLayout() {
  const deck = currentDeck();
  const slide = currentSlide();
  if (!deck || !slide) return;

  const k = slideKey(deck.deck_id, slide.id);
  const ed = state.edicoes[k];
  const temImg = Boolean(slide.ilustracao_url || (slide.original?.imagens || []).some((i) => i.url));
  const rec = calcularFonteRecomendadaLocal(ed.titulo, ed.topicos || [], temImg);

  // Item 9: aplica automaticamente a fonte recomendada se o usuário não personalizou manualmente
  if (!state.fontesSlide[k] || !state.fontesSlide[k].manual) {
    state.fontesSlide[k] = { tituloPt: rec.tituloPt, corpoPt: rec.corpoPt, manual: false };
  }
  const f = state.fontesSlide[k];

  // Atualiza controles
  $("input-fonte-titulo").value = f.tituloPt;
  $("val-fonte-titulo").textContent = `${f.tituloPt}pt`;
  $("input-fonte-corpo").value = f.corpoPt;
  $("val-fonte-corpo").textContent = `${f.corpoPt}pt`;
  const infoRec = $("info-fonte-recomendada");
  if (infoRec) {
    infoRec.textContent = f.manual
      ? `Tamanho recomendado: ${rec.corpoPt}pt (ajuste manual mantido)`
      : `Tamanho recomendado: ${rec.corpoPt}pt (aplicado automaticamente)`;
  }

  const perfilWcag = perfilAtualWcag();
  const minCorpoPt = perfilWcag.fonte_min_corpo_pt || FONTE_MINIMA;
  const minTituloPt = perfilWcag.fonte_min_titulo_pt || FONTE_MINIMA;
  const avisoIlegivel = f.corpoPt < minCorpoPt || f.tituloPt < minTituloPt;
  const avisoEl = $("aviso-fonte-ilegivel");
  if (avisoEl) {
    avisoEl.textContent = `Pode ficar ilegível em projeção (mínimo recomendado pelo Lúmen no nível ${state.nivelWcag}: ${minCorpoPt}pt para corpo e ${minTituloPt}pt para título; a WCAG não fixa tamanho).`;
    avisoEl.classList.toggle("hidden", !avisoIlegivel);
  }

  // Pré-visualização proporcional ao vivo (fator ~0.5 para caber no preview 16:9)
  const titPx = Math.max(12, Math.round(f.tituloPt * 0.5));
  const corpoPx = Math.max(10, Math.round(f.corpoPt * 0.5));
  $("preview-slide-titulo").textContent = ed.titulo || "Título do slide";
  $("preview-slide-titulo").style.fontSize = `${titPx}px`;
  $("preview-slide-topicos").style.fontSize = `${corpoPx}px`;
  $("preview-slide-topicos").style.lineHeight = String(perfilWcag.entrelinha_min || 1.25);
  $("preview-slide-topicos").innerHTML = (ed.topicos || [])
    .map((t) => `<li>${escapeHtml(t)}</li>`)
    .join("");
  const imgUrlPreview = slide.ilustracao_url || ((slide.original?.imagens || []).find((i) => i.url)?.url || null);
  const imgAltPreview = slide.ilustracao_alt || ((slide.original?.imagens || []).find((i) => i.url)?.alt || "");
  const previewImgWrap = $("preview-slide-img-wrap");
  const previewImgEl = $("preview-slide-img");
  if (previewImgWrap && previewImgEl) {
    if (imgUrlPreview) {
      previewImgWrap.classList.remove("hidden");
      previewImgEl.src = imgUrlPreview;
      previewImgEl.alt = imgAltPreview || "Imagem do slide";
    } else {
      previewImgWrap.classList.add("hidden");
      previewImgEl.removeAttribute("src");
    }
  }
  $("preview-slide-escala").textContent = `Título ${f.tituloPt}pt · Corpo ${f.corpoPt}pt`;

  // Item 1 (v9): Usa exatamente a mesma medição real na caixa no tamanho recomendado (sem flags obsoletas)
  const layoutRes = verificarTransbordoLocal(ed.titulo, ed.topicos || [], f.tituloPt, f.corpoPt, temImg);
  state.layoutSlide[k] = layoutRes;
  const slideDenso = slidePrecisaDividir(deck, slide);
  if (!slideDenso) {
    slide.alertas_acessibilidade = (slide.alertas_acessibilidade || []).filter((a) => a.tipo !== "excesso_texto");
    if (slide.status_analise === "acessibilidade" && slide.alertas_acessibilidade.length === 0) {
      slide.status_analise = "ok";
    }
  }

  const banner = $("banner-layout-alerta");
  const bannerTxt = $("banner-layout-texto");
  const btnDividir = $("btn-dividir-slide");

  const msgs = [];
  if (layoutRes.transborda) msgs.push(layoutRes.mensagem);
  if (slide.ajustes_layout && slide.ajustes_layout.length) msgs.push(...slide.ajustes_layout);
  if (slideDenso && !layoutRes.transborda) {
    msgs.push("Slide excede a caixa no tamanho recomendado (24pt). Você pode dividi-lo em 2 slides.");
  }

  if (msgs.length) {
    banner.classList.remove("hidden");
    bannerTxt.innerHTML = msgs.map((m) => `<p>${escapeHtml(m)}</p>`).join("");
  } else {
    banner.classList.add("hidden");
  }

  if (btnDividir) {
    btnDividir.classList.toggle("hidden", !slideDenso);
  }
  atualizarBotaoDividirTodos();

  // Atualiza ponto de status na sidebar e badge único do topo
  const st = nivelStatusSlide(slide, layoutRes);
  const stEl = $("slide-status-unico");
  stEl.className = `inline-flex items-center gap-1.5 text-sm font-semibold px-2.5 py-0.5 rounded-md ${st.badge}`;
  stEl.innerHTML = `<i data-lucide="${st.icone}"></i><span>${escapeHtml(st.texto)}</span>`;
}

function renderSlideAtual() {
  const deck = currentDeck();
  const slide = currentSlide();
  if (!deck || !slide) return;

  const k = slideKey(deck.deck_id, slide.id);
  const dec = state.decisoes[k] || "pendente";
  const ed = state.edicoes[k];

  $("slide-numero-badge").textContent = slide.eh_novo ? "Novo slide sugerido" : `Slide ${slide.numero}`;
  $("slide-decisao-texto").textContent = DECISAO_LABEL[dec] || dec;

  // Coluna Original (com diff e link checker)
  $("painel-original-conteudo").innerHTML = renderDiffOriginal(slide, ed);
  verificarLinksSlideSeNecessario(deck, slide);

  // Campos editáveis
  $("edit-sugerido-titulo").value = ed.titulo;
  $("edit-sugerido-topicos").value = ed.topicos.join("\n");
  $("edit-sugerido-notas").value = ed.notas;

  // Imagem do slide
  const prev = $("preview-ilustracao");
  const btnRemoverImg = $("btn-remover-imagem");
  const editAltImg = $("edit-ilustracao-alt");
  const imgUrlPreview = slide.ilustracao_url || ((slide.original?.imagens || []).find((i) => i.url)?.url || null);
  const imgAltPreview = slide.ilustracao_alt || ((slide.original?.imagens || []).find((i) => i.url)?.alt || "");
  if (btnRemoverImg) {
    btnRemoverImg.classList.toggle("hidden", !slide.ilustracao_url);
  }
  if (imgUrlPreview) {
    prev.classList.remove("hidden");
    $("img-ilustracao").src = imgUrlPreview;
    $("img-ilustracao").alt = imgAltPreview || "Imagem do slide";
    if (editAltImg) editAltImg.value = imgAltPreview;
    $("alt-ilustracao").textContent = slide.ilustracao_url
      ? "Imagem pronta para inclusão no PPTX (todos os modos de exportação)."
      : "Imagem original do slide pronta para inclusão no PPTX.";
  } else {
    prev.classList.add("hidden");
    if (editAltImg) editAltImg.value = "";
  }

  // Divulgação progressiva: 1) Alterações sugeridas com fontes por alteração (4.3)
  const alts = slide.alteracoes || [];
  $("det-alteracoes").open = false;
  $("resumo-det-alteracoes").textContent = alts.length
    ? `Alterações sugeridas (${alts.length})`
    : "Alterações sugeridas (nenhuma)";

  const altEl = $("lista-alteracoes-slide");
  if (!alts.length) {
    altEl.innerHTML = `<p class="text-sm text-puc-apoio">Nenhuma alteração de conteúdo sugerida para este slide.</p>`;
  } else {
    altEl.innerHTML = alts.map((alt, idxAlt) => {
      const altDomId = `alt-card-${escapeAttr(alt.id || String(idxAlt + 1))}`;
      const refsAlt = alt.referencias || [];
      const fontesAltHtml = refsAlt.length
        ? `
          <div class="mt-2 rounded-lg bg-puc-papel border border-zinc-200 px-3 py-2 space-y-1.5">
            <p class="text-xs font-semibold text-puc-tinta">Fontes desta alteração</p>
            <ul class="space-y-1 text-xs">
              ${refsAlt.map((r) => {
                const tLbl = TIPO_FONTE_LABEL[r.tipo] || r.tipo || "Fonte";
                const isManual = r.tipo === "verificacao_manual";
                return `
                  <li class="${isManual ? "text-amber-900" : "text-puc-tinta"}">
                    <span class="font-medium ${isManual ? "text-amber-800" : "text-puc-apoio"}">${escapeHtml(tLbl)} · </span>
                    ${r.url
                      ? `<a href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer" class="text-puc-vinho font-semibold underline">${escapeHtml(r.titulo)}</a>`
                      : `<span class="font-semibold">${escapeHtml(r.titulo)}</span>`
                    }
                    ${r.trecho_evidencia ? `<span class="block text-puc-apoio mt-0.5"><strong class="font-medium text-puc-tinta">Trecho usado como evidência:</strong> ${escapeHtml(r.trecho_evidencia)}</span>` : ""}
                  </li>
                `;
              }).join("")}
            </ul>
          </div>
        `
        : (!alt.verificada
            ? `<p class="text-xs font-medium text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">A conferir pelo professor (nenhuma fonte verificada vinculada).</p>`
            : "");
      return `
        <div id="${altDomId}" class="pt-4 first:pt-0 space-y-2.5 text-sm prose-limit scroll-mt-24">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-semibold text-puc-tinta">Alteração ${idxAlt + 1} · ${escapeHtml(CATEGORIA_LABEL[alt.categoria] || alt.categoria)}</span>
            <span class="font-semibold ${alt.verificada ? "text-emerald-700" : "text-amber-700"}">
              ${alt.verificada ? "Fonte verificada" : "Conferência manual recomendada"}
            </span>
          </div>
          <p><strong class="text-red-800">De:</strong> ${renderTextoExpansivel(alt.o_que_muda)}</p>
          <p><strong class="text-emerald-800">Para:</strong> ${renderTextoExpansivel(alt.para_o_que_muda)}</p>
          <p class="text-puc-apoio"><strong class="text-puc-tinta">Motivo:</strong> ${renderTextoExpansivel(alt.motivo)}</p>
          ${fontesAltHtml}
        </div>
      `;
    }).join("");
  }

  // Divulgação progressiva: 2) Referências deduplicadas do slide + grupo "A conferir pelo professor" (4.3)
  const gruposMap = new Map();
  const adicionarAoMapa = (ref, altId, refIdx, altNum, altCat) => {
    const chave = `${String(ref.tipo || "")}|${String(ref.titulo || "").trim().toLowerCase()}|${String(ref.url || "").trim().toLowerCase()}`;
    if (!gruposMap.has(chave)) {
      gruposMap.set(chave, { ref, altId, refIdx, usos: [] });
    }
    if (altNum !== null) {
      const entry = gruposMap.get(chave);
      if (!entry.usos.some((u) => u.altId === altId)) {
        entry.usos.push({ altId, altNum, altCat });
      }
    }
  };

  alts.forEach((alt, idxAlt) => {
    (alt.referencias || []).forEach((ref, refIdx) => {
      adicionarAoMapa(ref, alt.id, refIdx, idxAlt + 1, CATEGORIA_LABEL[alt.categoria] || alt.categoria);
    });
  });
  if (gruposMap.size === 0 && slide.fontes && slide.fontes.length) {
    slide.fontes.forEach((ref, refIdx) => {
      adicionarAoMapa(ref, "slide-fonte", refIdx, null, "");
    });
  }

  const todasAgrupadas = Array.from(gruposMap.values());
  const comprovadas = todasAgrupadas.filter((g) => g.ref.tipo !== "verificacao_manual");
  const aConferir = todasAgrupadas.filter((g) => g.ref.tipo === "verificacao_manual");

  $("det-referencias").open = false;
  $("resumo-det-referencias").textContent = todasAgrupadas.length
    ? `Referências e Biblioteca PUCPR (${todasAgrupadas.length})`
    : "Referências e Biblioteca PUCPR (nenhuma)";

  const refEl = $("lista-referencias-slide");
  if (!todasAgrupadas.length) {
    refEl.innerHTML = `<p class="text-sm text-puc-apoio">Nenhuma referência externa vinculada a este slide.</p>`;
  } else {
    let htmlRefs = "";
    if (comprovadas.length) {
      htmlRefs += comprovadas.map(({ ref, altId, refIdx, usos }) => renderReferenciaItem(ref, altId, refIdx, usos)).join("");
    }
    if (aConferir.length) {
      htmlRefs += `
        <div class="pt-4 space-y-3">
          <p class="text-xs font-semibold uppercase tracking-wide text-amber-800">A conferir pelo professor (${aConferir.length})</p>
          <div class="space-y-3 divide-y divide-amber-200/70 rounded-xl border border-amber-200 bg-amber-50/50 p-3">
            ${aConferir.map(({ ref, altId, refIdx, usos }) => renderReferenciaItem(ref, altId, refIdx, usos)).join("")}
          </div>
        </div>
      `;
    }
    refEl.innerHTML = htmlRefs;
  }

  // Divulgação progressiva: 3) Alertas de acessibilidade (recolhida por padrão)
  const alertas = obterAlertasSlideNivel(slide);
  $("det-acessibilidade").open = false;
  $("resumo-det-acessibilidade").textContent = alertas.length
    ? `Alertas de acessibilidade (${alertas.length})`
    : "Alertas de acessibilidade (nenhum)";

  const alertasEl = $("painel-alertas-acessibilidade");
  if (!alertas.length) {
    alertasEl.innerHTML = `<p class="text-emerald-700 font-medium inline-flex items-center gap-1.5"><i data-lucide="check-circle-2"></i><span>Nenhum alerta de acessibilidade detectado neste slide.</span></p>`;
  } else {
    const mapaCrit = mapaCriteriosWcag();
    const grupos = new Map();
    alertas.forEach((a) => {
      const chave = a.criterio || "__heuristica__";
      if (!grupos.has(chave)) grupos.set(chave, []);
      grupos.get(chave).push(a);
    });

    alertasEl.innerHTML = Array.from(grupos.entries())
      .map(([chave, itens]) => {
        let cabHtml = "";
        if (chave === "__heuristica__") {
          cabHtml = `
            <div class="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-zinc-200">
              <span class="font-semibold text-xs text-puc-tinta">Recomendações do Lúmen para projeção (não é critério WCAG)</span>
            </div>
          `;
        } else {
          const infoCrit = mapaCrit[chave];
          const nomePt = infoCrit?.nome_pt || "Critério WCAG 2.2";
          const nvCrit = infoCrit?.nivel || itens[0]?.nivel || "";
          const tituloGrupo = `${chave} ${nomePt}${nvCrit ? ` — ${nvCrit}` : ""}`;
          const linkHtml = infoCrit?.url
            ? `<a href="${escapeHtml(infoCrit.url)}" target="_blank" rel="noopener" class="inline-flex items-center gap-1 text-xs font-semibold text-puc-vinho hover:underline"><span>Documentação W3C</span><i data-lucide="external-link"></i></a>`
            : "";
          cabHtml = `
            <div class="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-zinc-200">
              <span class="font-semibold text-xs text-puc-tinta">${escapeHtml(tituloGrupo)}</span>
              ${linkHtml}
            </div>
          `;
        }

        const listaHtml = itens
          .map((a) => {
            const infoTipo = TIPO_ALERTA_INFO[a.tipo] || { icone: "alert-triangle", label: a.tipo };
            const isManual = a.verificacao === "manual";
            const badgeManual = isManual
              ? `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-900 border border-amber-300 shrink-0"><i data-lucide="help-circle"></i><span>Verificar manualmente</span></span>`
              : "";
            return `
              <li class="flex items-start gap-2 text-sm text-puc-tinta">
                <i data-lucide="${infoTipo.icone}" class="mt-0.5 text-puc-vinho shrink-0"></i>
                <div class="space-y-1 flex-1 min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="text-xs font-semibold text-puc-apoio">${escapeHtml(infoTipo.label)}</span>
                    ${badgeManual}
                  </div>
                  <p class="leading-snug">${escapeHtml(a.mensagem)}</p>
                </div>
              </li>
            `;
          })
          .join("");

        return `
          <div class="rounded-xl border border-zinc-200 bg-puc-papel p-3 space-y-2">
            ${cabHtml}
            <ul class="space-y-2">${listaHtml}</ul>
          </div>
        `;
      })
      .join("");
  }

  atualizarPreviewEVerificacaoLayout();
}

function getStatusBiblioteca(ref) {
  if (ref.status_biblioteca) return ref.status_biblioteca;
  return ref.tipo === "plano_ensino" ? "plano_ensino" : "pendente_conferencia";
}

window.irParaAlteracaoDoSlide = function (altId) {
  const det = $("det-alteracoes");
  if (det) det.open = true;
  const card = document.getElementById(`alt-card-${altId}`);
  if (card) {
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.add("bg-puc-suave/60", "rounded-lg", "px-2");
    setTimeout(() => card.classList.remove("bg-puc-suave/60", "rounded-lg", "px-2"), 1600);
  }
};

function renderReferenciaItem(ref, altId, refIdx, usos = []) {
  const status = getStatusBiblioteca(ref);
  const urlBusca = montarUrlBibliotecaPucpr(ref);
  const tipoLabel = TIPO_FONTE_LABEL[ref.tipo] || ref.tipo;

  let acaoBibHtml = "";
  if (status === "plano_ensino") {
    acaoBibHtml = `<span class="text-emerald-700 font-semibold">Na bibliografia do plano</span>`;
  } else if (status === "no_acervo") {
    acaoBibHtml = `<span class="text-emerald-700 font-semibold">Consta no acervo</span>`;
  } else if (status === "solicitar_aquisicao") {
    acaoBibHtml = `<span class="text-amber-700 font-semibold">Aquisição solicitada</span>`;
  } else if (urlBusca) {
    acaoBibHtml = `
      <a href="${escapeHtml(urlBusca)}" target="_blank" rel="noopener noreferrer"
         class="inline-flex items-center gap-1 font-semibold text-puc-vinho hover:underline">
        <span>Conferir na Biblioteca PUCPR</span>
        <i data-lucide="external-link"></i>
      </a>
    `;
  } else {
    acaoBibHtml = `<span class="text-puc-apoio font-medium">Busca manual necessária</span>`;
  }

  const usosHtml = usos && usos.length
    ? `<p class="text-xs text-puc-apoio">Usada em: ${usos.map((u) =>
        `<button type="button" onclick="irParaAlteracaoDoSlide('${escapeAttr(u.altId)}')" class="text-puc-vinho font-semibold hover:underline">Alteração ${u.altNum} (${escapeHtml(u.altCat)})</button>`
      ).join(", ")}</p>`
    : "";

  const botoesHtml = status !== "plano_ensino" && altId !== "slide-fonte" ? `
    <div class="flex flex-wrap items-center gap-4 pt-1 text-sm">
      <button type="button" onclick="marcarNoAcervo('${escapeAttr(altId)}', ${refIdx})" class="font-semibold text-emerald-700 hover:underline">
        Marcar como no acervo
      </button>
      <button type="button" onclick="solicitarAquisicao('${escapeAttr(altId)}', ${refIdx})" class="font-semibold text-puc-vinho hover:underline">
        Não consta: solicitar aquisição
      </button>
    </div>
  ` : "";

  return `
    <div class="pt-3 first:pt-0 space-y-1 text-sm prose-limit">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span class="text-puc-apoio">${escapeHtml(tipoLabel)} · </span>
          ${ref.url
            ? `<a href="${escapeHtml(ref.url)}" target="_blank" rel="noopener noreferrer" class="text-puc-vinho font-semibold underline">${escapeHtml(ref.titulo)}</a>`
            : `<span class="font-semibold text-puc-tinta">${escapeHtml(ref.titulo)}</span>`
          }
        </div>
        ${acaoBibHtml}
      </div>
      ${usosHtml}
      ${ref.trecho_evidencia ? `<p class="text-puc-apoio"><strong class="font-medium text-puc-tinta">Trecho usado como evidência:</strong> ${renderTextoExpansivel(ref.trecho_evidencia)}</p>` : ""}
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
  $("det-referencias").open = true;
  refreshIcons();
  agendarAutoSave();
};

function abrirModalAquisicao(loading, dados) {
  const modal = $("modal-aquisicao");
  modal.classList.remove("hidden");
  $("modal-aq-loading").classList.toggle("hidden", !loading);
  $("modal-aq-conteudo").classList.toggle("hidden", loading);

  if (!loading && dados) {
    $("modal-aq-titulo").textContent = `Solicitação de aquisição — ${dados.titulo_obra}`;
    $("modal-aq-onde").textContent = dados.onde_adquirir || "Conferir diretamente com a editora.";
    $("modal-aq-verificada").textContent = dados.verificada ? "Link oficial verificado" : "Conferir link antes de enviar";
    $("modal-aq-verificada").className = dados.verificada ? "text-sm font-semibold text-emerald-700" : "text-sm font-semibold text-amber-700";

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
    if (!res.ok) throw new Error(data.detail || "Falha ao gerar solicitação.");

    ref.status_biblioteca = "solicitar_aquisicao";
    state.solicitacoesAquisicao[cacheKey] = data;
    renderSlideAtual();
    $("det-referencias").open = true;
    refreshIcons();
    abrirModalAquisicao(false, data);
    agendarAutoSave();
  } catch (err) {
    $("modal-aquisicao").classList.add("hidden");
    showAlert(`Erro ao solicitar aquisição: ${err.message}`, "error");
  }
};

function setupStep2() {
  $("select-deck").addEventListener("change", (e) => {
    state.deckIndex = Number(e.target.value);
    state.slideIndex = 0;
    state.filtroSidebar = "todos";
    renderStep2();
  });

  $("select-slide-mobile").addEventListener("change", (e) => {
    selecionarSlide(Number(e.target.value));
  });

  $("btn-salvar-revisao").addEventListener("click", () => salvarRevisaoAtual(false));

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
    $("painel-original-conteudo").innerHTML = renderDiffOriginal(slide, state.edicoes[k]);
    atualizarPreviewEVerificacaoLayout();
    renderListaSlidesNav();
    refreshIcons();
    agendarAutoSave();
  };

  ["edit-sugerido-titulo", "edit-sugerido-topicos", "edit-sugerido-notas"].forEach((id) => {
    $(id).addEventListener("input", salvarEdicaoAtual);
  });

  $("btn-adicionar-slide").addEventListener("click", adicionarSlideEmBranco);

  const atualizarFonte = () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    const k = slideKey(deck.deck_id, slide.id);
    state.fontesSlide[k] = {
      tituloPt: Number($("input-fonte-titulo").value),
      corpoPt: Number($("input-fonte-corpo").value),
      manual: true,
    };
    atualizarPreviewEVerificacaoLayout();
    renderListaSlidesNav();
    refreshIcons();
  };

  $("input-fonte-titulo").addEventListener("input", atualizarFonte);
  $("input-fonte-corpo").addEventListener("input", atualizarFonte);
  $("btn-fonte-recomendada").addEventListener("click", () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    const k = slideKey(deck.deck_id, slide.id);
    const ed = state.edicoes[k];
    const temImg = Boolean(slide.ilustracao_url || (slide.original?.imagens || []).some((i) => i.url));
    const rec = calcularFonteRecomendadaLocal(ed.titulo, ed.topicos || [], temImg);
    state.fontesSlide[k] = { tituloPt: rec.tituloPt, corpoPt: rec.corpoPt, manual: false };
    atualizarPreviewEVerificacaoLayout();
    renderListaSlidesNav();
    refreshIcons();
  });

  const definirDecisao = (dec) => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    if (dec === "descartado") {
      const ok = window.confirm("Tem certeza que deseja remover este slide do PPTX final?");
      if (!ok) return;
    }
    state.decisoes[slideKey(deck.deck_id, slide.id)] = dec;
    renderListaSlidesNav();
    renderSlideAtual();
    atualizarBotoesDecisaoSlide();
    refreshIcons();
    agendarAutoSave();
    const msgDec = {
      aprovado: "Proposta aprovada para este slide.",
      original: "Versão original mantida para este slide.",
      descartado: "Slide marcado para remoção do PPTX.",
    };
    showToast(msgDec[dec] || "Decisão atualizada.", dec === "descartado" ? "warn" : "success");
  };

  $("btn-decisao-aprovar").addEventListener("click", () => definirDecisao("aprovado"));
  $("btn-decisao-original").addEventListener("click", () => definirDecisao("original"));
  $("btn-decisao-descartar").addEventListener("click", () => definirDecisao("descartado"));

  $("btn-aprovar-todos").addEventListener("click", () => {
    const deck = currentDeck();
    if (!deck) return;
    let aprovados = 0;
    deck.slides.forEach((s) => {
      const k = slideKey(deck.deck_id, s.id);
      if ((state.decisoes[k] || "pendente") === "pendente") {
        state.decisoes[k] = "aprovado";
        aprovados++;
      }
    });
    if (aprovados === 0) {
      showToast("Não há slides pendentes para aprovar.", "info");
      return;
    }
    renderListaSlidesNav();
    renderSlideAtual();
    atualizarBotoesDecisaoSlide();
    refreshIcons();
    agendarAutoSave();
    showToast(
      aprovados === 1
        ? "1 slide pendente foi aprovado."
        : `${aprovados} slides pendentes foram aprovados.`,
      "success"
    );
  });

  $("input-upload-imagem-slide").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    const deck = currentDeck();
    const slide = currentSlide();
    if (!file || !deck || !slide) return;

    try {
      const k = slideKey(deck.deck_id, slide.id);
      const ed = state.edicoes[k];
      const fd = new FormData();
      fd.append("sessao_id", state.analise.sessao_id);
      fd.append("slide_id", slide.id);
      fd.append("alt_text", `Imagem inserida pelo professor para o slide ${ed?.titulo || slide.sugerido.titulo}`);
      fd.append("imagem", file);

      const res = await fetch("/api/upload-imagem", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao enviar imagem.");
      slide.ilustracao_url = data.ilustracao_url;
      slide.ilustracao_alt = data.ilustracao_alt;
      if (state.decisoes[k] === "original") {
        state.decisoes[k] = "aprovado";
      }
      renderListaSlidesNav();
      renderSlideAtual();
      refreshIcons();
      agendarAutoSave();
      showAlert("Imagem inserida no slide.", "success");
    } catch (err) {
      showAlert(`Erro ao enviar imagem: ${err.message}`, "error");
    } finally {
      e.target.value = "";
    }
  });

  $("btn-remover-imagem")?.addEventListener("click", () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    slide.ilustracao_url = null;
    slide.ilustracao_alt = null;
    renderSlideAtual();
    refreshIcons();
    agendarAutoSave();
    showAlert("Imagem removida do slide.", "info");
  });

  $("edit-ilustracao-alt")?.addEventListener("input", (e) => {
    const slide = currentSlide();
    if (!slide) return;
    slide.ilustracao_alt = e.target.value;
    $("img-ilustracao").alt = e.target.value || "Imagem do slide";
    const previewImgEl = $("preview-slide-img");
    if (previewImgEl) previewImgEl.alt = e.target.value || "Imagem do slide";
    agendarAutoSave();
  });

  $("btn-dividir-slide").addEventListener("click", async () => {
    const deck = currentDeck();
    const slide = currentSlide();
    if (!deck || !slide) return;
    const k = slideKey(deck.deck_id, slide.id);
    const ed = state.edicoes[k];

    const btn = $("btn-dividir-slide");
    btn.disabled = true;
    btn.textContent = "Dividindo…";
    try {
      const temImgDiv = Boolean(slide.ilustracao_url || (slide.original?.imagens || []).some((i) => i.url));
      const res = await fetch("/api/slides/dividir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          titulo: ed.titulo,
          topicos: ed.topicos,
          notas: ed.notas,
          tem_imagem: temImgDiv,
          nivel_wcag: state.nivelWcag || "AA",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao dividir slide.");

      // Atualiza slide atual com parte 1
      state.edicoes[k] = {
        titulo: data.parte_1.titulo,
        topicos: [...(data.parte_1.topicos || [])],
        notas: data.parte_1.notas || "",
      };
      slide.sugerido = { ...slide.sugerido, ...state.edicoes[k] };
      slide.alertas_acessibilidade = (slide.alertas_acessibilidade || []).filter((a) => a.tipo !== "excesso_texto");
      if (slide.status_analise === "acessibilidade" && slide.alertas_acessibilidade.length === 0) {
        slide.status_analise = "ok";
      }

      // Cria novo slide logo após o atual com parte 2
      const novoId = `${slide.id}-p2-${Date.now().toString(36).slice(-4)}`;
      const novoSlide = {
        id: novoId,
        numero: slide.numero + 1,
        eh_novo: true,
        status_analise: "ok",
        original: null,
        sugerido: {
          titulo: data.parte_2.titulo,
          topicos: [...(data.parte_2.topicos || [])],
          notas: data.parte_2.notas || "",
          imagens: [],
        },
        justificativa: `Continuação gerada ao dividir o slide "${ed.titulo}" para melhorar a legibilidade.`,
        alteracoes: [],
        alertas_acessibilidade: [],
        fontes: [],
        ilustracao_url: null,
        ilustracao_alt: null,
        ajustes_layout: [],
      };

      deck.slides.splice(state.slideIndex + 1, 0, novoSlide);
      renumerarSlides(deck);
      const k2 = slideKey(deck.deck_id, novoId);
      state.decisoes[k2] = "aprovado";
      state.edicoes[k2] = {
        titulo: novoSlide.sugerido.titulo,
        topicos: [...novoSlide.sugerido.topicos],
        notas: novoSlide.sugerido.notas,
      };
      state.fontesSlide[k2] = { tituloPt: FONTE_TITULO_PADRAO, corpoPt: FONTE_CORPO_PADRAO, manual: false };
      state.layoutSlide[k2] = verificarTransbordoLocal(
        novoSlide.sugerido.titulo,
        novoSlide.sugerido.topicos,
        FONTE_TITULO_PADRAO,
        FONTE_CORPO_PADRAO,
        false
      );

      renderListaSlidesNav();
      renderSlideAtual();
      refreshIcons();
      agendarAutoSave();
      showAlert(
        `Slide dividido em "${data.parte_1.titulo}" e "${data.parte_2.titulo}".`,
        "success"
      );
    } catch (err) {
      showAlert(`Erro ao dividir slide: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="scissors"></i> Dividir em 2 slides`;
      refreshIcons();
    }
  });

  $("btn-dividir-todos").addEventListener("click", async () => {
    const deck = currentDeck();
    if (!deck) return;
    const excedentes = deck.slides.filter((s) => slidePrecisaDividir(deck, s));
    if (!excedentes.length) return;

    const btn = $("btn-dividir-todos");
    btn.disabled = true;
    $("label-btn-dividir-todos").textContent = "Dividindo slides…";

    // Snapshot completo para "Desfazer"
    const snapshot = {
      deckId: deck.deck_id,
      slides: JSON.parse(JSON.stringify(deck.slides)),
      decisoes: JSON.parse(JSON.stringify(state.decisoes)),
      edicoes: JSON.parse(JSON.stringify(state.edicoes)),
      fontesSlide: JSON.parse(JSON.stringify(state.fontesSlide)),
      layoutSlide: JSON.parse(JSON.stringify(state.layoutSlide)),
      slideIndex: state.slideIndex,
    };

    try {
      const payload = {
        slides: excedentes.map((s) => {
          const k = slideKey(deck.deck_id, s.id);
          const ed = state.edicoes[k] || s.sugerido;
          const temImg = Boolean(s.ilustracao_url || (s.original?.imagens || []).some((i) => i.url));
          return {
            slide_id: s.id,
            titulo: ed.titulo || s.sugerido.titulo || "",
            topicos: ed.topicos || s.sugerido.topicos || [],
            notas: ed.notas || s.sugerido.notas || "",
            tem_imagem: temImg,
          };
        }),
      };

      const res = await fetch("/api/slides/dividir-lote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao dividir slides em lote.");

      const mapa = data.resultados || {};
      const novosSlides = [];
      let totalDiv = 0;

      for (const s of deck.slides) {
        const partes = mapa[s.id];
        if (!partes || partes.length < 2) {
          novosSlides.push(s);
          continue;
        }
        totalDiv++;
        const k1 = slideKey(deck.deck_id, s.id);
        const p1 = partes[0];
        state.edicoes[k1] = { titulo: p1.titulo, topicos: [...p1.topicos], notas: p1.notas || "" };
        s.sugerido = { ...s.sugerido, ...state.edicoes[k1] };
        s.alertas_acessibilidade = (s.alertas_acessibilidade || []).filter((a) => a.tipo !== "excesso_texto");
        s.status_analise = s.alertas_acessibilidade.length ? s.status_analise : "ok";
        state.fontesSlide[k1] = { tituloPt: FONTE_TITULO_PADRAO, corpoPt: FONTE_CORPO_PADRAO, manual: false };
        state.layoutSlide[k1] = verificarTransbordoLocal(p1.titulo, p1.topicos, FONTE_TITULO_PADRAO, FONTE_CORPO_PADRAO, false);
        novosSlides.push(s);

        for (let pi = 1; pi < partes.length; pi++) {
          const pp = partes[pi];
          const novoId = `${s.id}-p${pi + 1}-${Date.now().toString(36).slice(-3)}`;
          const novoSlide = {
            id: novoId,
            numero: novosSlides.length + 1,
            eh_novo: true,
            status_analise: "ok",
            original: null,
            sugerido: { titulo: pp.titulo, topicos: [...pp.topicos], notas: pp.notas || "", imagens: [] },
            justificativa: `Dividido automaticamente em ${partes.length} slides para melhorar a legibilidade.`,
            alteracoes: [],
            alertas_acessibilidade: [],
            fontes: [],
            ilustracao_url: null,
            ilustracao_alt: null,
            ajustes_layout: [],
          };
          const kp = slideKey(deck.deck_id, novoId);
          state.decisoes[kp] = "aprovado";
          state.edicoes[kp] = { titulo: pp.titulo, topicos: [...pp.topicos], notas: pp.notas || "" };
          state.fontesSlide[kp] = { tituloPt: FONTE_TITULO_PADRAO, corpoPt: FONTE_CORPO_PADRAO, manual: false };
          state.layoutSlide[kp] = verificarTransbordoLocal(pp.titulo, pp.topicos, FONTE_TITULO_PADRAO, FONTE_CORPO_PADRAO, false);
          novosSlides.push(novoSlide);
        }
      }

      if (totalDiv > 0) {
        state.undoDivisaoLote = snapshot;
        deck.slides = novosSlides;
        renumerarSlides(deck);
        $("texto-divisao-lote").textContent = `${totalDiv} ${totalDiv === 1 ? "slide dividido" : "slides divididos"} · deck agora tem ${deck.slides.length} slides`;
        $("banner-divisao-lote").classList.remove("hidden");
        renderListaSlidesNav();
        renderSlideAtual();
        refreshIcons();
        agendarAutoSave();
      }
    } catch (err) {
      showAlert(`Erro ao dividir slides em lote: ${err.message}`, "error");
    } finally {
      atualizarBotaoDividirTodos();
      refreshIcons();
    }
  });

  $("btn-desfazer-divisao-lote").addEventListener("click", () => {
    const snap = state.undoDivisaoLote;
    const deck = currentDeck();
    if (!snap || !deck || snap.deckId !== deck.deck_id) return;
    deck.slides = snap.slides;
    state.decisoes = snap.decisoes;
    state.edicoes = snap.edicoes;
    state.fontesSlide = snap.fontesSlide;
    state.layoutSlide = snap.layoutSlide;
    state.slideIndex = Math.min(snap.slideIndex, Math.max(0, deck.slides.length - 1));
    state.undoDivisaoLote = null;
    $("banner-divisao-lote").classList.add("hidden");
    renderListaSlidesNav();
    renderSlideAtual();
    refreshIcons();
    agendarAutoSave();
    showAlert("Divisão em lote desfeita. Slides restaurados ao estado anterior.", "info");
  });

  $("btn-ir-exportar").addEventListener("click", () => goToStep(3));

  document.addEventListener("keydown", (e) => {
    if (state.step !== 2 || !state.analise) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const tag = (document.activeElement?.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.activeElement?.isContentEditable) {
      return;
    }

    const modais = ["modal-aquisicao", "modal-login", "modal-perfil", "modal-turma", "modal-status", "modal-apresentar"];
    if (modais.some((id) => { const el = $(id); return el && !el.classList.contains("hidden"); })) {
      return;
    }

    const deck = currentDeck();
    if (!deck || !deck.slides.length) return;

    if (e.key === "ArrowLeft") {
      if (state.slideIndex > 0) {
        e.preventDefault();
        selecionarSlide(state.slideIndex - 1);
      }
    } else if (e.key === "ArrowRight") {
      if (state.slideIndex < deck.slides.length - 1) {
        e.preventDefault();
        selecionarSlide(state.slideIndex + 1);
      }
    } else if (e.key === "a" || e.key === "A") {
      e.preventDefault();
      $("btn-decisao-aprovar").click();
    } else if (e.key === "m" || e.key === "M") {
      e.preventDefault();
      $("btn-decisao-original").click();
    } else if (e.key === "d" || e.key === "D") {
      e.preventDefault();
      $("btn-decisao-descartar").click();
    }
  });
}

// ==================== ETAPA 3 ====================
function renderStep3() {
  const deck = currentDeck();
  if (!deck) return;

  const turma = currentTurma();
  if (!$("export-materia").value && turma) $("export-materia").value = turma.materia || "";
  if (!$("export-turma").value && turma) {
    $("export-turma").value = [turma.codigo_turma, turma.semestre].filter(Boolean).join(" · ");
  }
  if (!$("export-professor").value && state.professor) {
    $("export-professor").value = state.professor.nome.replace(/^Prof\.?\s*/i, "");
  }

  let aprovados = 0, originais = 0, descartados = 0, pendentes = 0, novos = 0;
  deck.slides.forEach((s) => {
    const dec = state.decisoes[slideKey(deck.deck_id, s.id)] || "pendente";
    if (dec === "aprovado") aprovados++;
    else if (dec === "original") originais++;
    else if (dec === "descartado") descartados++;
    else if (dec === "pendente") pendentes++;
    if (s.eh_novo && dec === "aprovado") novos++;
  });

  $("resumo-exportacao").textContent =
    `Resumo: ${aprovados} aprovados · ${pendentes} pendentes · ${originais} originais mantidos · ${novos} novos slides · ${descartados} removidos`;

  // Item 5: Sem apresentação base, desabilita "Manter design original" com explicação clara
  const temBase = state.analise?.tem_arquivo_base !== false;
  const chkPres = $("chk-preservar-design");
  const lblPres = $("label-preservar-design");
  const descPres = $("desc-preservar-design");
  if (!temBase) {
    state.preservarDesign = false;
    chkPres.checked = false;
    chkPres.disabled = true;
    if (lblPres) lblPres.classList.add("opacity-60", "cursor-not-allowed");
    if (descPres) descPres.textContent = "Disponível só quando há uma apresentação base enviada. Escolha um dos 3 templates abaixo.";
  } else {
    chkPres.disabled = false;
    if (lblPres) lblPres.classList.remove("opacity-60", "cursor-not-allowed");
    if (descPres) descPres.textContent = "Em PPTX, preserva o template original evitando sobrepor imagens. Em PDF, converte em PPTX editável preservando fundo/logos e ajustando o contraste real do texto.";
  }

  const boxMulti = $("box-modo-multiplos");
  if (boxMulti) {
    boxMulti.classList.toggle("hidden", state.analise.decks.length <= 1);
  }

  renderIndiceReferenciasEtapa3(deck);
  atualizarSeletoresNivelWcag();
  atualizarCardsTema();
}

window.irParaSlideNaEtapa2 = function (deckId, slideId) {
  goToStep(2);
  window.irParaSlidePorId(deckId, slideId);
};

function renderIndiceReferenciasEtapa3(deck) {
  const resumoEl = $("resumo-indice-referencias");
  const listaEl = $("lista-indice-referencias");
  if (!deck || !resumoEl || !listaEl) return;

  const comprovadasMap = new Map();
  const manuaisLista = [];

  (deck.slides || []).forEach((slide, idx) => {
    const k = slideKey(deck.deck_id, slide.id);
    if ((state.decisoes[k] || "pendente") !== "aprovado") return;
    const refs = [];
    (slide.alteracoes || []).forEach((a) => (a.referencias || []).forEach((r) => refs.push(r)));
    if (!refs.length && slide.fontes) slide.fontes.forEach((r) => refs.push(r));

    refs.forEach((r) => {
      const titulo = String(r.titulo || "").trim();
      const url = String(r.url || "").trim();
      if (!titulo) return;
      if (r.tipo === "verificacao_manual") {
        manuaisLista.push({ titulo, slideIdx: idx + 1, slideId: slide.id });
        return;
      }
      const chave = `${titulo.toLowerCase()}|${url.toLowerCase()}`;
      if (!comprovadasMap.has(chave)) {
        comprovadasMap.set(chave, { titulo, url, tipo: r.tipo, slides: [] });
      }
      const item = comprovadasMap.get(chave);
      if (!item.slides.some((s) => s.slideId === slide.id)) {
        item.slides.push({ num: idx + 1, slideId: slide.id });
      }
    });
  });

  const comprovadas = Array.from(comprovadasMap.values());
  resumoEl.textContent = comprovadas.length
    ? `Índice de referências do deck (${comprovadas.length})`
    : "Índice de referências do deck (nenhuma)";

  if (!comprovadas.length && !manuaisLista.length) {
    listaEl.innerHTML = `<p class="text-puc-apoio">Nenhuma referência vinculada aos slides ativos deste deck.</p>`;
    return;
  }

  let html = "";
  if (comprovadas.length) {
    html += `<ul class="space-y-2 list-disc pl-5">` + comprovadas.map((item) => {
      const linksSlides = item.slides.map((s) =>
        `<button type="button" onclick="irParaSlideNaEtapa2('${escapeAttr(deck.deck_id)}', '${escapeAttr(s.slideId)}')" class="text-puc-vinho font-semibold hover:underline">Slide ${s.num}</button>`
      ).join(", ");
      const titHtml = item.url
        ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" class="text-puc-vinho font-semibold underline">${escapeHtml(item.titulo)}</a>`
        : `<span class="font-semibold text-puc-tinta">${escapeHtml(item.titulo)}</span>`;
      return `<li>${titHtml} <span class="text-xs text-puc-apoio">(${linksSlides})</span></li>`;
    }).join("") + `</ul>`;
  }
  if (manuaisLista.length) {
    html += `
      <div class="rounded-xl border border-amber-200 bg-amber-50/60 p-3 space-y-1.5">
        <p class="text-xs font-semibold text-amber-900">A conferir pelo professor (${manuaisLista.length})</p>
        <ul class="space-y-1 text-xs text-amber-950">
          ${manuaisLista.map((m) => `
            <li>
              <button type="button" onclick="irParaSlideNaEtapa2('${escapeAttr(deck.deck_id)}', '${escapeAttr(m.slideId)}')" class="text-puc-vinho font-semibold hover:underline">Slide ${m.slideIdx}</button>:
              ${escapeHtml(m.titulo)}
            </li>
          `).join("")}
        </ul>
      </div>
    `;
  }
  listaEl.innerHTML = html;
}

function atualizarCardsTema() {
  const opacidadeTemas = state.preservarDesign ? "opacity-45 pointer-events-none" : "";
  $("lista-temas").className = `grid grid-cols-1 sm:grid-cols-3 gap-4 transition ${opacidadeTemas}`;

  // 3.5: Com "Manter design original" marcado e múltiplos decks, desabilita "consolidado" e seleciona ".zip"
  const radioCons = $("radio-modo-consolidado");
  const lblCons = $("label-modo-consolidado");
  const descCons = $("desc-modo-consolidado");
  if (radioCons && lblCons && descCons) {
    const bloquearCons = Boolean(state.preservarDesign && state.analise?.decks?.length > 1);
    radioCons.disabled = bloquearCons;
    lblCons.classList.toggle("opacity-50", bloquearCons);
    lblCons.classList.toggle("cursor-not-allowed", bloquearCons);
    descCons.textContent = bloquearCons
      ? 'Indisponível com "Manter design original" — use "Separado em .zip" para preservar cada deck.'
      : "Tudo unido com slides divisores por aula";
    if (bloquearCons && radioCons.checked) {
      const radioZip = document.querySelector('input[name="modo-multiplos"][value="zip"]');
      if (radioZip) radioZip.checked = true;
    }
  }

  document.querySelectorAll(".tema-card").forEach((card) => {
    const selected = card.dataset.tema === state.tema;
    const radio = card.querySelector('input[type="radio"]');
    if (radio) radio.checked = selected;
    card.className = `tema-card cursor-pointer rounded-xl border-2 p-4 space-y-2.5 transition has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-puc-vinho has-[:focus-visible]:ring-offset-2 ${
      selected ? "border-puc-vinho bg-puc-suave/60" : "border-zinc-200 hover:border-zinc-300"
    }`;

    const infoEl = card.querySelector("[data-tema-contraste]");
    if (infoEl) {
      const temaKey = infoEl.dataset.temaContraste;
      const temaInfo = state.niveisWcagData?.temas?.[temaKey];
      const nv = state.nivelWcag || "AA";
      if (temaInfo) {
        const passa = Boolean(temaInfo.passa_por_nivel?.[nv]);
        const piorFmt = String(temaInfo.pior_contraste).replace(".", ",");
        const statusHtml = passa
          ? `<span class="inline-flex items-center gap-1 text-emerald-800 font-semibold"><i data-lucide="check-circle-2"></i><span>Passa em ${escapeHtml(nv)}</span></span>`
          : `<span class="inline-flex items-center gap-1 text-amber-800 font-semibold"><i data-lucide="alert-triangle"></i><span>Cores serão ajustadas para atingir ${escapeHtml(nv)}</span></span>`;
        infoEl.innerHTML = `
          <div>Pior contraste: <strong class="text-puc-tinta">${escapeHtml(piorFmt)}:1</strong></div>
          <div>${statusHtml}</div>
        `;
      } else {
        infoEl.innerHTML = "";
      }
    }
  });
  refreshIcons();
}

function buildSlidesExportacao(deck) {
  return deck.slides.map((s) => {
    const k = slideKey(deck.deck_id, s.id);
    const decRaw = state.decisoes[k] || "pendente";
    const dec = decRaw === "pendente" ? (s.eh_novo || !s.original ? "descartado" : "original") : decRaw;
    const ed = state.edicoes[k];
    const f = state.fontesSlide[k] || { tituloPt: FONTE_TITULO_PADRAO, corpoPt: FONTE_CORPO_PADRAO };
    const usarOriginal = dec === "original" && s.original;
    return {
      id: s.id,
      decisao: dec,
      titulo: usarOriginal ? s.original.titulo : ed.titulo,
      topicos: usarOriginal ? s.original.topicos : ed.topicos,
      notas: usarOriginal ? s.original.notas : ed.notas,
      alteracoes: s.alteracoes || [],
      fontes: s.fontes || [],
      alertas_acessibilidade: s.alertas_acessibilidade || [],
      ilustracao_url: s.ilustracao_url || null,
      ilustracao_alt: s.ilustracao_alt || null,
      imagens_originais: s.original ? (s.original.imagens || []) : [],
      tamanho_titulo_pt: f.tituloPt,
      tamanho_corpo_pt: f.corpoPt,
      termos_estrangeiros: s.sugerido?.termos_estrangeiros || [],
    };
  });
}

function contarSlidesPendentes(decks) {
  let total = 0;
  (decks || []).forEach((d) => {
    (d.slides || []).forEach((s) => {
      if ((state.decisoes[slideKey(d.deck_id, s.id)] || "pendente") === "pendente") total++;
    });
  });
  return total;
}

async function baixarArquivo(url, payload, nomeFallback, { manterAviso = false } = {}) {
  if (!manterAviso) hideAlert();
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

  $("chk-preservar-design").addEventListener("change", (e) => {
    state.preservarDesign = e.target.checked;
    atualizarCardsTema();
    agendarAutoSave();
  });

  document.querySelectorAll(".tema-card").forEach((card) => {
    card.addEventListener("click", () => {
      state.tema = card.dataset.tema;
      atualizarCardsTema();
      agendarAutoSave();
    });
  });

  $("btn-baixar-pptx").addEventListener("click", () => {
    const deck = currentDeck();
    if (!deck) return;

    const multiDecks = state.analise.decks.length > 1;
    const modoSel = document.querySelector('input[name="modo-multiplos"]:checked')?.value || "atual";
    const decksAlvo = multiDecks && (modoSel === "consolidado" || modoSel === "zip") ? state.analise.decks : [deck];
    const qtdPendentes = contarSlidesPendentes(decksAlvo);
    if (qtdPendentes > 0) {
      showAlert(
        `${qtdPendentes} ${qtdPendentes === 1 ? "slide ainda está pendente e será exportado" : "slides ainda estão pendentes e serão exportados"} sem as mudanças sugeridas.`,
        "info"
      );
    }

    if (multiDecks && (modoSel === "consolidado" || modoSel === "zip")) {
      const nomeArq = modoSel === "zip" ? "apresentacoes_atualizadas.zip" : "apresentacao_consolidada.pptx";
      baixarArquivo("/api/exportar/multiplos", {
        sessao_id: state.analise.sessao_id,
        modo: modoSel,
        tema: state.tema,
        nivel_wcag: state.nivelWcag || "AA",
        preservar_design: state.preservarDesign,
        nome_materia: $("export-materia").value.trim(),
        nome_professor: $("export-professor").value.trim(),
        turma_codigo: $("export-turma").value.trim(),
        incluir_slide_referencias: $("chk-slide-referencias").checked,
        decks: state.analise.decks.map((d) => ({
          deck_id: d.deck_id,
          nome_arquivo: d.nome_arquivo,
          slides: buildSlidesExportacao(d),
        })),
      }, nomeArq, { manterAviso: qtdPendentes > 0 });
      return;
    }

    baixarArquivo("/api/exportar", {
      sessao_id: state.analise.sessao_id,
      deck_id: deck.deck_id,
      nome_arquivo: deck.nome_arquivo,
      tema: state.tema,
      nivel_wcag: state.nivelWcag || "AA",
      preservar_design: state.preservarDesign,
      nome_materia: $("export-materia").value.trim(),
      nome_professor: $("export-professor").value.trim(),
      turma_codigo: $("export-turma").value.trim(),
      incluir_slide_referencias: $("chk-slide-referencias").checked,
      slides: buildSlidesExportacao(deck),
    }, deck.nome_arquivo.replace(/\.(pptx|pdf)$/i, "") + "_atualizado.pptx", { manterAviso: qtdPendentes > 0 });
  });

  const buildRelatorioPayload = (deck, formato) => ({
    sessao_id: state.analise.sessao_id,
    deck_id: deck.deck_id,
    nome_arquivo: deck.nome_arquivo,
    formato,
    tema: state.tema || "academico_pucpr",
    nivel_wcag: state.nivelWcag || "AA",
    score_acessibilidade_antes: deck.score_acessibilidade_antes,
    cobertura_plano: state.analise.cobertura_plano,
    slides: buildSlidesExportacao(deck),
    solicitacoes_aquisicao: Object.values(state.solicitacoesAquisicao),
  });

  const exportarRelatorio = (formato) => {
    const deck = currentDeck();
    if (!deck) return;
    const ext = formato === "html" ? "html" : "md";
    baixarArquivo("/api/relatorio", buildRelatorioPayload(deck, formato), `relatorio_curadoria.${ext}`);
  };

  const visualizarRelatorioHtml = async () => {
    const deck = currentDeck();
    if (!deck) return;

    // Abre a aba sincronamente no clique para não ser bloqueada pelo bloqueador de pop-ups
    const aba = window.open("", "_blank");
    if (aba) {
      aba.document.write(
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Gerando relatório…</title></head>' +
        '<body style="font-family:system-ui,sans-serif;padding:2rem;color:#3f3f46;">Gerando prévia do Relatório de Curadoria…</body></html>'
      );
      aba.document.close();
    }

    try {
      const res = await fetch("/api/relatorio", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildRelatorioPayload(deck, "html")),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Falha ao gerar prévia do relatório.");
      }
      const html = await res.text();
      const blob = new Blob([html], { type: "text/html;charset=utf-8" });
      const blobUrl = URL.createObjectURL(blob);

      if (aba && !aba.closed) {
        aba.location.replace(blobUrl);
      } else {
        window.open(blobUrl, "_blank", "noopener");
      }
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
    } catch (e) {
      if (aba && !aba.closed) aba.close();
      showAlert(e.message || "Erro ao abrir prévia do relatório.");
    }
  };

  $("btn-visualizar-relatorio")?.addEventListener("click", visualizarRelatorioHtml);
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
  return escapeHtml(String(str ?? "").replace(/\\/g, "\\\\").replace(/'/g, "\\'"));
}

function setupModais() {
  const modalLogin = $("modal-login");
  const setModoAuth = (modo) => {
    state.modoAuth = modo;
    $("campo-nome-cadastro").classList.toggle("hidden", modo !== "cadastro");
    $("btn-submit-auth").textContent = modo === "cadastro" ? "Criar conta e entrar" : "Entrar";
    $("tab-login").className = modo === "login" ? "flex-1 py-1.5 rounded-md bg-white text-puc-tinta shadow-xs" : "flex-1 py-1.5 rounded-md text-puc-apoio";
    $("tab-cadastro").className = modo === "cadastro" ? "flex-1 py-1.5 rounded-md bg-white text-puc-tinta shadow-xs" : "flex-1 py-1.5 rounded-md text-puc-apoio";
  };
  const abrirAuth = (modo = "login") => {
    setModoAuth(modo);
    $("auth-erro").classList.add("hidden");
    modalLogin.classList.remove("hidden");
  };
  $("btn-abrir-login").addEventListener("click", () => abrirAuth("login"));
  $("btn-abrir-cadastro")?.addEventListener("click", () => abrirAuth("cadastro"));
  $("btn-abrir-login-inline")?.addEventListener("click", () => abrirAuth("login"));
  $("btn-fechar-modal-login").addEventListener("click", () => modalLogin.classList.add("hidden"));
  modalLogin.addEventListener("click", (e) => {
    if (e.target === modalLogin) modalLogin.classList.add("hidden");
  });
  $("tab-login").addEventListener("click", () => setModoAuth("login"));
  $("tab-cadastro").addEventListener("click", () => setModoAuth("cadastro"));

  $("form-auth").addEventListener("submit", async (e) => {
    e.preventDefault();
    const erroEl = $("auth-erro");
    erroEl.classList.add("hidden");
    const url = state.modoAuth === "cadastro" ? "/api/auth/registrar" : "/api/auth/login";
    const body = state.modoAuth === "cadastro"
      ? { nome: $("auth-nome").value.trim(), email: $("auth-email").value.trim(), senha: $("auth-senha").value }
      : { email: $("auth-email").value.trim(), senha: $("auth-senha").value };

    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha na autenticação.");
      state.token = data.token;
      state.professor = data.professor;
      localStorage.setItem("atualizaaula_token", state.token);
      modalLogin.classList.add("hidden");
      await carregarTurmas();
      atualizarUIAuth();
      showAlert(`Sessão iniciada como ${state.professor.nome}.`, "success");
    } catch (err) {
      erroEl.textContent = err.message;
      erroEl.classList.remove("hidden");
    }
  });

  $("btn-demo-login-inline").addEventListener("click", loginDemo);
  $("btn-demo-login-modal").addEventListener("click", loginDemo);

  $("btn-sair").addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", headers: authHeaders() }).catch(() => {});
    state.token = "";
    state.professor = null;
    state.turmas = [];
    state.turmaAtivaId = null;
    localStorage.removeItem("atualizaaula_token");
    $("badge-autosave").classList.add("hidden");
    atualizarUIAuth();
  });

  const modalPerfil = $("modal-perfil");
  const atualizarCampoSenhaEmail = () => {
    if (!state.professor) return;
    const emailAtual = (state.professor.email || "").trim().toLowerCase();
    const emailNovo = ($("perfil-email")?.value || "").trim().toLowerCase();
    const mudou = Boolean(emailNovo && emailNovo !== emailAtual);
    $("wrap-perfil-senha-email")?.classList.toggle("hidden", !mudou);
    const inpSenhaEmail = $("perfil-senha-email");
    if (inpSenhaEmail) {
      inpSenhaEmail.required = mudou;
      if (!mudou) inpSenhaEmail.value = "";
    }
  };
  const abrirModalPerfil = () => {
    if (!state.professor || !modalPerfil) return;
    const isDemo = (state.professor.email || "").toLowerCase() === "prof.demo@pucpr.edu.br";
    $("perfil-nome").value = state.professor.nome || "";
    $("perfil-email").value = state.professor.email || "";
    $("perfil-email").disabled = isDemo;
    if ($("perfil-senha-email")) $("perfil-senha-email").value = "";
    atualizarCampoSenhaEmail();
    $("perfil-aviso-demo")?.classList.toggle("hidden", !isDemo);
    $("perfil-senha-atual").value = "";
    $("perfil-senha-nova").value = "";
    if ($("perfil-senha-confirmar")) {
      $("perfil-senha-confirmar").value = "";
      $("perfil-senha-confirmar").disabled = isDemo;
    }
    $("perfil-senha-atual").disabled = isDemo;
    $("perfil-senha-nova").disabled = isDemo;
    const btnSenha = $("btn-salvar-perfil-senha");
    if (btnSenha) btnSenha.disabled = isDemo;
    $("perfil-dados-msg")?.classList.add("hidden");
    $("perfil-senha-msg")?.classList.add("hidden");
    modalPerfil.classList.remove("hidden");
  };
  $("perfil-email")?.addEventListener("input", atualizarCampoSenhaEmail);
  $("header-prof-nome")?.addEventListener("click", abrirModalPerfil);
  $("btn-fechar-modal-perfil")?.addEventListener("click", () => modalPerfil?.classList.add("hidden"));
  modalPerfil?.addEventListener("click", (e) => {
    if (e.target === modalPerfil) modalPerfil.classList.add("hidden");
  });

  $("form-perfil-dados")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = $("perfil-dados-msg");
    msgEl.classList.add("hidden");
    try {
      const res = await fetch("/api/auth/perfil", {
        method: "PUT",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          nome: $("perfil-nome").value.trim(),
          email: $("perfil-email").value.trim(),
          senha_atual: $("perfil-senha-email")?.value || "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Não foi possível atualizar o perfil.");
      state.professor = data.professor;
      atualizarCampoSenhaEmail();
      atualizarUIAuth();
      msgEl.textContent = "Dados do perfil atualizados.";
      msgEl.className = "text-sm font-medium text-emerald-700";
      msgEl.classList.remove("hidden");
    } catch (err) {
      msgEl.textContent = err.message;
      msgEl.className = "text-sm font-medium text-red-700";
      msgEl.classList.remove("hidden");
    }
  });

  $("form-perfil-senha")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = $("perfil-senha-msg");
    msgEl.classList.add("hidden");
    const novaSenha = $("perfil-senha-nova").value;
    const confirmarSenha = $("perfil-senha-confirmar")?.value ?? "";
    if (novaSenha !== confirmarSenha) {
      msgEl.textContent = "A confirmação da nova senha não confere.";
      msgEl.className = "text-sm font-medium text-red-700";
      msgEl.classList.remove("hidden");
      return;
    }
    try {
      const res = await fetch("/api/auth/senha", {
        method: "PUT",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          senha_atual: $("perfil-senha-atual").value,
          nova_senha: novaSenha,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Não foi possível alterar a senha.");
      $("perfil-senha-atual").value = "";
      $("perfil-senha-nova").value = "";
      if ($("perfil-senha-confirmar")) $("perfil-senha-confirmar").value = "";
      msgEl.textContent = "Senha alterada com sucesso. Outras sessões foram encerradas.";
      msgEl.className = "text-sm font-medium text-emerald-700";
      msgEl.classList.remove("hidden");
    } catch (err) {
      msgEl.textContent = err.message;
      msgEl.className = "text-sm font-medium text-red-700";
      msgEl.classList.remove("hidden");
    }
  });

  $("btn-perfil-sair-todas")?.addEventListener("click", async () => {
    await fetch("/api/auth/sair-todas", { method: "POST", headers: authHeaders() }).catch(() => {});
    state.token = "";
    state.professor = null;
    state.turmas = [];
    state.turmaAtivaId = null;
    localStorage.removeItem("atualizaaula_token");
    $("badge-autosave")?.classList.add("hidden");
    modalPerfil?.classList.add("hidden");
    atualizarUIAuth();
    showAlert("Todas as sessões foram encerradas.", "info");
  });

  const modalTurma = $("modal-turma");
  $("btn-nova-turma").addEventListener("click", () => modalTurma.classList.remove("hidden"));
  $("btn-fechar-modal-turma").addEventListener("click", () => modalTurma.classList.add("hidden"));
  $("form-nova-turma").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await fetch("/api/turmas", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          materia: $("nova-turma-materia").value.trim(),
          codigo_turma: $("nova-turma-codigo").value.trim(),
          semestre: $("nova-turma-semestre").value.trim() || "2026/1",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao criar turma.");
      state.turmaAtivaId = data.turma.id;
      modalTurma.classList.add("hidden");
      $("form-nova-turma").reset();
      await carregarTurmas();
      showAlert(`Turma "${data.turma.materia}" criada.`, "success");
    } catch (err) {
      showAlert(err.message, "error");
    }
  });

  const modalAq = $("modal-aquisicao");
  $("btn-fechar-modal-aq").addEventListener("click", () => modalAq.classList.add("hidden"));
  modalAq.addEventListener("click", (e) => {
    if (e.target === modalAq) modalAq.classList.add("hidden");
  });
  $("btn-copiar-aquisicao").addEventListener("click", async () => {
    const texto = $("modal-aq-texto-copiar").value;
    try {
      await navigator.clipboard.writeText(texto);
      $("btn-copiar-aquisicao").textContent = "Copiado!";
      setTimeout(() => { $("btn-copiar-aquisicao").textContent = "Copiar solicitação"; }, 2000);
    } catch {
      $("modal-aq-texto-copiar").select();
      document.execCommand("copy");
      $("btn-copiar-aquisicao").textContent = "Copiado!";
    }
  });

  const btnVerPlano = $("btn-ver-conteudo-plano");
  if (btnVerPlano) {
    btnVerPlano.addEventListener("click", () => {
      const prev = $("plano-reaproveitado-preview");
      const aberto = !prev.classList.contains("hidden");
      prev.classList.toggle("hidden", aberto);
      btnVerPlano.innerHTML = aberto
        ? `<i data-lucide="eye"></i> Ver conteúdo`
        : `<i data-lucide="eye-off"></i> Ocultar conteúdo`;
      refreshIcons();
    });
  }

  // Modo Apresentar (escala contain com faixas pretas sem cortar nenhum slide)
  const apresentacaoState = {
    slides: [],
    idx: 0,
    wIn: 13.333,
    hIn: 7.5,
  };

  function ajustarFrameApresentacao() {
    const palco = $("apresentar-palco");
    const frame = $("apresentar-frame");
    if (!palco || !frame) return;
    const rect = palco.getBoundingClientRect();
    const availW = Math.max(100, rect.width - 16);
    const availH = Math.max(100, rect.height - 16);
    const baseW = apresentacaoState.wIn * 96;
    const baseH = apresentacaoState.hIn * 96;
    const escala = Math.min(availW / baseW, availH / baseH);
    frame.style.width = `${Math.floor(baseW * escala)}px`;
    frame.style.height = `${Math.floor(baseH * escala)}px`;
  }

  function renderSlideApresentacao() {
    const total = apresentacaoState.slides.length;
    if (!total) return;
    apresentacaoState.idx = Math.max(0, Math.min(total - 1, apresentacaoState.idx));
    $("apresentar-slide-img").src = apresentacaoState.slides[apresentacaoState.idx];
    $("apresentar-contador").textContent = `${apresentacaoState.idx + 1} / ${total}`;
    const ratio = (apresentacaoState.wIn / apresentacaoState.hIn).toFixed(2);
    const formato = Math.abs(apresentacaoState.wIn / apresentacaoState.hIn - 16 / 9) < 0.08
      ? "16:9"
      : Math.abs(apresentacaoState.wIn / apresentacaoState.hIn - 4 / 3) < 0.08
        ? "4:3"
        : `${apresentacaoState.wIn}×${apresentacaoState.hIn} in (${ratio})`;
    $("apresentar-dimensoes").textContent = `Proporção ${formato} · ajuste inteiro (contain)`;
    ajustarFrameApresentacao();
  }

  async function abrirModoApresentar() {
    const deck = currentDeck();
    if (!deck) return;
    const modal = $("modal-apresentar");
    const loading = $("apresentar-loading");
    modal.classList.remove("hidden");
    loading.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    ajustarFrameApresentacao();
    refreshIcons();

    try {
      const payload = {
        sessao_id: state.analise.sessao_id,
        deck_id: deck.deck_id,
        nome_arquivo: deck.nome_arquivo,
        tema: state.tema,
        nivel_wcag: state.nivelWcag || "AA",
        preservar_design: state.preservarDesign,
        nome_materia: $("export-materia").value.trim(),
        nome_professor: $("export-professor").value.trim(),
        turma_codigo: $("export-turma").value.trim(),
        incluir_slide_referencias: $("chk-slide-referencias").checked,
        slides: buildSlidesExportacao(deck),
      };
      const res = await fetch("/api/apresentar/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Falha ao renderizar apresentação.");
      apresentacaoState.slides = data.slides || [];
      apresentacaoState.wIn = data.slide_width_in || 13.333;
      apresentacaoState.hIn = data.slide_height_in || 7.5;
      apresentacaoState.idx = 0;
      renderSlideApresentacao();
    } catch (err) {
      modal.classList.add("hidden");
      document.body.style.overflow = "";
      showAlert(`Não foi possível abrir o modo Apresentar: ${err.message}`, "error");
    } finally {
      loading.classList.add("hidden");
    }
  }

  function fecharModoApresentar() {
    $("modal-apresentar").classList.add("hidden");
    document.body.style.overflow = "";
  }

  $("btn-apresentar-deck").addEventListener("click", abrirModoApresentar);
  $("btn-apresentar-export").addEventListener("click", abrirModoApresentar);
  $("btn-apresentar-fechar").addEventListener("click", fecharModoApresentar);
  $("btn-apresentar-ant").addEventListener("click", () => {
    apresentacaoState.idx--;
    renderSlideApresentacao();
  });
  $("btn-apresentar-prox").addEventListener("click", () => {
    apresentacaoState.idx++;
    renderSlideApresentacao();
  });
  window.addEventListener("resize", () => {
    if (!$("modal-apresentar").classList.contains("hidden")) ajustarFrameApresentacao();
  });
  document.addEventListener("keydown", (e) => {
    if ($("modal-apresentar").classList.contains("hidden")) return;
    if (e.key === "Escape") fecharModoApresentar();
    else if (e.key === "ArrowRight" || e.key === " ") {
      e.preventDefault();
      apresentacaoState.idx++;
      renderSlideApresentacao();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      apresentacaoState.idx--;
      renderSlideApresentacao();
    }
  });

  const modalStatus = $("modal-status");
  const abrirStatus = async () => {
    await carregarStatusSistema();
    modalStatus.classList.remove("hidden");
  };
  $("btn-status-sistema").addEventListener("click", abrirStatus);
  $("btn-footer-status")?.addEventListener("click", abrirStatus);
  $("btn-fechar-modal-status").addEventListener("click", () => modalStatus.classList.add("hidden"));
  modalStatus.addEventListener("click", (e) => {
    if (e.target === modalStatus) modalStatus.classList.add("hidden");
  });
}

function modoVisualizacaoSlideAtual() {
  const { original, atualizado } = state.visibilidadeSlide;
  if (original && atualizado) return "ambos";
  if (original) return "original";
  if (atualizado) return "atualizado";
  return "nenhum";
}

function aplicarVisibilidadePaineisSlide() {
  const grade = $("grade-comparacao-slide");
  const colOrig = $("coluna-slide-original");
  const colAtual = $("coluna-slide-atualizado");
  const avisoOcultos = $("aviso-paineis-ocultos");
  if (!grade || !colOrig || !colAtual || !avisoOcultos) return;

  const { original, atualizado } = state.visibilidadeSlide;
  const modo = modoVisualizacaoSlideAtual();
  const ambosVisiveis = original && atualizado;
  const nenhumVisivel = !original && !atualizado;

  grade.classList.toggle("hidden", nenhumVisivel);
  grade.classList.toggle("xl:grid-cols-2", ambosVisiveis);
  avisoOcultos.classList.toggle("hidden", !nenhumVisivel);

  colOrig.classList.toggle("hidden", !original);
  colAtual.classList.toggle("hidden", !atualizado);

  // Remove divisor esquerdo quando a coluna atualizada ocupa toda a largura
  colAtual.classList.toggle("xl:border-l", ambosVisiveis);
  colAtual.classList.toggle("xl:border-zinc-200", ambosVisiveis);
  colAtual.classList.toggle("xl:pl-8", ambosVisiveis);

  // Atualiza estado dos botões segmentados da barra
  document.querySelectorAll("#barra-visualizacao-slide [data-visao-slide]").forEach((btn) => {
    const ativo = btn.dataset.visaoSlide === modo;
    btn.setAttribute("aria-pressed", ativo ? "true" : "false");
    btn.className = ativo
      ? "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-white text-puc-tinta shadow-xs transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-puc-vinho"
      : "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium text-puc-apoio hover:text-puc-tinta transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-puc-vinho";
  });

  // Atualiza rótulo/ícone dos botões Expandir em cada coluna
  const btnExpOrig = $("btn-expandir-original");
  if (btnExpOrig) {
    const expOrig = modo === "original";
    btnExpOrig.setAttribute("aria-pressed", expOrig ? "true" : "false");
    btnExpOrig.title = expOrig ? "Voltar para lado a lado" : "Expandir versão original";
    btnExpOrig.innerHTML = expOrig
      ? `<i data-lucide="minimize-2"></i><span>Lado a lado</span>`
      : `<i data-lucide="maximize-2"></i><span>Expandir</span>`;
  }

  const btnExpAtual = $("btn-expandir-atualizado");
  if (btnExpAtual) {
    const expAtual = modo === "atualizado";
    btnExpAtual.setAttribute("aria-pressed", expAtual ? "true" : "false");
    btnExpAtual.title = expAtual ? "Voltar para lado a lado" : "Expandir proposta atualizada";
    btnExpAtual.innerHTML = expAtual
      ? `<i data-lucide="minimize-2"></i><span>Lado a lado</span>`
      : `<i data-lucide="maximize-2"></i><span>Expandir</span>`;
  }

  refreshIcons();
}

function definirVisaoSlide(modo) {
  if (modo === "ambos") state.visibilidadeSlide = { original: true, atualizado: true };
  else if (modo === "original") state.visibilidadeSlide = { original: true, atualizado: false };
  else if (modo === "atualizado") state.visibilidadeSlide = { original: false, atualizado: true };
  else state.visibilidadeSlide = { original: false, atualizado: false };
  aplicarVisibilidadePaineisSlide();
}

function setupControlesVisualizacaoSlide() {
  document.querySelectorAll("[data-visao-slide]").forEach((btn) => {
    btn.addEventListener("click", () => definirVisaoSlide(btn.dataset.visaoSlide));
  });

  $("btn-expandir-original")?.addEventListener("click", () => {
    definirVisaoSlide(modoVisualizacaoSlideAtual() === "original" ? "ambos" : "original");
  });
  $("btn-ocultar-original")?.addEventListener("click", () => {
    state.visibilidadeSlide.original = false;
    aplicarVisibilidadePaineisSlide();
  });

  $("btn-expandir-atualizado")?.addEventListener("click", () => {
    definirVisaoSlide(modoVisualizacaoSlideAtual() === "atualizado" ? "ambos" : "atualizado");
  });
  $("btn-ocultar-atualizado")?.addEventListener("click", () => {
    state.visibilidadeSlide.atualizado = false;
    aplicarVisibilidadePaineisSlide();
  });

  aplicarVisibilidadePaineisSlide();
}

function setupAcessibilidadeModaisETemas() {
  const modalIds = ["modal-login", "modal-perfil", "modal-turma", "modal-status", "modal-aquisicao"];
  let ultimoFocoAntesModal = null;

  const observer = new MutationObserver((mutations) => {
    mutations.forEach((m) => {
      const modal = m.target;
      const aberto = !modal.classList.contains("hidden");
      if (aberto) {
        if (document.activeElement && !modal.contains(document.activeElement)) {
          ultimoFocoAntesModal = document.activeElement;
        }
        const primeiroFocavel = modal.querySelector(
          'button:not([disabled]):not(.hidden), input:not([disabled]):not([type="hidden"]), textarea:not([disabled]), a[href]'
        );
        if (primeiroFocavel) {
          requestAnimationFrame(() => primeiroFocavel.focus());
        }
      } else if (ultimoFocoAntesModal && document.contains(ultimoFocoAntesModal)) {
        const aindaAberto = modalIds.some((id) => !$(id)?.classList.contains("hidden"));
        if (!aindaAberto) {
          const alvo = ultimoFocoAntesModal;
          ultimoFocoAntesModal = null;
          requestAnimationFrame(() => alvo.focus());
        }
      }
    });
  });

  modalIds.forEach((id) => {
    const el = $(id);
    if (el) observer.observe(el, { attributes: true, attributeFilter: ["class"] });
  });

  // Fechar modal aberto com tecla Escape
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    for (let i = modalIds.length - 1; i >= 0; i--) {
      const el = $(modalIds[i]);
      if (el && !el.classList.contains("hidden")) {
        el.classList.add("hidden");
        e.preventDefault();
        break;
      }
    }
  });

  // Seleção dos cards de tema pelo teclado (Tab + setas)
  document.querySelectorAll('input[name="tema"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) {
        state.tema = radio.value;
        atualizarCardsTema();
      }
    });
  });
}

function setupDropzonesUpload() {
  const configurar = (dropzoneId, inputId, extensoesAceitas, multiplo) => {
    const dz = $(dropzoneId);
    const input = $(inputId);
    if (!dz || !input) return;

    const destacar = (ativo) => {
      dz.classList.toggle("border-puc-vinho", ativo);
      dz.classList.toggle("bg-puc-suave", ativo);
      dz.classList.toggle("border-zinc-400", !ativo);
      dz.classList.toggle("bg-puc-papel", !ativo);
    };

    ["dragenter", "dragover"].forEach((ev) => {
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        destacar(true);
      });
    });

    ["dragleave", "drop"].forEach((ev) => {
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        destacar(false);
      });
    });

    dz.addEventListener("drop", (e) => {
      const todos = Array.from(e.dataTransfer?.files || []);
      if (inputId === "input-decks") {
        adicionarArquivosDecks(todos);
        return;
      }
      if (inputId === "input-plano-arquivo") {
        if (todos.length) definirArquivoPlano(todos[0]);
        return;
      }
      const arquivos = todos.filter((f) => {
        const nome = (f.name || "").toLowerCase();
        return extensoesAceitas.some((ext) => nome.endsWith(ext));
      });
      if (!arquivos.length) {
        showAlert(`Formato inválido. Use: ${extensoesAceitas.join(", ")}.`, "error");
        return;
      }
      const dt = new DataTransfer();
      (multiplo ? arquivos : [arquivos[0]]).forEach((f) => dt.items.add(f));
      input.files = dt.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  };

  configurar("dropzone-plano", "input-plano-arquivo", [".pdf", ".docx", ".txt"], false);
  configurar("dropzone-decks", "input-decks", [".pptx", ".pdf"], true);
}

let _toastTimer = null;

function showToast(msg, tipo = "info") {
  const el = $("toast-feedback");
  if (!el) return;
  const estilos = {
    success: "bg-emerald-950/95 text-white border-emerald-800",
    warn: "bg-amber-950/95 text-amber-50 border-amber-800",
    info: "bg-zinc-900/95 text-white border-zinc-700",
  };
  el.className = `fixed bottom-4 left-4 z-40 max-w-sm rounded-xl border px-4 py-2.5 text-sm font-medium shadow-lg backdrop-blur-xs transition ${estilos[tipo] || estilos.info}`;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function atualizarBotoesDecisaoSlide() {
  const deck = currentDeck();
  const slide = currentSlide();
  if (!deck || !slide) return;
  const dec = state.decisoes[slideKey(deck.deck_id, slide.id)] || "pendente";

  const btnAprovar = $("btn-decisao-aprovar");
  const btnOriginal = $("btn-decisao-original");
  const btnDescartar = $("btn-decisao-descartar");

  if (btnAprovar) {
    const ativo = dec === "aprovado";
    btnAprovar.setAttribute("aria-pressed", ativo ? "true" : "false");
    btnAprovar.className = ativo
      ? "inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold bg-emerald-700 text-white ring-2 ring-emerald-700/30 ring-offset-1 transition"
      : "inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 transition";
  }
  if (btnOriginal) {
    const ativo = dec === "original";
    btnOriginal.setAttribute("aria-pressed", ativo ? "true" : "false");
    btnOriginal.className = ativo
      ? "px-3.5 py-2 rounded-lg text-sm font-semibold bg-zinc-900 text-white ring-2 ring-zinc-900/25 ring-offset-1 transition"
      : "px-3.5 py-2 rounded-lg text-sm font-semibold border border-zinc-300 bg-white hover:bg-zinc-50 text-puc-tinta transition";
  }
  if (btnDescartar) {
    const ativo = dec === "descartado";
    btnDescartar.setAttribute("aria-pressed", ativo ? "true" : "false");
    btnDescartar.className = ativo
      ? "px-3 py-2 rounded-lg text-sm font-semibold bg-red-700 text-white ring-2 ring-red-700/25 ring-offset-1 transition"
      : "text-sm font-medium text-red-700 hover:underline px-2 py-2 transition";
  }
}

function atualizarNavegacaoRodapeSlide() {
  const deck = currentDeck();
  const btnAnt = $("btn-slide-anterior");
  const btnProx = $("btn-slide-proximo");
  const ind = $("indicador-slide-rodape");
  if (!deck || !btnAnt || !btnProx || !ind) return;

  const total = deck.slides.length;
  btnAnt.disabled = state.slideIndex <= 0;
  btnProx.disabled = state.slideIndex >= total - 1;
  ind.textContent = `Slide ${state.slideIndex + 1} de ${total}`;
  atualizarBotoesDecisaoSlide();
}

function setupNavegacaoRodapeSlide() {
  $("btn-slide-anterior")?.addEventListener("click", () => {
    if (state.slideIndex > 0) {
      window.selecionarSlide(state.slideIndex - 1);
      atualizarNavegacaoRodapeSlide();
      $("slide-header-bar")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
  $("btn-slide-proximo")?.addEventListener("click", () => {
    const deck = currentDeck();
    if (deck && state.slideIndex < deck.slides.length - 1) {
      window.selecionarSlide(state.slideIndex + 1);
      atualizarNavegacaoRodapeSlide();
      $("slide-header-bar")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });

  // Mantém o rodapé sincronizado sempre que o slide atual for re-renderizado
  const badgeNum = $("slide-numero-badge");
  if (badgeNum) {
    new MutationObserver(() => atualizarNavegacaoRodapeSlide()).observe(badgeNum, {
      childList: true,
      characterData: true,
      subtree: true,
    });
  }
}

// ==================== BOOT ====================
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-step-btn]").forEach((btn) => {
    btn.addEventListener("click", () => goToStep(Number(btn.dataset.stepBtn)));
  });
  carregarStatusSistema();
  carregarNiveisWcag();
  restaurarSessaoAuth();
  setupSeletoresNivelWcag();
  setupStep1();
  setupDropzonesUpload();
  setupStep2();
  setupControlesVisualizacaoSlide();
  setupNavegacaoRodapeSlide();
  setupStep3();
  setupModais();
  setupAcessibilidadeModaisETemas();
  goToStep(1);
  refreshIcons();
});
