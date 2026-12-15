// GraphQA web app: system connections map, node details, impact highlight, API contract table.
const COLORS = ["#7c3aed", "#2563eb", "#0891b2", "#ca8a04", "#16a34a", "#64748b"];
const KIND = ["Screen", "Component", "Frontend service", "API endpoint / topic", "Controller", "Backend class"];
const $ = (s) => document.querySelector(s);
const api = (p) => fetch(p).then((r) => r.json());
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let cy, data;

// ---------------------------------------------------------------- layout: columns, ordered to reduce crossings
function positions(nodes, edges, width) {
  const byLayer = [[], [], [], [], [], []];
  nodes.forEach((n) => byLayer[n.layer].push(n));
  const pos = {}, colW = Math.max(220, width / 6), rowH = 34;
  const preds = {}, succs = {};
  edges.forEach((e) => { (preds[e.target] ||= []).push(e.source); (succs[e.source] ||= []).push(e.target); });
  byLayer[0].sort((a, b) => a.label.localeCompare(b.label));
  const place = (L) => byLayer[L].forEach((n, i) => (pos[n.id] = { x: (L + 0.5) * colW, y: 60 + i * rowH }));
  place(0);
  const bary = (n, nbrs) => { const ys = (nbrs[n.id] || []).map((p) => pos[p]?.y).filter((y) => y != null);
    return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 1e9; };
  for (let sweep = 0; sweep < 2; sweep++) {
    for (let L = 1; L < 6; L++) { byLayer[L].sort((a, b) => bary(a, preds) - bary(b, preds) || a.label.localeCompare(b.label)); place(L); }
    for (let L = 4; L >= 0; L--) { byLayer[L].sort((a, b) => bary(a, succs) - bary(b, succs)); place(L); }
  }
  return { pos, colW };
}

function shortLabel(n) {
  if (n.type === "endpoint") return n.label.replace(/^(\w+) \/[^/]+\/api/, "$1 ");   // drop context + /api prefix
  return n.label.length > 30 ? n.label.slice(0, 29) + "…" : n.label;
}

async function init() {
  data = await api("/api/map");
  const s = data.summary;
  $("#project").innerHTML = `${esc(s.frontend)} ⇄ ${esc(s.backend)}`;
  $("#stats").textContent = `${data.nodes.length} parts · ${data.edges.length} connections · ${s.endpoints} endpoints · ${s.screens} screens`;
  $("#legend").innerHTML = KIND.map((k, i) => `<li><span style="background:${COLORS[i]}"></span>${k}</li>`).join("");

  const width = $("#cy").clientWidth || 1200;
  const { pos, colW } = positions(data.nodes, data.edges, width);
  const elements = [];
  data.layers.forEach((name, L) => elements.push({ data: { id: "head" + L, label: name.toUpperCase(), head: 1, color: COLORS[L] },
    position: { x: (L + 0.5) * colW, y: 18 }, selectable: false, grabbable: false }));
  data.nodes.forEach((n) => { const label = shortLabel(n);
    elements.push({ data: { id: n.id, label, w: Math.round(label.length * 6.3 + 18), color: COLORS[n.layer], layer: n.layer }, position: pos[n.id] }); });
  data.edges.forEach((e, i) => elements.push({ data: { id: "e" + i, source: e.source, target: e.target, ew: Math.min(4, 1 + Math.log2(e.count)) } }));

  cy = cytoscape({
    container: $("#cy"), elements, layout: { name: "preset" }, wheelSensitivity: 0.25, minZoom: 0.2, maxZoom: 2.5,
    style: [
      { selector: "node", style: { shape: "round-rectangle", width: "data(w)", height: 24, label: "data(label)",
          "font-size": 11, "text-valign": "center", "text-halign": "center", "background-color": "#fff",
          "border-width": 1.5, "border-color": "data(color)", color: "#1b2330" } },
      { selector: "node[head]", style: { width: 160, "background-opacity": 0, "border-width": 0, color: "data(color)", "font-weight": 700, "font-size": 12 } },
      { selector: "edge", style: { width: "data(ew)", "line-color": "#cbd2dc", "curve-style": "bezier", "target-arrow-shape": "triangle",
          "target-arrow-color": "#cbd2dc", "arrow-scale": 0.6, opacity: 0.55 } },
      { selector: ".faded", style: { opacity: 0.12 } },
      { selector: "node.focus", style: { "background-color": "data(color)", color: "#fff", "border-width": 2 } },
      { selector: "node.near", style: { "border-width": 3 } },
      { selector: "edge.near", style: { "line-color": "#3b5bdb", "target-arrow-color": "#3b5bdb", opacity: 1 } },
      { selector: "node.hit", style: { "background-color": "#fff7ed", "border-color": "#ea580c", "border-width": 3, color: "#1b2330" } },
      { selector: "edge.hit", style: { "line-color": "#ea580c", "target-arrow-color": "#ea580c", opacity: 1 } },
    ],
  });
  // fit the width (6 readable columns) and start at the top; the user scrolls/pans down
  const bb = cy.nodes().boundingBox();
  cy.zoom(Math.min(1.1, ($("#cy").clientWidth - 40) / bb.w));
  cy.pan({ x: 20 - bb.x1 * cy.zoom(), y: 10 - bb.y1 * cy.zoom() });
  cy.on("tap", "node", (ev) => { if (!ev.target.data("head")) select(ev.target.id()); });
  cy.on("tap", (ev) => { if (ev.target === cy) clearHighlight(); });
}

function clearHighlight() {
  cy.elements().removeClass("faded focus near hit");
  $("#panel").classList.add("empty");
}

// ---------------------------------------------------------------- details panel
async function select(id) {
  const d = await api("/api/node?id=" + encodeURIComponent(id));
  const node = cy.getElementById(id);
  cy.elements().removeClass("faded focus near hit");
  if (node.nonempty()) {
    const hood = node.closedNeighborhood();
    cy.elements().not(hood).not("node[head]").addClass("faded");
    hood.addClass("near"); node.addClass("focus");
    cy.animate({ center: { eles: node }, duration: 250 });
  }
  const L = d.layer ?? 0, list = (arr, f) => arr.length ? `<ul>${arr.map(f).join("")}</ul>` : `<p class="muted">none</p>`;
  const linkItem = (x) => `<li class="link" data-id="${esc(x.id)}">${esc(x.label)} <span class="muted">${esc(Object.keys(x.relations).join(", "))}</span></li>`;
  let html = `<span class="kind" style="background:${COLORS[L]}">${KIND[L]}</span>
    <h2>${esc(d.label)}</h2><div class="loc">${esc(d.repo)} · ${esc(d.file)}:${esc(d.line)}</div>`;
  if (d.metadata?.summary) html += `<p>${esc(d.metadata.summary)}</p>`;
  html += `<button class="primary" id="impact-btn">What does a change here affect?</button><div id="impact"></div>`;
  if (d.ui?.length) html += `<h4>User actions on this screen part (${d.ui.length})</h4>` +
      list(d.ui, (u) => `<li><code>${esc(u.label)}</code> ${u.text ? "“" + esc(u.text) + "”" : ""}<div class="loc">${esc(u.expr)}</div></li>`);
  if (d.callers?.length) html += `<h4>Called from the frontend</h4>` +
      list(d.callers, (c) => `<li><code>${esc(c.class)}.${esc(c.function)}</code><div class="loc">${esc(c.file)}:${c.line}</div></li>`);
  html += `<h4>Used by (${d.incoming.length})</h4>` + list(d.incoming, linkItem);
  html += `<h4>Depends on (${d.outgoing.length})</h4>` + list(d.outgoing, linkItem);
  if (d.members?.length) html += `<h4>Members (${d.members.length})</h4>` + list(d.members, (m) => `<li><code>${esc(m)}</code></li>`);
  const panel = $("#panel"); panel.classList.remove("empty"); panel.querySelector(".panel-body").innerHTML = html;
  panel.querySelectorAll("li.link").forEach((li) => li.onclick = () => select(li.dataset.id));
  $("#impact-btn").onclick = () => showImpact(id);
}

async function showImpact(id) {
  const r = await api("/api/impact?id=" + encodeURIComponent(id));
  cy.elements().removeClass("near").addClass("faded");
  const hit = cy.collection(r.classes.map((c) => cy.getElementById(c)).filter((n) => n.nonempty()));
  hit.add(cy.getElementById(id)).removeClass("faded").addClass("hit");
  hit.edgesWith(hit).removeClass("faded").addClass("hit");
  const fn = r.functions.filter((f) => f.depth > 0).slice(0, 40);
  $("#impact").innerHTML = `<div class="impact-box">
    <h4>Screens to retest (${r.screens.length})</h4>${r.screens.length ? r.screens.map((s) => `<span class="pill">${esc(s)}</span>`).join("") : '<p class="muted">no screen reached</p>'}
    <h4>UI elements a user touches (${r.ui.length})</h4><ul>${r.ui.slice(0, 25).map((u) =>
      `<li><code>${esc(u.label)}</code> ${u.text ? "“" + esc(u.text) + "”" : ""} <span class="muted">${esc(u.component)}</span></li>`).join("")}</ul>
    <h4>Code on the path (${fn.length})</h4><ul>${fn.map((f) =>
      `<li style="padding-left:${Math.min(f.depth, 8) * 8}px"><code>${esc(f.label)}</code> <span class="muted">${esc((f.file || "").split("/").pop())} · ${esc(f.via)}</span></li>`).join("")}</ul>
    <h4>Tests</h4>${r.coverage_measured ? (r.tests.length ? r.tests.map((t) => `<span class="pill ok">${esc(t)}</span>`).join("") : '<span class="pill bad">no test executes this path</span>')
      : '<p class="muted">Coverage not measured yet - comes with the Test cases step.</p>'}
  </div>`;
}

// ---------------------------------------------------------------- search
let timer;
$("#search").addEventListener("input", (e) => {
  clearTimeout(timer);
  const q = e.target.value.trim(), box = $("#results");
  if (q.length < 2) { box.style.display = "none"; return; }
  timer = setTimeout(async () => {
    const hits = await api("/api/search?q=" + encodeURIComponent(q));
    box.innerHTML = hits.map((h) => `<div data-id="${esc(h.id)}"><span>${esc(h.label)}</span><span class="muted">${KIND[h.layer]}</span></div>`).join("") || '<div class="muted">no match</div>';
    box.style.display = "block";
    box.querySelectorAll("div[data-id]").forEach((d) => d.onclick = () => { box.style.display = "none"; select(d.dataset.id); });
  }, 150);
});
$("#clear").onclick = clearHighlight;

// ---------------------------------------------------------------- tabs + contract table
document.querySelectorAll(".tab[data-tab]").forEach((t) => t.onclick = async () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  document.querySelectorAll(".tab-body").forEach((b) => b.classList.toggle("active", b.id === "tab-" + t.dataset.tab));
  document.body.classList.toggle("on-map", t.dataset.tab === "map");
  if (t.dataset.tab === "contract") renderContract();
  if (t.dataset.tab === "cases") loadCases();
  if (t.dataset.tab === "results") renderResults();
  if (t.dataset.tab === "bugs") loadBugs();
  if (t.dataset.tab === "blind") renderBlind();
  if (t.dataset.tab === "flows") loadFlows();
  if (t.dataset.tab === "stories") loadStories();
});

let contractDone = false;
async function renderContract() {
  if (contractDone) return; contractDone = true;
  const c = await api("/api/contract");
  $("#contract-summary").innerHTML = Object.entries(c.summary).map(([k, v]) =>
    `<span class="pill ${k === "MATCHED" ? "ok" : k === "NO_ENDPOINT" || k === "WRONG_METHOD" ? "bad" : ""}">${k}: ${v}</span>`).join("");
  const order = { NO_ENDPOINT: 0, WRONG_METHOD: 1, UNRESOLVED: 2, MATCHED: 3, EXTERNAL: 4 };
  $("#contract-table tbody").innerHTML = c.results.sort((a, b) => order[a.status] - order[b.status]).map((r) => `<tr>
    <td class="st-${r.status}">${r.status}</td><td>${esc(r.method)}</td><td><code>${esc(r.path)}</code></td>
    <td>${esc(r.class)}.${esc(r.function)}<div class="loc">${esc(r.file)}:${r.line}</div></td><td>${esc(r.endpoint || "")}</td></tr>`).join("");
  const sv = await api("/api/services");
  if (sv.calls.length || sv.topics.length) {
    $("#svc-section").innerHTML = `<h3>Service → service calls</h3>
      <p class="muted">Calls one backend makes to another (Feign, RestTemplate, WebClient). The other service's base URL comes from
        configuration or service discovery, so these are matched by the end of the path.</p>
      <table><thead><tr><th>Status</th><th>Method</th><th>Path called</th><th>From</th><th>Endpoint</th></tr></thead><tbody>${
      sv.calls.map((x) => `<tr><td class="st-${x.status}">${x.status}${x.confidence ? ` <span class="muted small">${x.confidence}</span>` : ""}</td>
        <td>${esc(x.method)}</td><td><code>${esc(x.path)}</code><div class="muted small">${esc(x.via)}${x.target_service ? " → " + esc(x.target_service) : ""}</div></td>
        <td>${esc(x.repo)}: ${esc(x.function || "")}<div class="loc">${esc(x.file)}:${x.line}</div></td><td>${esc(x.endpoint || "")}</td></tr>`).join("")}</tbody></table>
      <h3>Messages (topics)</h3><table><thead><tr><th>Status</th><th>Topic</th><th>Published by</th><th>Consumed by</th></tr></thead><tbody>${
      sv.topics.map((t) => `<tr><td class="${t.status === "OK" ? "st-MATCHED" : "st-NO_ENDPOINT"}">${t.status.replace("_", " ")}</td><td><code>${esc(t.topic)}</code></td>
        <td>${t.publishers.map((u) => `${esc(u.repo)}: ${esc(u.function)}`).join("<br>") || "-"}</td>
        <td>${t.consumers.map((u) => `${esc(u.repo)}: ${esc(u.function)}`).join("<br>") || "-"}</td></tr>`).join("")}</tbody></table>`;
  }
  $("#unused-table tbody").innerHTML = c.unused_endpoints.map((e) => `<tr><td>${esc(e.method)}</td><td><code>${esc(e.path)}</code></td>
    <td>${esc(e.handler || "")}<div class="loc">${esc(e.handler_file || "")}</div></td></tr>`).join("");
}

// ---------------------------------------------------------------- test cases
let CASES = [], current = null;
const send = (url, body) => fetch(url, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());

async function loadCases() {
  CASES = await api("/api/cases");
  renderCaseList();
  if (!current && CASES.length) showCase(CASES[0].id);
}

function renderCaseList() {
  const q = $("#case-search").value.toLowerCase(), fr = $("#f-review").value, fs = $("#f-result").value;
  const list = CASES.filter((c) => (!q || (c.title + " " + c.screens.join(" ")).toLowerCase().includes(q))
    && (!fr || c.review === fr) && (!fs || c.result === fs));
  $("#case-count").textContent = `${list.length} of ${CASES.length} test cases · ${CASES.filter((c) => c.review === "approved").length} approved`;
  let html = "", last = null;
  for (const c of list) {
    const grp = c.story ? "Story " + c.story + (c.evidence.story ? " - " + c.evidence.story.split(" - ").slice(1).join(" - ") : "") : c.screens[0];
    if (grp !== last) { last = grp; html += `<div class="group-head">${esc(last || "")}</div>`; }
    html += `<div class="case-item ${current === c.id ? "sel" : ""}" data-id="${c.id}">
      <div class="t">${esc(c.title)}</div>
      <span class="tag ${c.kind}">${c.kind}</span><span class="tag ${c.review}">${c.review}</span>
      <span class="tag ${c.result.replace(" ", "")}">${c.result}</span>
      ${c.automated_tests.length ? `<span class="tag auto">automated ×${c.automated_tests.length}</span>` : ""}${c.stale ? '<span class="tag">stale</span>' : ""}
      ${c.value ? `<span class="tag">${esc(c.value)} value</span>` : ""}</div>`;
  }
  $("#case-items").innerHTML = html || '<div class="pad muted">No test case matches.</div>';
  document.querySelectorAll(".case-item").forEach((el) => el.onclick = () => showCase(el.dataset.id));
}
["#case-search", "#f-review", "#f-result"].forEach((s) => $(s).addEventListener("input", renderCaseList));

function showCase(id) {
  current = id; renderCaseList();
  const c = CASES.find((x) => x.id === id);
  const btn = (field, v) => `<button class="btn ${c[field] === v ? "on " + v.replace(" ", "") : ""}" data-f="${field}" data-v="${v}">${v}</button>`;
  $("#case-detail").innerHTML = `
    <div class="muted small">${c.id} · ${esc(c.component)} · ${c.source}${c.edited ? " · edited by tester" : ""}</div>
    <input class="title" id="c-title" value="${esc(c.title)}">
    <div class="row" style="margin-top:6px">${c.screens.map((s) => `<span class="pill">${esc(s)}</span>`).join("")}</div>
    <label>Review</label><div class="row">${btn("review", "approved")}${btn("review", "rejected")}${btn("review", "proposed")}</div>
    <label>Steps (one per line)</label><textarea id="c-steps">${esc(c.steps.join("\n"))}</textarea>
    <label>Expected result (one per line)</label><textarea id="c-expected">${esc(c.expected.join("\n"))}</textarea>
    <div class="row" style="margin-top:8px"><button class="btn save" id="c-save">Save changes</button><span id="c-saved" class="muted small"></span></div>
    <label>Result of manual run</label>
    <div class="row">${btn("result", "passed")}${btn("result", "failed")}${btn("result", "blocked")}${btn("result", "not run")}</div>
    <textarea id="c-notes" placeholder="Notes: what you saw, data used, environment…" style="min-height:60px;margin-top:8px">${esc(c.notes || "")}</textarea>
    <div class="row" style="margin-top:10px">
      <button class="btn ${c.result === "failed" ? "danger" : ""}" id="c-bug">🐞 Create bug from this test case</button>
      ${(c.bugs || []).map((b) => `<span class="pill bad">${b}</span>`).join("")}</div>
    ${(c.history || []).length ? `<div class="muted small" style="margin-top:6px">History: ${c.history.slice(-5).map((h) => `${h.result} (${h.at.slice(0, 16).replace("T", " ")})`).join(" · ")}</div>` : ""}
    <label>Automated tests that execute this path (measured)</label>
    <div>${c.automated_tests.length ? c.automated_tests.map((t) => `<span class="pill ok">${esc(t)}</span>`).join("") : '<span class="pill bad">none - only a manual test covers this</span>'}</div>
    <label>Why this test exists (evidence)</label>
    <div class="evidence">
      <div><b>API requests:</b> ${c.endpoints.map((e) => `<code>${esc(e)}</code>`).join(" ") || "none"}</div>
      ${c.story ? `<div style="margin-top:6px"><b>User story:</b> ${esc(c.evidence.story)}${c.value ? ` · value <b>${esc(c.value)}</b>` : ""}${c.priority ? ` · ${esc(c.priority)}` : ""}</div>
        <div style="margin-top:4px"><b>Acceptance criterion ${c.criterion}:</b> <i>${esc(c.evidence.criterion)}</i></div>
        <div style="margin-top:4px"><b>Journey:</b> ${esc(c.evidence.journey)}</div>
        ${(c.evidence.code || []).length ? `<div style="margin-top:4px"><b>Code:</b> ${c.evidence.code.slice(0, 8).map((x) => `<code>${esc(x)}</code>`).join(" ")}</div>` : ""}`
      : `<div style="margin-top:6px"><b>UI elements:</b><ul style="margin:4px 0 0 16px;padding:0">${(c.evidence.ui || []).slice(0, 8).map((u) => `<li><code>${esc(u)}</code></li>`).join("")}</ul></div>`}
    </div>`;
  document.querySelectorAll("#case-detail .btn[data-f]").forEach((b) => b.onclick = async () => {
    const upd = await send("/api/cases/" + id, { [b.dataset.f]: b.dataset.v, note: $("#c-notes").value, notes: $("#c-notes").value });
    Object.assign(c, upd); showCase(id);
  });
  $("#c-bug").onclick = async () => {
    await send("/api/cases/" + id, { notes: $("#c-notes").value });
    openBugForm(await api("/api/bugs/draft?case_id=" + id));
  };
  $("#c-save").onclick = async () => {
    const upd = await send("/api/cases/" + id, { title: $("#c-title").value, notes: $("#c-notes").value,
      steps: $("#c-steps").value.split("\n").map((x) => x.trim()).filter(Boolean),
      expected: $("#c-expected").value.split("\n").map((x) => x.trim()).filter(Boolean) });
    Object.assign(c, upd); $("#c-saved").textContent = "Saved"; renderCaseList();
  };
}

// ---------------------------------------------------------------- results
async function renderResults() {
  const r = await api("/api/results"), a = r.automated, m = r.manual, cov = r.coverage;
  const pct = (x, t) => (t ? Math.round((100 * x) / t) : 0);
  let html = `<h2>Results</h2><div class="cards">
    <div class="card"><h3>Automated tests</h3>${a ? `<div class="big ${a.failed ? "bad-t" : "ok-t"}">${a.passed}/${a.total}</div>
      <div class="muted">passed · ${a.files} files · runner: ${esc(a.runner)}</div>
      <div class="bar"><span style="width:${pct(a.passed, a.total)}%;background:#16a34a"></span><span style="width:${pct(a.failed, a.total)}%;background:#dc2626"></span></div>`
      : '<div class="muted">Not run yet. Run <code>graphqa test</code>.</div>'}</div>
    <div class="card"><h3>Code executed by tests</h3>${cov.measured ? `<div class="big">${pct(cov.covered, cov.functions)}%</div>
      <div class="muted">${cov.covered} of ${cov.functions} frontend functions run during tests</div>
      <div class="bar"><span style="width:${pct(cov.covered, cov.functions)}%;background:#3b5bdb"></span></div>` : '<div class="muted">Coverage not measured yet.</div>'}</div>
    <div class="card"><h3>Manual test cases</h3><div class="big">${m.passed + m.failed + m.blocked}/${m.total}</div>
      <div class="muted">run · <span class="ok-t">${m.passed} passed</span> · <span class="bad-t">${m.failed} failed</span> · ${m.blocked} blocked</div>
      <div class="bar"><span style="width:${pct(m.passed, m.total)}%;background:#16a34a"></span><span style="width:${pct(m.failed, m.total)}%;background:#dc2626"></span><span style="width:${pct(m.blocked, m.total)}%;background:#f59e0b"></span></div></div>
  </div>`;
  if (r.cases.length) html += `<h3>Manual runs</h3><table><thead><tr><th>Result</th><th>Test case</th><th>Screen</th><th>When</th><th>Note</th></tr></thead><tbody>${
    r.cases.map((c) => `<tr><td><span class="tag ${c.result}">${c.result}</span></td><td>${esc(c.title)}</td><td><code>${esc(c.screens[0])}</code></td>
      <td class="muted">${esc((c.last.at || "").slice(0, 16).replace("T", " "))}</td><td>${esc(c.last.note || "")}</td></tr>`).join("")}</tbody></table>`;
  if (a) {
    const byFile = {};
    a.tests.forEach((t) => (byFile[t.file] ||= []).push(t));
    html += `<h3>Automated tests by file</h3>` + Object.entries(byFile).map(([f, ts]) => {
      const bad = ts.filter((t) => t.status !== "passed").length;
      return `<details class="file"><summary><span class="${bad ? "bad-t" : "ok-t"}">${bad ? "✘" : "✔"}</span><code>${esc(f)}</code>
        <span class="muted">${ts.length - bad}/${ts.length} passed</span></summary><ul>${ts.map((t) =>
        `<li><span class="${t.status === "passed" ? "ok-t" : "bad-t"}">${t.status === "passed" ? "✔" : "✘"}</span> ${esc(t.name)}
        <span class="muted">${t.duration_ms} ms</span>${t.status !== "passed" ? ` <button class="btn danger small" data-tf="${esc(t.file)}" data-tn="${esc(t.name)}">🐞 Create bug</button>` : ""}
        ${t.message ? `<pre>${esc(t.message)}</pre>` : ""}</li>`).join("")}</ul></details>`;
    }).join("");
  }
  $("#results-body").innerHTML = html;
  document.querySelectorAll("[data-tf]").forEach((b) => b.onclick = async () =>
    openBugForm(await api(`/api/bugs/draft?test_file=${encodeURIComponent(b.dataset.tf)}&test_name=${encodeURIComponent(b.dataset.tn)}`)));
}

// ---------------------------------------------------------------- bugs
let BUGS = [], currentBug = null;
const post = (url, body, method = "POST") => fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail || r.statusText); return j; });
const SEV = ["critical", "major", "minor", "trivial"], STATUS = ["open", "in progress", "fixed", "verified", "won't fix"];
const lines = (sel) => $(sel).value.split("\n").map((x) => x.trim()).filter(Boolean);

function openBugForm(d) {
  $("#modal-box").innerHTML = `<h2>🐞 New bug</h2><div class="muted small">Pre-filled from ${d.case_id ? "test case " + d.case_id : d.test_failure ? "the failed automated test" : "the API contract check"} and the knowledge graph. Review, then save.</div>
    <label>Title</label><input type="text" id="n-title" value="${esc(d.title)}">
    <div class="grid2"><div><label>Severity</label><select id="n-sev">${SEV.map((s) => `<option ${s === d.severity ? "selected" : ""}>${s}</option>`).join("")}</select></div>
      <div><label>Environment</label><input type="text" id="n-env" placeholder="e.g. Chrome 131 · macOS · build 2.4.0 · staging" value="${esc(d.environment || "")}"></div></div>
    <label>Steps to reproduce (one per line)</label><textarea id="n-steps">${esc((d.steps || []).join("\n"))}</textarea>
    <div class="grid2"><div><label>Expected (one per line)</label><textarea id="n-exp">${esc((d.expected || []).join("\n"))}</textarea></div>
      <div><label>Actual result</label><textarea id="n-act" placeholder="What happened instead?">${esc(d.actual || "")}</textarea></div></div>
    <label>Evidence attached automatically</label>
    <div class="evidence small">${(d.screens || []).map((x) => `<code>${esc(x)}</code>`).join(" ")} ${(d.endpoints || []).map((x) => `<code>${esc(x)}</code>`).join(" ")}
      <div class="muted" style="margin-top:4px">${(d.code || []).length} code locations · ${(d.ui || []).length} UI elements · ${(d.automated_tests || []).length} automated tests</div></div>
    <div id="n-err" class="err"></div>
    <div class="row" style="justify-content:flex-end;margin-top:16px"><button class="btn" id="n-cancel">Cancel</button><button class="btn danger" id="n-save">Create bug</button></div>`;
  $("#modal").classList.remove("hidden");
  $("#n-cancel").onclick = () => $("#modal").classList.add("hidden");
  $("#n-save").onclick = async () => {
    if (!$("#n-act").value.trim()) { $("#n-err").textContent = "Describe the actual result: it is what makes a bug report useful."; return; }
    const bug = await post("/api/bugs", { ...d, title: $("#n-title").value, severity: $("#n-sev").value, environment: $("#n-env").value,
      steps: lines("#n-steps"), expected: lines("#n-exp"), actual: $("#n-act").value.trim() });
    $("#modal").classList.add("hidden");
    currentBug = bug.id; document.querySelector('.tab[data-tab="bugs"]').click();
  };
}

async function loadBugs() {
  BUGS = await api("/api/bugs");
  const open = BUGS.filter((b) => b.status === "open" || b.status === "in progress").length;
  $("#bug-count").textContent = open || "";
  const f = $("#b-status").value, list = BUGS.filter((b) => !f || b.status === f);
  $("#bug-items").innerHTML = list.map((b) => `<div class="case-item ${b.id === currentBug ? "sel" : ""}" data-id="${b.id}">
    <div class="t">${esc(b.title)}</div><span class="sev ${b.severity}">${b.severity}</span> <span class="tag">${b.status}</span>
    <span class="muted small">${b.id}</span>${b.external?.github ? ` <span class="tag auto">GitHub #${b.external.github.number}</span>` : ""}</div>`).join("")
    || '<div class="pad muted">No bugs yet.</div>';
  document.querySelectorAll("#bug-items .case-item").forEach((el) => el.onclick = () => { currentBug = el.dataset.id; loadBugs(); });
  if (currentBug && BUGS.find((b) => b.id === currentBug)) showBug(currentBug);
}
$("#b-status").addEventListener("input", loadBugs);

async function showBug(id) {
  const b = BUGS.find((x) => x.id === id), st = await api("/api/settings");
  const gh = b.external?.github;
  $("#bug-detail").innerHTML = `<div class="muted small">${b.id} · created ${b.created.slice(0, 16).replace("T", " ")}${b.case_id ? " · from " + b.case_id : ""}</div>
    <h2 style="margin:4px 0 10px">${esc(b.title)}</h2>
    <label>Status</label><div class="row">${STATUS.map((s) => `<button class="btn ${b.status === s ? "on approved" : ""}" data-st="${s}">${s}</button>`).join("")}</div>
    ${b.status === "fixed" && b.case_id ? '<div class="muted small" style="margin-top:6px">The linked test case was set back to <b>not run</b>: retest it, then mark this bug verified.</div>' : ""}
    <label>Severity</label><div class="row">${SEV.map((s) => `<button class="btn ${b.severity === s ? "on failed" : ""}" data-sev="${s}">${s}</button>`).join("")}</div>
    <label>Export</label><div class="row">
      <button class="btn" id="b-copy">Copy as Markdown</button><button class="btn" id="b-dl">Download .md</button>
      ${gh ? `<a class="btn" href="${esc(gh.url)}" target="_blank">Open GitHub issue #${gh.number} ↗</a>`
           : `<button class="btn save" id="b-gh" ${st.github_repo && st.github_token ? "" : "disabled title='Set the repository in Settings and start GraphQA with GITHUB_TOKEN'"}>Create GitHub issue${st.github_repo ? " in " + esc(st.github_repo) : ""}</button>`}
      <span id="b-msg" class="muted small"></span></div>
    <label>Report</label><div class="md">${esc(b.markdown)}</div>
    <label>History</label><div class="timeline">${b.history.map((h) => `${h.at.slice(0, 16).replace("T", " ")} → <b>${h.status}</b>${h.note ? " - " + esc(h.note) : ""}`).join("<br>")}</div>`;
  document.querySelectorAll("[data-st]").forEach((el) => el.onclick = async () => { await post("/api/bugs/" + id, { status: el.dataset.st }, "PATCH"); loadBugs(); });
  document.querySelectorAll("[data-sev]").forEach((el) => el.onclick = async () => { await post("/api/bugs/" + id, { severity: el.dataset.sev }, "PATCH"); loadBugs(); });
  $("#b-copy").onclick = async () => { await navigator.clipboard.writeText(`# ${b.title}\n\n${b.markdown}`).catch(() => {}); $("#b-msg").textContent = "Copied"; };
  $("#b-dl").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([`# ${b.title}\n\n${b.markdown}`], { type: "text/markdown" }));
    a.download = `${b.id}.md`; a.click(); };
  if ($("#b-gh")) $("#b-gh").onclick = async () => {
    $("#b-msg").textContent = "Creating issue…";
    try { await post(`/api/bugs/${id}/export/github`); loadBugs(); } catch (e) { $("#b-msg").textContent = e.message; }
  };
}

$("#b-settings").onclick = async () => {
  const st = await api("/api/settings");
  $("#modal-box").innerHTML = `<h2>Bug export settings</h2>
    <label>GitHub repository for issues (owner/name)</label><input type="text" id="s-repo" placeholder="your-org/your-app" value="${esc(st.github_repo)}">
    <p class="small ${st.github_token ? "ok-t" : "muted"}">${st.github_token ? "✔ GITHUB_TOKEN found." :
      "No token yet. Create a fine-grained token with <b>Issues: Read and write</b> on that repository, then start GraphQA with <code>GITHUB_TOKEN=… graphqa serve</code>. The token stays on your machine."}</p>
    <div class="row" style="justify-content:flex-end"><button class="btn" id="s-cancel">Cancel</button><button class="btn save" id="s-save">Save</button></div>`;
  $("#modal").classList.remove("hidden");
  $("#s-cancel").onclick = () => $("#modal").classList.add("hidden");
  $("#s-save").onclick = async () => { await post("/api/settings", { github_repo: $("#s-repo").value }, "PUT"); $("#modal").classList.add("hidden"); loadBugs(); };
};

// ---------------------------------------------------------------- user stories
let STORIES = [], curStory = null, draft = null, nextId = "US-1", checkTimer;
const LV = { error: "⛔", warning: "⚠️", tip: "💡" };

async function loadStories(selectId) {
  const r = await api("/api/stories");
  STORIES = r.items; nextId = r.next_id;
  $("#st-folder").innerHTML = `Saved as Markdown in <code>${esc(r.folder)}</code>`;
  if (selectId) curStory = selectId;
  renderStoryList();
  if (curStory && STORIES.find((x) => x.id === curStory)) openStory(curStory);
  else if (!draft && STORIES.length) openStory(STORIES[0].id);
}
function renderStoryList() {
  const f = $("#st-filter").value;
  const list = STORIES.filter((x) => !f || (f === "ready") === x.check.ready);
  $("#st-items").innerHTML = list.map((x) => `<div class="case-item ${x.id === curStory ? "sel" : ""}" data-id="${x.id}">
      <div class="t">${esc(x.title || "(untitled)")}</div><span class="muted small">${x.id}</span>
      <span class="rd ${x.check.ready ? "ok" : "no"}">${x.check.ready ? "ready" : "not ready"}</span>
      ${x.value ? `<span class="tag">${esc(x.value)} value</span>` : ""}${x.journeys.length ? `<span class="tag auto">${x.journeys.length} journey</span>` : ""}
      ${x.wireframes.length ? `<span class="tag">🖼 ${x.wireframes.length}</span>` : ""}
      ${x.tested && x.tested.cases ? `<span class="tag ${x.tested.failed ? "failed" : x.tested.passed === x.tested.cases ? "passed" : ""}">✓ ${x.tested.passed}/${x.tested.cases} passed</span>` : ""}
      ${x.ref ? `<span class="muted small">${esc(x.ref)}</span>` : ""}</div>`).join("") || '<div class="pad muted">No stories yet. Write one, or import your backlog (CSV / Excel).</div>';
  document.querySelectorAll("#st-items .case-item").forEach((el) => el.onclick = () => openStory(el.dataset.id));
}
$("#st-filter").addEventListener("input", renderStoryList);
$("#st-new").onclick = () => { curStory = null; renderStoryList();
  editStory({ id: "", title: "", role: "", goal: "", benefit: "", value: "", priority: "", status: "draft", criteria: ["Given , when , then "], wireframes: [], journeys: [], notes: "" }); };

// import a backlog export: preview first, then write
let impFile = null, impMap = null;
$("#st-import").onclick = () => $("#st-import-file").click();
$("#st-import-file").onchange = () => { impFile = $("#st-import-file").files[0]; impMap = null; if (impFile) previewImport(); $("#st-import-file").value = ""; };
async function sendImport(commit) {
  const fd = new FormData(); fd.append("file", impFile); fd.append("commit", commit ? "true" : "false");
  if (impMap) fd.append("mapping", JSON.stringify(impMap));
  const r = await fetch("/api/stories/import", { method: "POST", body: fd });
  const j = await r.json(); if (!r.ok) throw new Error(j.detail); return j;
}
async function previewImport() {
  const box = $("#imp-box"); $("#imp").hidden = false; box.innerHTML = '<p class="muted">Reading the file on this machine…</p>';
  let p;
  try { p = await sendImport(false); } catch (e) { box.innerHTML = `<p class="bad-t">${esc(e.message)}</p><button class="btn" id="imp-close">Close</button>`; $("#imp-close").onclick = () => $("#imp").hidden = true; return; }
  impMap = p.mapping;
  const LABEL = { ref: "ID / key", type: "Type", title: "Title", statement: "Description / story", role: "As a", goal: "I want", benefit: "So that",
    criteria: "Acceptance criteria", priority: "Priority", value: "Business value", estimate: "Story points", status: "State", notes: "Notes" };
  const opts = (f) => `<select data-map="${f}"><option value="">(none)</option>${p.headers.map((h) => `<option ${p.mapping[f] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`;
  const creates = p.items.filter((i) => i.action === "create").length, updates = p.items.length - creates;
  box.innerHTML = `<h3 style="margin:0 0 4px">Import ${esc(impFile.name)}</h3>
    <p class="muted small" style="margin:0">Read on this machine - nothing is uploaded anywhere. Check the columns, then import.</p>
    ${p.warnings.map((w) => `<div class="finding warning" style="margin-top:8px">${esc(w)}</div>`).join("")}
    <div class="mapgrid">${p.fields.map((f) => `<div><label class="small">${LABEL[f] || f}</label>${opts(f)}</div>`).join("")}</div>
    <p><b>${creates}</b> new · <b>${updates}</b> update${updates === 1 ? "" : "s"} (same ID - wireframes and confirmed journeys are kept) · <b>${p.skipped.length}</b> skipped</p>
    <table><thead><tr><th></th><th>ID</th><th>Title</th><th>Story</th><th>Criteria</th><th>Standards</th></tr></thead><tbody>${p.items.map((i) => `<tr>
      <td><span class="tag ${i.action === "create" ? "auto" : ""}">${i.action === "create" ? "new" : "update " + esc(i.id)}</span></td>
      <td>${esc(i.story.ref || "")}</td><td>${esc(i.story.title)}</td>
      <td class="small">${i.story.goal ? `As ${esc(i.story.role || "?")}, I want to ${esc(i.story.goal)}${i.story.benefit ? ", so that " + esc(i.story.benefit) : ""}` : `<span class="muted">${esc((i.story.statement || "").slice(0, 120))}</span>`}</td>
      <td>${i.story.criteria.length}</td><td><span class="rd ${i.check.ready ? "ok" : "no"}">${i.check.ready ? "ready" : "not ready"}</span> ${i.check.score}</td></tr>`).join("")}
      ${p.skipped.map((x) => `<tr class="muted"><td>skip</td><td colspan="5">row ${x.row}: ${esc(x.reason)}</td></tr>`).join("")}</tbody></table>
    <div class="row" style="margin-top:14px"><button class="btn save" id="imp-go" ${p.items.length ? "" : "disabled"}>Import ${p.items.length} stories</button>
      <button class="btn" id="imp-close">Cancel</button><span id="imp-msg" class="muted small"></span></div>`;
  box.querySelectorAll("[data-map]").forEach((s) => s.onchange = () => { impMap = { ...impMap, [s.dataset.map]: s.value }; if (!s.value) delete impMap[s.dataset.map]; previewImport(); });
  $("#imp-close").onclick = () => $("#imp").hidden = true;
  $("#imp-go").onclick = async () => {
    $("#imp-msg").textContent = "Importing…";
    try { const r = await sendImport(true); $("#imp").hidden = true; draft = null; curStory = null; await loadStories(r.ids[0]); }
    catch (e) { $("#imp-msg").textContent = e.message; }
  };
}

async function openStory(id) { curStory = id; renderStoryList(); editStory(await api("/api/stories/" + id)); }

function splitGWT(c) {
  const m = c.match(/^\s*given\s+(.*?),?\s+when\s+(.*?),?\s+then\s+(.*?)\.?\s*$/is);
  return m ? [m[1], m[2], m[3]] : null;
}
function editStory(st) {
  draft = JSON.parse(JSON.stringify(st)); AIRES = null;
  const sel = (id, opts, v) => `<select id="${id}"><option value="">-</option>${opts.map((o) => `<option ${o === v ? "selected" : ""}>${o}</option>`).join("")}</select>`;
  $("#st-editor").innerHTML = `<div class="st-form">
    <div class="muted small">${draft.id || "New story (" + nextId + ")"}${draft.file ? " · " + esc(draft.file) : ""}</div>
    <input type="text" id="f-title" placeholder="Title - the outcome in a few words" value="${esc(draft.title || "")}" style="font-size:17px;font-weight:600;margin:6px 0 12px">
    <div class="sentence">
      <b>As a</b><input type="text" id="f-role" list="roles" placeholder="who? e.g. receptionist" value="${esc(draft.role || "")}">
      <b>I want to</b><textarea id="f-goal" placeholder="what they want to achieve (not how)">${esc(draft.goal || "")}</textarea>
      <b>so that</b><textarea id="f-benefit" placeholder="the value: why it matters">${esc(draft.benefit || "")}</textarea>
    </div>
    <datalist id="roles">${[...new Set(STORIES.map((x) => x.role).filter(Boolean))].map((r) => `<option value="${esc(r)}">`).join("")}</datalist>
    <div class="grid4" style="margin-top:12px">
      <div><label>Business value</label>${sel("f-value", ["high", "medium", "low"], draft.value)}</div>
      <div><label>Priority</label>${sel("f-priority", ["must", "should", "could", "wont"], draft.priority)}</div>
      <div><label>Status</label>${sel("f-status", ["draft", "ready", "in progress", "done", "archived"], draft.status)}</div>
      <div><label>Estimate</label><input type="number" id="f-est" min="0" value="${draft.estimate ?? ""}"></div>
    </div>
    <label>Acceptance criteria</label>
    <div class="ac-head"><span></span><span>Given (situation)</span><span>When (action)</span><span>Then (visible result)</span><span></span></div>
    <div id="f-acs"></div>
    <button class="btn" id="f-addac">+ Criterion</button>
    <label>Wireframes</label>
    <div class="thumbs" id="f-thumbs"></div>
    <div class="drop" id="f-drop" style="margin-top:8px">Drop an image or PDF here, or click to choose ${draft.id ? "" : "(save the story first)"}
      <input type="file" id="f-file" accept=".png,.jpg,.jpeg,.gif,.webp,.pdf" hidden></div>
    <label>Notes</label><textarea id="f-notes" placeholder="Open questions, dependencies, links">${esc(draft.notes || "")}</textarea>
    <div class="row" style="margin:16px 0 30px"><button class="btn save" id="f-save">Save story</button><span id="f-msg" class="muted small"></span></div>
  </div>`;
  renderACs(); renderThumbs();
  ["f-title", "f-role", "f-goal", "f-benefit", "f-value", "f-priority", "f-status", "f-est", "f-notes"].forEach((i) => $("#" + i).addEventListener("input", liveCheck));
  $("#f-addac").onclick = () => { collect(); draft.criteria.push("Given , when , then "); renderACs(); };
  $("#f-save").onclick = saveStory;
  const drop = $("#f-drop"), input = $("#f-file");
  drop.onclick = () => draft.id && input.click();
  input.onchange = () => input.files[0] && uploadWire(input.files[0]);
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); e.dataTransfer.files[0] && uploadWire(e.dataTransfer.files[0]); };
  renderSide(st.check ? { check: st.check, suggestions: st.suggestions || [], understanding: st.understanding, gaps: st.gaps } : null); liveCheck();
}
function renderACs() {
  $("#f-acs").innerHTML = draft.criteria.map((c, i) => {
    const g = splitGWT(c);
    return g ? `<div class="ac" data-i="${i}"><span class="num">${i + 1}</span>${g.map((x, k) => `<textarea data-k="${k}">${esc(x)}</textarea>`).join("")}<button class="x" title="Remove">✕</button></div>`
      : `<div class="ac" data-i="${i}" data-free="1"><span class="num">${i + 1}</span><textarea style="grid-column:span 3" data-k="free">${esc(c)}</textarea><button class="x" title="Remove">✕</button></div>`;
  }).join("");
  document.querySelectorAll("#f-acs textarea").forEach((t) => t.addEventListener("input", liveCheck));
  document.querySelectorAll("#f-acs .x").forEach((b) => b.onclick = () => { collect(); draft.criteria.splice(+b.parentElement.dataset.i, 1); renderACs(); liveCheck(); });
}
function renderThumbs() {
  $("#f-thumbs").innerHTML = draft.wireframes.map((w) => `<a href="/api/wireframes/${encodeURIComponent(w)}" target="_blank" title="${esc(w)}">${
    w.toLowerCase().endsWith(".pdf") ? `<div style="padding-top:36px">📄 ${esc(w)}</div>` : `<img src="/api/wireframes/${encodeURIComponent(w)}" alt="${esc(w)}">`}</a>`).join("");
}
function collect() {
  const v = (i) => $("#" + i).value.trim();
  Object.assign(draft, { title: v("f-title"), role: v("f-role"), goal: v("f-goal"), benefit: v("f-benefit"), value: v("f-value"),
    priority: v("f-priority"), status: v("f-status") || "draft", notes: $("#f-notes").value, estimate: v("f-est") === "" ? null : +v("f-est") });
  draft.criteria = [...document.querySelectorAll("#f-acs .ac")].map((row) => {
    if (row.dataset.free) return row.querySelector("textarea").value.trim();
    const [g, w, t] = [...row.querySelectorAll("textarea")].map((x) => x.value.trim());
    return g || w || t ? `Given ${g}, when ${w}, then ${t}` : "";
  });
  return draft;
}
function liveCheck() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => renderSide(await post("/api/stories/check", collect())), 350);
}
function renderSide(r) {
  if (!r) { $("#st-side").innerHTML = ""; return; }
  const c = r.check;
  const confirmed = (draft.journeys || []).map((j) => `<div class="sugg">✔ <b>${esc((draft.journey_names || {})[j] || j)}</b> <span class="muted small">${j}</span></div>`).join("");
  $("#st-side").innerHTML = `<div class="verdict ${c.ready ? "ok" : "no"}"><div class="big">${c.ready ? "✔ Ready" : "Not ready yet"}</div>
      <div class="small">${c.score}/100 · ${c.errors} must-fix · ${c.warnings} warning${c.warnings === 1 ? "" : "s"}</div></div>
    <h4 style="margin:6px 0">Standards check</h4>
    ${c.findings.length ? c.findings.map((f) => `<div class="finding ${f.level}"><b>${LV[f.level]} ${esc(f.title)}</b>
      <div class="w">${esc(f.why)}</div><div class="f">→ ${esc(f.fix)}</div></div>`).join("") : '<p class="ok-t small">Meets every rule.</p>'}
    ${understood(r.understanding)}
    <h4 style="margin:16px 0 6px">Journeys in the code</h4>${confirmed}${gapsHtml(r.gaps)}
    ${(r.suggestions || []).filter((x) => !(draft.journeys || []).includes(x.flow)).map((x) => `<div class="sugg">
      <div><b>${esc(x.name)}</b> <span class="tag">${x.confidence}</span></div><div class="muted small">${x.reasons.map(esc).join(" · ")}</div>
      <button class="btn small" data-flow="${x.flow}" style="margin-top:6px">Confirm: this journey fulfils the story</button></div>`).join("")
      || (confirmed ? "" : '<p class="muted small">No journey in the code looks like this story yet: not built, or built differently.</p>')}`;
  if (draft.id) $("#st-side").insertAdjacentHTML("beforeend", `<h4 style="margin:16px 0 6px">Test cases</h4>
    <p class="small">${draft.tested && draft.tested.cases ? `${draft.tested.cases} test cases from the acceptance criteria · ${draft.tested.passed} passed · ${draft.tested.failed} failed`
      : "Test cases are made from the acceptance criteria when the story is saved."}</p>
    <button class="btn small" id="st-cases">Open them in Test cases</button>`);
  $("#st-cases") && ($("#st-cases").onclick = () => { $("#case-search").value = draft.id + " AC"; document.querySelector('[data-tab="cases"]').click(); });
  document.querySelectorAll("[data-flow]").forEach((b) => b.onclick = async () => {
    collect(); draft.journeys = [...new Set([...(draft.journeys || []), b.dataset.flow])]; await saveStory();
  });
  bindSuggestionButtons();
}
function understood(u) {
  if (!u || !u.intent || !u.intent.action && !u.scenarios.length) return "";
  const it = u.intent, ch = (x, c = "") => `<span class="chip ${c}">${esc(x)}</span>`;
  const sentence = `${u.actor ? ch(u.actor, "c") : "Someone"} wants to ${ch(it.action ? it.verb + " → " + it.action : it.verb || "?")}
    ${it.object ? "a " + ch(it.object) : ""}${it.context.length ? " for " + it.context.map((x) => ch(x)).join(", ") : ""}
    ${u.fields.length ? "<br>with " + u.fields.map((x) => ch(x, "f")).join(" ") : ""}
    ${u.benefit ? `<br><span class="muted">value:</span> ${esc(u.benefit)}` : ""}`;
  const scen = u.scenarios.map((x) => `<div class="scen"><span class="k ${x.kind}">AC${x.n} · ${x.kind === "happy" ? "main path" : "when something is wrong"}</span>
      ${x.rules.map((r) => `<div>📏 <b>${esc(r.text)}</b> <span class="muted">(${esc(r.field)}: ${esc(r.kind)})</span></div>`).join("")}
      ${x.rewrite ? `<div class="rw">Suggested Given / When / Then:<br><i>${esc(x.rewrite)}</i><br>
        <button class="btn small" data-rewrite="${x.n}" data-text="${esc(x.rewrite)}" style="margin-top:4px">Use this</button></div>` : ""}</div>`).join("");
  const qs = u.questions.map((q) => `<li>${esc(q.text)} <button class="btn small" data-q="${esc(q.text)}" title="Add to the notes">+ notes</button></li>`).join("");
  return `<h4 style="margin:16px 0 6px">What GraphQA understood <span class="engine">${esc(u.engine)} · on this machine</span></h4>
    <div class="u-sent">${sentence}</div>
    ${scen ? `<div style="margin-top:8px">${scen}</div>` : ""}
    ${qs ? `<h4 style="margin:12px 0 4px">Questions a tester would ask</h4><ul class="qlist" style="padding-left:18px;margin:0">${qs}</ul>` : ""}
    <div id="ai-box" style="margin-top:10px">${AIRES && AIRES.story === (draft.id || "new") ? aiHtml(AIRES.r)
      : AI && AI.available ? '<button class="btn small" id="ai-go">✨ Deeper reading with the local model</button>'
      : `<div class="muted small">Optional: a local model can suggest missing scenarios. ${esc(AI && AI.hint || "")}</div>`}</div>`;
}
let AI = null, AIRES = null;
api("/api/ai/status").then((x) => AI = x).catch(() => {});
async function aiRead() {
  const box = $("#ai-box"); box.innerHTML = '<span class="muted small">The local model is reading the story on this machine - this can take up to a minute…</span>';
  const r = await post("/api/stories/ai", collect());
  if (r.error) { box.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  AIRES = { story: draft.id || "new", r }; box.innerHTML = aiHtml(r); bindSuggestionButtons();
}
function aiHtml(r) {
  return `<h4 style="margin:12px 0 4px">Suggestions <span class="engine">${esc(r.engine)}</span></h4>
    ${r.rewrites.map((x) => `<div class="scen"><span class="k">AC${x.n} as Given / When / Then</span><div class="rw"><i>${esc(x.text)}</i><br>
      <button class="btn small" data-rewrite="${x.n}" data-text="${esc(x.text)}">Use this</button></div></div>`).join("")}
    ${r.missing.map((x) => `<div class="scen"><span class="k negative">Missing scenario</span><div><i>${esc(x.text)}</i></div><div class="muted">${esc(x.why)}</div>
      <button class="btn small" data-addac="${esc(x.text)}" style="margin-top:4px">+ Add as criterion</button></div>`).join("")}
    ${r.questions.length ? `<ul class="qlist" style="padding-left:18px;margin:4px 0">${r.questions.map((q) => `<li>${esc(q)} <button class="btn small" data-q="${esc(q)}">+ notes</button></li>`).join("")}</ul>` : ""}
    ${r.rewrites.length + r.missing.length + r.questions.length ? "" : '<p class="muted small">Nothing to add.</p>'}`;
}
function bindSuggestionButtons() {
  document.querySelectorAll("[data-rewrite]").forEach((b) => b.onclick = () => {
    collect(); draft.criteria[+b.dataset.rewrite - 1] = b.dataset.text; renderACs(); liveCheck();
  });
  document.querySelectorAll("[data-q]").forEach((b) => b.onclick = () => {
    const n = $("#f-notes"); n.value = (n.value.trim() ? n.value.trim() + "\n" : "") + "- Open question: " + b.dataset.q; b.disabled = true; liveCheck();
  });
  document.querySelectorAll("[data-addac]").forEach((b) => b.onclick = () => {
    collect(); draft.criteria.push(b.dataset.addac); renderACs(); b.disabled = true; liveCheck();
  });
  $("#ai-go") && ($("#ai-go").onclick = aiRead);
}
function gapsHtml(g) {
  const items = Object.entries(g || {}).flatMap(([fid, list]) => list.map((x) => `<li>${x.kind === "missing in code" ? "❗" : "❔"} ${esc(x.text)}</li>`));
  return items.length ? `<div class="small" style="margin:6px 0"><b>Story vs. code</b><ul class="gaplist" style="padding-left:18px;margin:4px 0">${items.join("")}</ul></div>` : "";
}
async function saveStory() {
  const body = collect();
  if (!body.title && !body.goal) { $("#f-msg").textContent = "Write at least a title or a goal."; return; }
  try {
    const saved = await post("/api/stories", body, "PUT");
    curStory = saved.id; draft = saved; $("#f-msg").textContent = "Saved ✔";
    await loadStories(saved.id);
  } catch (e) { $("#f-msg").textContent = e.message; }
}
async function uploadWire(file) {
  if (!draft.id) return;
  const fd = new FormData(); fd.append("file", file);
  const r = await fetch(`/api/stories/${draft.id}/wireframes`, { method: "POST", body: fd });
  const j = await r.json();
  if (!r.ok) { $("#f-msg").textContent = j.detail; return; }
  draft.wireframes = j.wireframes; renderThumbs(); liveCheck(); loadStories(draft.id);
}

// ---------------------------------------------------------------- journeys
let FLOWS = [], currentFlow = null;
async function loadFlows() {
  FLOWS = await api("/api/flows");
  let html = "", last = null;
  for (const f of FLOWS) {
    if (f.entities[0] !== last) { last = f.entities[0]; html += `<div class="group-head">${esc(last)}</div>`; }
    html += `<div class="case-item ${f.id === currentFlow ? "sel" : ""}" data-id="${f.id}"><div class="t">${esc(f.name)}</div>
      <span class="tag">${f.steps.length + 1} steps</span>${f.goal.requests.map((r) => `<span class="tag">${esc(r.split(" ")[0])}</span>`).join("")}
      ${f.tests.length ? `<span class="tag auto">tested ×${f.tests.length}</span>` : '<span class="tag failed">no test</span>'}
      ${(f.stories || []).map((x) => `<span class="tag">${esc(x.id)}</span>`).join("")}</div>`;
  }
  $("#flow-items").innerHTML = `<div class="pad small muted" style="padding:10px 12px">${FLOWS.length} journeys found in the code: each ends in an action that changes data.</div>` + html;
  document.querySelectorAll("#flow-items .case-item").forEach((el) => el.onclick = () => { currentFlow = el.dataset.id; loadFlows(); });
  if (!currentFlow && FLOWS.length) { currentFlow = FLOWS[0].id; return loadFlows(); }
  const f = FLOWS.find((x) => x.id === currentFlow); if (!f) return;
  const frames = f.steps.map((s, i) => `<div class="frame"><div class="n">STEP ${i + 1}</div><div class="scr">${esc(s.screen)}</div>
      <div class="act">${esc(s.do)}</div></div><div class="arrow">→</div>`).join("");
  const g = f.goal;
  $("#flow-detail").innerHTML = `<div class="muted small">${f.id} · ${esc(f.component || "")}</div><h2 style="margin:4px 0 12px">${esc(f.name)}</h2>
    <div class="strip">${frames}<div class="frame goal"><div class="n">STEP ${f.steps.length + 1} · GOAL</div><div class="scr">${esc(g.screen)}</div>
      <div class="act">${esc(g.do.split(" and submit")[0].startsWith("fill") ? "Fill the form, then submit" : g.do)}</div>
      ${g.fields.length ? `<div class="fieldlist">${g.fields.map((x) => `<span>${esc(x)}</span>`).join("")}</div>` : ""}
      <div class="sys"><b>System:</b> ${g.requests.map((r) => `<code>${esc(r)}</code>`).join(" ")}${g.then ? `<br>then shows <code>${esc(g.then)}</code>` : "<br>stays on the screen"}</div></div></div>
    <label>Automated tests that run this journey's code (measured)</label>
    <div>${f.tests.length ? f.tests.map((t) => `<span class="pill ok">${esc(t)}</span>`).join("") : '<span class="pill bad">none</span>'}</div>
    <label>Code on the journey (${f.code.length})</label><div class="evidence small">${f.code_view.slice(0, 12).map((c) => `<code>${esc(c)}</code>`).join(" ")}</div>
    <label>User stories this journey fulfils</label>
    <div>${(f.stories || []).length ? f.stories.map((x) => `<span class="pill ok">${esc(x.id)} ${esc(x.title || "")}${x.value ? " · " + esc(x.value) + " value" : ""}</span>`).join(" ")
      : '<span class="pill">none confirmed - behaviour no story describes (or the story is not linked yet)</span>'}</div>`;
}

// ---------------------------------------------------------------- blind spots
const WHY = {
  UNRESOLVED: "The URL is only known when the app runs (for example it comes from a variable or another service), so GraphQA cannot tell which endpoint this is.",
  NO_ENDPOINT: "None of the configured backends serves this path. It may be another service behind a gateway, a third party, or a real bug (the call would get HTTP 404).",
  WRONG_METHOD: "The backend has this path, but not for this HTTP method. This is very likely a real bug (the call would get HTTP 405).",
};
async function renderBlind() {
  const r = await api("/api/blindspots");
  const open = r.items.filter((x) => !x.fixed), fixed = r.items.filter((x) => x.fixed);
  $("#blind-count").textContent = open.length || "";
  const opt = (sug) => `<option value="">Link to endpoint…</option>` +
    (sug.length ? `<optgroup label="Suggested">${sug.map((e) => `<option>${esc(e)}</option>`).join("")}</optgroup>` : "") +
    `<optgroup label="All endpoints">${r.endpoints.map((e) => `<option>${esc(e)}</option>`).join("")}</optgroup>`;
  const card = (x) => `<div class="bs ${x.fixed ? "fixed" : ""}" data-file="${esc(x.file)}" data-line="${x.line}">
    <div class="row"><span class="st ${x.fixed ? "MANUAL" : x.status}">${x.fixed ? "fixed by you" : x.status.replace("_", " ")}</span>
      <b>${esc(x.method)}</b> <code>${esc(x.path_before_rewrite || x.path)}</code></div>
    <div class="loc" style="margin-top:6px">${esc(x.class || "")}.${esc(x.function)}() · ${esc(x.file)}:${x.line}</div>
    <div class="loc">${esc(x.url_expr)}</div>
    ${x.fixed ? `<div class="why">${x.status === "EXTERNAL" ? "Marked as handled by another service." : "Linked to <code>" + esc(x.endpoint) + "</code>."}</div>
        <button class="btn" data-act="undo">Undo</button>`
      : `<div class="why">${WHY[x.status]}${x.backend_methods ? " Backend accepts: <b>" + x.backend_methods.join(", ") + "</b>." : ""}</div>
        <div class="row"><select>${opt(x.suggestions)}</select><button class="btn save" data-act="link">Link</button>
        <button class="btn" data-act="external">Another service</button>
        ${x.status !== "UNRESOLVED" ? '<button class="btn danger" data-act="bug">🐞 It\'s a bug</button>' : ""}</div>`}
  </div>`;
  $("#blind-body").innerHTML = `<h2>Blind spots</h2>
    <div class="note">Calls GraphQA could not match to a backend endpoint on its own. Your answer is saved in
      <code>${esc(r.config || "graphqa.yml")}</code> (<code>links:</code>) and applied right away and on every future analysis.</div>
    ${r.config ? "" : '<div class="note" style="background:#fef2f2;border-color:#fecaca;color:#991b1b">Started without a graphqa.yml: fixes cannot be saved. Use <code>graphqa init</code> then <code>graphqa run</code>.</div>'}
    ${open.length ? open.map(card).join("") : '<p class="ok-t">✔ Nothing left: every frontend call is matched or explained.</p>'}
    ${fixed.length ? `<h3>Fixed by you (${fixed.length})</h3>` + fixed.map(card).join("") : ""}`;
  document.querySelectorAll(".bs [data-act]").forEach((b) => b.onclick = async () => {
    const box = b.closest(".bs"), file = box.dataset.file, line = +box.dataset.line, act = b.dataset.act;
    if (act === "bug") return openBugForm(await api(`/api/bugs/draft-call?file=${encodeURIComponent(file)}&line=${line}`));
    const endpoint = act === "link" ? box.querySelector("select").value : act === "external" ? "EXTERNAL" : null;
    if (act === "link" && !endpoint) return;
    b.disabled = true;
    try { await post("/api/links", { file, line, endpoint }, "PUT"); } catch (e) { alert(e.message); }
    contractDone = false; renderBlind();
  });
}

api("/api/blindspots").then((r) => { const n = r.items.filter((x) => !x.fixed).length; $("#blind-count").textContent = n || ""; });
api("/api/bugs").then((b) => { const n = b.filter((x) => x.status === "open" || x.status === "in progress").length; $("#bug-count").textContent = n || ""; });
init();

api("/api/version").then((v) => { $("#app-version").textContent = "v" + v.version; }).catch(() => {});
