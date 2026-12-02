// Kanjoos front-end: plain JavaScript, no framework.
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n).toLocaleString("en-IN");

const INFO = {
  trim: { name: "Trim", how: "Rule-based · no AI · deterministic" },
  rewrite: { name: "Rewrite", how: "One LLM call · told to keep every constraint" },
  anchor: { name: "Anchor", how: "Trim → prune → LLM polish with checklist → repair" },
};

let examples = [];
let maxChars = 8000;
let last = null;           // last /api/reduce response
let lastPrompt = "";

async function api(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  let data = {};
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new Error(data.error || data.detail?.[0]?.msg || `Request failed (HTTP ${res.status}).`);
  return data;
}

function setStatus(html, cls = "") { $("#status").innerHTML = html ? `<div class="${cls}">${html}</div>` : ""; }

function updateCount() {
  const n = $("#prompt").value.length;
  $("#charcount").textContent = `${fmt(n)} / ${fmt(maxChars)} chars`;
  $("#charcount").style.color = n > maxChars ? "var(--red)" : "";
  $("#tokhint").textContent = n ? `≈ ${fmt(Math.round(n / 4))} tokens (rough: 4 chars ≈ 1 token; exact count after reducing)` : "";
}

async function loadExamples() {
  const data = await api("/api/examples");
  examples = data.examples; maxChars = data.max_chars;
  $("#examples").innerHTML = examples.map((e) => `<button class="chip" data-id="${e.id}" aria-pressed="false">${esc(e.title)}</button>`).join("");
  $("#examples").addEventListener("click", (ev) => {
    const b = ev.target.closest(".chip"); if (!b) return;
    const ex = examples.find((e) => e.id === b.dataset.id);
    $("#prompt").value = ex.prompt; $("#sample").value = ex.sample_input || "";
    if (ex.sample_input) $(".sample").open = true;
    document.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", c === b));
    updateCount();
  });
}

async function reduce() {
  const prompt = $("#prompt").value;
  const strategies = [...document.querySelectorAll(".strat input:checked")].map((i) => i.value);
  if (!strategies.length) return setStatus("Pick at least one strategy.", "err");
  if (prompt.trim().length < 40) return setStatus("Paste a longer prompt (at least 40 characters), or pick an example.", "err");
  $("#go").disabled = true;
  setStatus(strategies.some((s) => s !== "trim") ? "Counting every token… (LLM strategies take ~5–15 s)" : "Trimming…", "loading");
  try {
    last = await api("/api/reduce", { prompt, strategies, llm_check: $("#llmcheck").checked });
    lastPrompt = prompt;
    setStatus("");
    render();
    $("#out").hidden = false;
    $("#ck-h").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    setStatus(esc(e.message), "err");
  } finally { $("#go").disabled = false; }
}

function money(tokensSaved) {
  const price = parseFloat($("#price").value) || 0, calls = parseFloat($("#calls").value) || 0;
  return (tokensSaved * calls * 30 / 1e6) * price;
}

function render() {
  const { checklist, results, original_tokens } = last;
  // 02: checklist
  $("#ck-count").textContent = `${checklist.length} items`;
  $("#checklist").innerHTML = checklist.length
    ? checklist.map((c) => `<span class="tag t-${c.type}" title="${esc(c.text)}"><span class="tl">${c.type}</span>${esc(c.text)}</span>`).join("")
    : `<span class="muted">No hard constraints found in this prompt.</span>`;

  // 03: ledger
  const ok = results.filter((r) => !r.error);
  const faithful = ok.filter((r) => r.faithfulness.passed === r.faithfulness.total);
  const pick = faithful.sort((a, b) => b.saved_tokens - a.saved_tokens)[0];
  const rows = ok.map((r) => {
    const f = r.faithfulness, rep = r.details?.repaired;
    const be = r.llm_tokens === 0 ? "free" : r.saved_tokens > 0 ? `${fmt(Math.ceil(r.llm_tokens / r.saved_tokens))} calls` : "never";
    return `<tr><td class="name">${INFO[r.strategy].name}${r === pick ? '<span class="stamp">KANJOOS PICK</span>' : ""}</td>
      <td>${fmt(r.tokens)}</td><td>${r.saved_pct}%</td>
      <td><span class="badge ${f.passed === f.total ? "pass" : "fail"}">${f.passed}/${f.total}</span>${rep ? ` <small class="muted">(${rep} repaired)</small>` : ""}</td>
      <td>${fmt(r.llm_tokens)}</td><td>${be}</td><td>$${money(r.saved_tokens).toFixed(2)}</td></tr>`;
  }).join("");
  $("#ledger").innerHTML = `<thead><tr><th>Strategy</th><th>Tokens</th><th>Saved</th><th>Kept</th><th>Tokens spent reducing</th><th>Pays back after</th><th>Saved / month</th></tr></thead>
    <tbody><tr class="orig"><td class="name">Original</td><td>${fmt(original_tokens)}</td><td>–</td><td>–</td><td>–</td><td>–</td><td>–</td></tr>${rows}</tbody>`;
  $("#ledger-note").textContent = `"Pays back after" = tokens spent by the LLM to reduce (and check) ÷ tokens saved per call. "Saved / month" = tokens saved × ${$("#calls").value} calls/day × 30 days at $${$("#price").value} per 1M input tokens. Kanjoos pick = biggest saving among results that kept every checklist item.`;

  // cards
  $("#cards").innerHTML = results.map(card).join("");
  $("#testsheet").hidden = true;
}

function card(r, idx) {
  const info = INFO[r.strategy];
  if (r.error) return `<article class="card"><header><h3>${info.name}</h3><p class="how">${info.how}</p></header><div class="cerr err">${esc(r.error)}</div></article>`;
  const f = r.faithfulness;
  return `<article class="card" data-i="${idx}">
    <header><h3>${info.name} <span class="badge ${f.passed === f.total ? "pass" : "fail"}">${f.passed}/${f.total} kept</span></h3><p class="how">${info.how}</p></header>
    <div class="stats">
      <div class="stat"><b>${fmt(r.tokens)}</b><span>tokens</span></div>
      <div class="stat"><b>−${r.saved_pct}%</b><span>${fmt(r.saved_tokens)} saved</span></div>
      <div class="stat"><b>${(r.ms_reduce / 1000).toFixed(1)}s</b><span>time</span></div>
    </div>
    <div class="bar" title="share of the original prompt that remains"><i style="width:${Math.max(0, 100 - r.saved_pct)}%"></i></div>
    <div class="tabs" role="tablist">
      ${["Diff", "Clean", "Checklist", "Details"].map((t, i) => `<button role="tab" data-tab="${t}" aria-selected="${i === 0}">${t}</button>`).join("")}
    </div>
    <div class="panel">${panel(r, "Diff")}</div>
    <footer><button class="btn ghost" data-act="copy">Copy reduced prompt</button><button class="btn ghost" data-act="test">Test outputs</button></footer>
  </article>`;
}

function panel(r, tab) {
  if (tab === "Diff") return `<div class="diff">${r.diff.map((d) => d.op === "eq" ? esc(d.text) : `<${d.op}>${esc(d.text)}</${d.op}>`).join("")}</div>`;
  if (tab === "Clean") return `<div class="clean">${esc(r.text)}</div>`;
  if (tab === "Checklist") {
    const order = { fail: 0, partial: 1, pass: 2 };
    const rows = [...r.checklist].sort((a, b) => order[a.status] - order[b.status]).map((c) => `
      <div class="ck-row"><span class="badge ${c.status}">${c.status.toUpperCase()}</span>
        <span><span class="tl t-${c.type}" style="font:600 10px var(--mono)">${c.type}</span> ${esc(c.text)}</span>
        <span class="how-ck">${esc(c.method)}${c.type === "RULE" && c.method === "lexical" ? ` ${Math.round(c.score * 100)}%` : ""}</span>
        ${c.note || (c.evidence && c.type === "RULE") ? `<span class="ev">${c.note ? esc(c.note) + " · " : ""}${c.evidence ? "“" + esc(c.evidence) + "”" : ""}</span>` : ""}
      </div>`).join("");
    return (r.judge_error ? `<p class="err">LLM second opinion skipped: ${esc(r.judge_error)}</p>` : "") + rows;
  }
  const d = r.details || {};
  let h = "";
  if (d.rules_fired && Object.keys(d.rules_fired).length) h += `<p><b>Trim rules that fired</b></p><p>${Object.entries(d.rules_fired).map(([k, v]) => `<span class="tag">${esc(k)} × ${v}</span>`).join(" ")}</p>`;
  if (d.dropped_sentences) h += `<p><b>Sentences dropped by the pruner</b> (importance = novelty × density, cut-off 0.30)</p>` +
    (d.dropped_sentences.length ? d.dropped_sentences.map((x) => `<p class="diff"><del>${esc(x.sentence)}</del> <small class="muted">${x.importance}</small></p>`).join("") : `<p class="muted">None: every sentence held a constraint or new information.</p>`);
  if (d.pre_trim_tokens) h += `<p>Tokens after trim + prune, before the LLM polish: <b>${fmt(d.pre_trim_tokens)}</b></p>`;
  if (d.repaired) h += `<p>The repair step appended <b>${d.repaired}</b> lost item(s) back (see the "Also keep" line).</p>`;
  if (d.model) h += `<p>Model: <code>${esc(d.model)}</code> · LLM tokens used (reduce + check): ${fmt(r.llm_tokens)}</p>`;
  return h || `<p class="muted">No extra details.</p>`;
}

$("#cards").addEventListener("click", async (ev) => {
  const cardEl = ev.target.closest(".card"); if (!cardEl) return;
  const r = last.results[+cardEl.dataset.i];
  const tab = ev.target.closest("[data-tab]");
  if (tab) {
    cardEl.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", b === tab));
    $(".panel", cardEl).innerHTML = panel(r, tab.dataset.tab);
    return;
  }
  const act = ev.target.closest("[data-act]")?.dataset.act;
  if (act === "copy") {
    try { await navigator.clipboard.writeText(r.text); ev.target.textContent = "Copied ✓"; } catch { ev.target.textContent = "Copy failed"; }
    setTimeout(() => (ev.target.textContent = "Copy reduced prompt"), 1500);
  }
  if (act === "test") runTest(r);
});

async function runTest(r) {
  const sheet = $("#testsheet");
  sheet.hidden = false;
  $("#t-which").textContent = `original vs ${INFO[r.strategy].name}`;
  $("#test").innerHTML = `<p class="loading">Running both prompts through the model, then asking a judge to compare the answers (≈10–20 s)</p>`;
  sheet.scrollIntoView({ behavior: "smooth", block: "start" });
  try {
    const t = await api("/api/test", { original: lastPrompt, reduced: r.text, sample_input: $("#sample").value });
    const cls = t.score >= 8 ? "pass" : t.score >= 5 ? "partial" : "fail";
    $("#test").innerHTML = `
      <div class="dial"><div class="score">${esc(t.score)}<small>/10</small></div>
        <div><span class="badge ${cls}">${esc((t.verdict || "").toUpperCase())}</span>
        <p class="fine">Judge saw the two answers in ${t.shown_swapped ? "swapped" : "normal"} order (randomised to avoid position bias). Better answer: ${esc(t.better)}.</p></div></div>
      ${t.differences?.length ? `<ul>${t.differences.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
      <div class="outs"><div><b>Answer from original prompt</b><pre>${esc(t.original_output)}</pre></div>
      <div><b>Answer from ${INFO[r.strategy].name} prompt</b><pre>${esc(t.reduced_output)}</pre></div></div>
      <p class="fine">LLM tokens used by this test: ${fmt(t.llm_tokens)}.</p>`;
  } catch (e) {
    $("#test").innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
}

$("#go").addEventListener("click", reduce);
$("#prompt").addEventListener("input", updateCount);
["#price", "#calls"].forEach((s) => $(s).addEventListener("input", () => last && render()));
loadExamples().then(() => document.querySelector(".chip")?.click()).catch((e) => setStatus(esc(e.message), "err"));
updateCount();
