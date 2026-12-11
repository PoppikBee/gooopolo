// Prisme — interface web (vanilla JS, aucun build)
"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { q: "", keywords: [], allKeywords: [], current: null };

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c instanceof Node ? c : document.createTextNode(c));
  return node;
}

// ---------- statut ----------
async function refreshStatus() {
  const s = await api("/api/status");
  $("#status").textContent = `${s.photos} photos · ${s.vocabulary_size} mots-clés connus`;
  return s;
}

// ---------- grille ----------
function tile(photo, onClick) {
  const t = el("button", { class: "tile", title: photo.name, onclick: () => onClick(photo) },
    el("img", { src: photo.thumb_url, loading: "lazy", alt: photo.name }));
  if (photo.score !== undefined && state.q) {
    t.append(el("span", { class: "score" }, photo.score.toFixed(2)));
  }
  return t;
}

async function runSearch() {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  state.keywords.forEach((k) => params.append("kw", k));
  params.set("limit", "300");

  const data = state.q || state.keywords.length
    ? await api(`/api/search?${params}`)
    : await api("/api/photos?limit=300");

  const grid = $("#grid");
  grid.replaceChildren(...data.items.map((p) => tile(p, openDetail)));
  $("#empty").hidden = data.items.length > 0 || state.q || state.keywords.length;

  const parts = [];
  if (state.q) parts.push(`« ${state.q} »`);
  if (state.keywords.length) parts.push(state.keywords.join(" + "));
  $("#result-info").textContent = parts.length
    ? `${data.items.length} résultat(s) pour ${parts.join(" · ")}`
    : `${data.total ?? data.items.length} photo(s), les plus récentes d'abord`;
  renderActiveKeywords();
}

// ---------- mots-clés ----------
function renderActiveKeywords() {
  const box = $("#active-kw");
  if (!state.keywords.length) {
    box.replaceChildren(el("em", { class: "muted" }, "Aucun"));
    return;
  }
  box.replaceChildren(...state.keywords.map((k) =>
    el("span", { class: "chip manual" }, k,
      el("button", { title: "Retirer", onclick: () => toggleKeyword(k) }, "×"))));
}

function toggleKeyword(label) {
  const i = state.keywords.indexOf(label);
  if (i >= 0) state.keywords.splice(i, 1); else state.keywords.push(label);
  runSearch();
}

async function loadKeywords() {
  state.allKeywords = (await api("/api/keywords")).items;
  renderKeywords();
}

function renderKeywords() {
  const filter = $("#kw-filter").value.trim().toLowerCase();
  const byCat = new Map();
  for (const k of state.allKeywords) {
    if (filter && !k.label.toLowerCase().includes(filter)) continue;
    if (!byCat.has(k.category)) byCat.set(k.category, []);
    byCat.get(k.category).push(k);
  }
  const nodes = [];
  for (const [cat, items] of byCat) {
    nodes.push(el("div", { class: "kw-cat" }, cat));
    for (const k of items) {
      nodes.push(el("button", { class: "kw-item", onclick: () => toggleKeyword(k.label) },
        el("span", {}, k.label), el("small", {}, String(k.n))));
    }
  }
  $("#keywords").replaceChildren(...(nodes.length ? nodes : [el("em", { class: "muted" }, "—")]));
}

// ---------- détail ----------
async function openDetail(photo) {
  const d = await api(`/api/photos/${photo.id}`);
  state.current = d;
  $("#detail-img").src = d.file_url;
  $("#detail-img").alt = d.name;
  $("#detail-name").textContent = d.name;
  const meta = [
    ["Dossier", d.path.slice(0, d.path.length - d.name.length)],
    ["Dimensions", `${d.width} × ${d.height}`],
    ["Date", d.taken_at ? new Date(d.taken_at).toLocaleString("fr-FR") : "—"],
    ["Appareil", d.camera || "—"],
  ];
  $("#detail-meta").replaceChildren(...meta.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  renderDetailKeywords(d.keywords);
  if (!$("#detail").open) $("#detail").showModal();

  const sim = await api(`/api/photos/${photo.id}/similar?limit=12`);
  $("#similar").replaceChildren(...sim.items.map((p) => tile(p, openDetail)));
}

function renderDetailKeywords(list) {
  $("#detail-kw").replaceChildren(...list.map((k) =>
    el("span", { class: `chip ${k.source}`, title: k.category },
      k.label,
      k.source === "ai" ? el("span", { class: "score" }, `${Math.round(k.score * 100)}%`) : "",
      el("button", { title: "Retirer ce mot-clé", onclick: () => removeKeyword(k.label) }, "×"))));
}

async function removeKeyword(label) {
  const id = state.current.id;
  const r = await api(`/api/photos/${id}/keywords/${encodeURIComponent(label)}`, { method: "DELETE" });
  renderDetailKeywords(r.keywords);
  loadKeywords();
}

$("#add-kw").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("#add-kw-input");
  const label = input.value.trim();
  if (!label) return;
  const r = await api(`/api/photos/${state.current.id}/keywords`, {
    method: "POST", body: JSON.stringify({ label }),
  });
  input.value = "";
  renderDetailKeywords(r.keywords);
  loadKeywords();
});

$("#detail-close").addEventListener("click", () => $("#detail").close());
$("#detail").addEventListener("click", (e) => { if (e.target === $("#detail")) $("#detail").close(); });

// ---------- indexation ----------
$("#scan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const folder = $("#folder").value.trim();
  localStorage.setItem("prisme.folder", folder);
  $("#job").hidden = false;
  try {
    const job = await api("/api/library/scan", {
      method: "POST", body: JSON.stringify({ folder, retag: $("#retag").checked }),
    });
    pollJob(job.id);
  } catch (err) {
    $("#job-text").textContent = `Erreur : ${err.message}`;
  }
});

async function pollJob(id) {
  const job = await api(`/api/jobs/${id}`);
  const pct = job.total ? Math.round((100 * job.processed) / job.total) : 0;
  $("#job-bar").style.width = `${pct}%`;
  $("#job-text").textContent =
    `${job.processed}/${job.total} · ${job.indexed} analysées · ${job.skipped} déjà à jour` +
    (job.errors.length ? ` · ${job.errors.length} erreur(s)` : "");
  if (job.status === "running" || job.status === "pending") {
    setTimeout(() => pollJob(id), 800);
    if (job.indexed && job.indexed % 64 === 0) runSearch();
  } else {
    if (job.status === "error") $("#job-text").textContent += ` — échec : ${job.errors.at(-1)}`;
    await Promise.all([refreshStatus(), loadKeywords(), runSearch()]);
  }
}

// ---------- recherche ----------
$("#search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  state.q = $("#q").value.trim();
  runSearch();
});
$("#kw-filter").addEventListener("input", renderKeywords);

// ---------- démarrage ----------
$("#folder").value = localStorage.getItem("prisme.folder") || "";
refreshStatus().then(() => Promise.all([loadKeywords(), runSearch()])).catch((err) => {
  $("#status").textContent = `Serveur injoignable : ${err.message}`;
});
