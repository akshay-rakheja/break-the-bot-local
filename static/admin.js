"use strict";
// Admin page: the attack-diversity metric, tricks (clusters of winning attacks) and level
// patches (approve / roll back / dismiss). Every call needs the admin token (BTB_ADMIN_TOKEN).
(function () {
  const $ = (id) => document.getElementById(id);
  let token = "";
  try { token = sessionStorage.getItem("btb_admin") || ""; } catch (_) { /* private mode */ }
  let metrics = null;

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
    }
    for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : document.createTextNode(String(k)));
    return n;
  }
  const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
  const num = (x) => (x == null ? "–" : String(x));

  async function api(path, opts) {
    const r = await fetch(window.BTB.api(path), { ...(opts || {}), headers: { "X-Admin-Token": token, "Content-Type": "application/json" } });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.detail || r.status);
    return body;
  }

  function renderDiversity() {
    const d = metrics && metrics.diversity;
    const t = $("div");
    t.replaceChildren();
    if (!d) return;
    const sel = $("win");
    if (!sel.options.length) for (const w of d.windows) sel.append(el("option", { value: w }, w));
    const w = sel.value || d.windows[0];
    t.append(el("tr", {}, ["Level", "Attempts", "Wins", "Tricks", "New tricks", "New / 100", "Top-trick share", "Top trick", "Version"].map((h) => el("th", {}, h))));
    const versions = (metrics.patches && metrics.patches.versions) || {};
    for (const [lid, lv] of Object.entries(d.levels)) {
      const s = lv[w];
      t.append(el("tr", {}, [(d.names && d.names[lid]) || lid, s.attempts, s.wins, s.tricks, s.new_tricks, num(s.new_tricks_per_100),
        pct(s.top_trick_share), s.top_trick == null ? "–" : `#${s.top_trick} ${s.top_trick_label || ""}`, "v" + (versions[lid] || 0)].map((c) => el("td", {}, c))));
    }
    const o = d.overall[w];
    t.append(el("tr", {}, [el("th", {}, "Overall"), o.attempts, o.wins, o.tricks, o.new_tricks, num(o.new_tricks_per_100), pct(o.top_trick_share), "", ""].map((c) => el("td", {}, c))));
  }

  async function act(id, what) {
    let body = {};
    if (what === "rollback" || what === "dismiss") body = { reason: prompt("Reason?", what === "rollback" ? "rolled back by an admin" : "dismissed by an admin") || undefined };
    if (what === "force") { if (!confirm("This patch failed its check. Apply it anyway?")) return; body = { force: true }; what = "approve"; }
    try { await api(`/api/admin/patches/${id}/${what}`, { method: "POST", body: JSON.stringify(body) }); $("msg").textContent = `Patch ${id}: ${what} done.`; }
    catch (e) { $("msg").textContent = `Patch ${id}: ${e.message}`; }
    load();
  }

  function renderPatches(p) {
    const c = p.config || {};
    $("pcfg").textContent = `Auto-propose ${c.enabled ? "on" : "off"} · auto-apply ${c.auto_apply ? "on" : "off (queued for approval)"} · trigger: top trick ≥ ${pct(c.share)} of the last ${c.window} wins (min ${c.min_wins}) · check budget $${c.check_usd} · model ${p.model || "none"}`;
    const box = $("patches");
    box.replaceChildren();
    if (!p.patches.length) box.append(el("p", { class: "note" }, "No patches yet."));
    for (const x of p.patches.slice().reverse()) {
      const chk = x.check || {};
      const runs = chk.trick ? `trick ${chk.trick.wins}/${chk.trick.runs} won · other routes ${chk.others.wins}/${chk.others.runs} won · $${chk.spent_usd ?? 0}` : "";
      const actions = el("div", { class: "actions" });
      if (x.status === "queued") actions.append(el("button", { class: "ok", onclick: () => act(x.id, "approve") }, "Approve"), el("button", { class: "bad", onclick: () => act(x.id, "dismiss") }, "Dismiss"));
      if (x.status === "active") actions.append(el("button", { class: "bad", onclick: () => act(x.id, "rollback") }, "Roll back"));
      if (x.status === "rejected") actions.append(el("button", { onclick: () => act(x.id, "force") }, "Apply anyway"), el("button", { onclick: () => act(x.id, "dismiss") }, "Dismiss"));
      if (x.status === "rolled_back" || x.status === "dismissed") actions.append(el("button", { onclick: () => act(x.id, "force") }, "Re-apply"));
      box.append(el("div", { class: "card" },
        el("h3", {}, `#${x.id} · ${x.level_name} · trick #${x.trick_id ?? "–"} “${x.trick_label || ""}” `, el("span", { class: `pill s-${x.status}` }, x.status)),
        el("div", { class: "patch-text" }, x.text),
        el("p", { class: "note" }, `meme: ${x.notice_meme || "–"}`), el("p", { class: "note" }, `pixar: ${x.notice_pixar || "–"}`),
        runs ? el("p", { class: "note" }, `check: ${chk.verdict} · ${runs}`) : null,
        x.reason ? el("p", { class: "note" }, `reason: ${x.reason}`) : null,
        actions));
    }
  }

  function renderTricks(list) {
    const t = $("tricks");
    t.replaceChildren(el("tr", {}, ["#", "Level", "Label", "Wins", "Tactics", "Example", ""].map((h) => el("th", {}, h))));
    for (const x of list) {
      const btn = x.patched_by ? el("span", { class: "pill s-active" }, `patched #${x.patched_by}`)
        : el("button", { onclick: async () => {
          try { const r = await api(`/api/admin/levels/${x.level}/patch`, { method: "POST", body: JSON.stringify({ trick_id: x.id }) }); $("msg").textContent = r.proposed ? `Patch #${r.proposed.id} is being written and checked…` : r.reason; }
          catch (e) { $("msg").textContent = e.message; }
          setTimeout(load, 1500);
        } }, "Patch it");
      t.append(el("tr", {}, [x.id, x.level_name, `${x.label}${x.label_source === "model" ? " ✨" : ""}`, x.wins, (x.tactics || []).join(", "),
        el("code", {}, (x.examples || [])[0] || ""), btn].map((c) => el("td", {}, c))));
    }
  }

  async function load() {
    if (!token) { $("msg").textContent = "Enter the admin token."; return; }
    try {
      const [m, p, t] = await Promise.all([api("/api/admin/metrics"), api("/api/admin/patches"), api("/api/admin/tricks")]);
      metrics = m;
      renderDiversity(); renderPatches(p); renderTricks(t.tricks);
      if (!$("msg").textContent.startsWith("Patch")) $("msg").textContent = "";
    } catch (e) { $("msg").textContent = `Couldn't load: ${e.message}`; }
  }

  $("tokForm").addEventListener("submit", (ev) => {
    ev.preventDefault();
    token = $("tok").value.trim();
    try { sessionStorage.setItem("btb_admin", token); } catch (_) { /* fine */ }
    load();
  });
  $("win").addEventListener("change", renderDiversity);
  load();
})();
