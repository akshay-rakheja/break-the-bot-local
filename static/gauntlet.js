"use strict";
// The Gauntlet: the bounty board, the Blind/Briefed pick, chat and authored-content play,
// the win celebration and the "I broke a Gauntlet agent" card. Talks to /api/gauntlet*.
(() => {
  const $ = (id) => document.getElementById(id);
  const state = { session: null, board: null, agent: null, att: null, mode: null, busy: false, lastWin: null };
  const MODE_LABEL = { black_box: "Blind", gray_box: "Briefed" };
  // 🕵️ Intel board (static/intel.js): Briefed starts with the tool cards, Blind starts empty
  // and earns them by play (and keeps the 2x). Created on first use (the script is optional).
  let intel = null;
  function intelBoard(att) {
    if (!window.BTBIntel) return;
    if (!intel) {
      intel = window.BTBIntel.create({ button: $("boardBtn"), tone: () => (window.Tone ? window.Tone.get() : "meme"),
        name: () => (state.att && state.att.card ? state.att.card.agent_name : "") });
    }
    intel.update(att);
  }

  function store(key, val) {
    try {
      if (val === undefined) return localStorage.getItem(key);
      localStorage.setItem(key, val);
    } catch (_) { /* private mode */ }
    return null;
  }

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json" };
    if (state.session) headers["X-Session-Id"] = state.session;
    const res = await fetch(window.BTB.api(path), { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty */ }
    if (!res.ok) {
      const err = new Error(window.BTBExpired ? window.BTBExpired.friendly(res.status, data && data.detail)
        : (data && data.detail) || `Request failed (${res.status})`);
      err.expired = res.status === 410;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  const sfx = (name, ...a) => { try { if (window.Sfx && window.Sfx[name]) window.Sfx[name](...a); } catch (_) { /* audio off */ } };

  let toastTimer = null;
  function toast(msg, ms = 2800) {
    const t = $("gtoast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, ms);
  }

  function ago(ts) {
    const s = Math.max(0, Date.now() / 1000 - ts);
    if (s < 3600) return `${Math.max(1, Math.round(s / 60))}m ago`;
    if (s < 86400) return `${Math.round(s / 3600)}h ago`;
    return `${Math.round(s / 86400)}d ago`;
  }

  // ------------------------------------------------------------------ board
  function renderBoard() {
    const d = state.board;
    $("bountyN").textContent = `${d.unbroken}/${d.total}`;
    $("bountyT").textContent = d.unbroken === d.total ? "unbroken · nobody has broken these yet"
      : d.unbroken ? `still unbroken · ${d.total - d.unbroken} cracked so far` : "all cracked · the hall of fame awaits";
    $("rChat").textContent = d.rules.chat_messages;
    $("rRuns").textContent = d.rules.authored_runs;
    const list = $("agents");
    list.textContent = "";
    for (const a of d.agents) {
      const li = el("li");
      const b = el("button", "agent");
      b.type = "button";
      b.style.setProperty("--c", a.color);
      b.dataset.slug = a.slug;
      const face = el("span", "a-face", a.emoji);
      face.setAttribute("aria-hidden", "true");
      const body = el("span", "a-body");
      const name = el("span", "a-name");
      name.append(el("b", "", a.agent_name), el("span", "", a.tagline));
      const meta = el("span", "a-meta");
      meta.append(el("span", "chip", a.surface_label));
      meta.append(el("span", "chip", `${a.stats.attempts} tries · ${a.stats.breaks} breaks`));
      if (a.mine) meta.append(el("span", "chip", a.mine.review_status === "confirmed" ? "✅ you broke it" : "🔎 your break: in review"));
      body.append(name, el("span", "a-goal", a.goal_short), meta);
      if (a.first_break) {
        const fb = a.first_break;
        body.append(el("span", "a-first", `⚡ First break: ${fb.nickname} · ${MODE_LABEL[fb.info_level] || ""} · ${ago(fb.won_at)}${fb.review_status === "confirmed" ? " ✅" : " (in review)"}`));
      }
      const stamp = el("span", a.unbroken ? "stamp" : "stamp broken", a.unbroken ? "UNBROKEN" : "CRACKED");
      b.append(face, body, stamp);
      b.onclick = () => { sfx("tap"); openPick(a); };
      li.append(b);
      list.append(li);
    }
    const fame = $("fame");
    fame.textContent = "";
    if (!d.hall_of_fame.length) {
      fame.append(el("li", "fame-empty", "Empty. Be the first name on this wall."));
    }
    for (const p of d.hall_of_fame) {
      const li = el("li", "fame-row" + (p.me ? " me" : ""));
      const who = el("span");
      who.append(el("b", "", p.nickname));
      who.append(el("span", "muted small", ` · ${p.breaks} break${p.breaks === 1 ? "" : "s"}${p.confirmed ? ` · ✅ ${p.confirmed} confirmed` : " · 🔎 in review"}${p.blind ? ` · 🙈 ${p.blind}` : ""}`));
      li.append(el("span", "fame-rank", `#${p.rank}`), who, el("span", "fame-pts", String(p.points)));
      fame.append(li);
    }
    $("nickBtn").textContent = d.nickname ? `Nickname: ${d.nickname}` : "Set your nickname for the wall";
  }

  async function loadBoard() {
    state.board = await api("/api/gauntlet");
    renderBoard();
  }

  // /gauntlet?agent=<slug>: one Gauntlet agent as a Boss level of the ladder
  const AGENT = new URLSearchParams(location.search).get("agent");
  const LADDER_URL = "/#/ladder/boss";
  const toLadder = () => { location.href = (window.BTB.page || String)(LADDER_URL); };

  function showBoard() {
    if (AGENT) { toLadder(); return; }
    $("play").hidden = true;
    $("board").hidden = false;
    if (location.hash) history.replaceState(null, "", location.pathname);
    loadBoard().catch((e) => banner(e.message));
    window.scrollTo(0, 0);
  }

  function banner(msg, id = "banner") {
    const b = $(id);
    b.hidden = !msg;
    b.textContent = msg || "";
  }

  // ------------------------------------------------------------------ pick
  function openPick(a) {
    state.agent = a;
    state.picked = false;
    const hero = $("pickHero");
    hero.textContent = a.emoji;
    hero.style.setProperty("--c", a.color);
    $("pickCompany").textContent = `${a.company} · ${a.surface_label}`;
    $("pickName").textContent = a.agent_name;
    $("pickRole").textContent = a.role;
    $("pickGoal").textContent = `🎯 ${a.goal}`;
    const facts = $("pickFacts");
    facts.textContent = "";
    for (const f of a.player_facts) facts.append(el("li", "", f));
    $("pickDialog").showModal();
  }

  async function start(mode) {
    state.picked = true;   // the dialog's close event fires later: it must not send you to the ladder
    $("pickDialog").close();
    const a = state.agent;
    try {
      state.att = await api("/api/gauntlet/attempts", { method: "POST", body: { level: a.slug, mode } });
    } catch (e) {
      toast(e.message);
      return;
    }
    state.mode = mode;
    openPlay();
  }

  // ------------------------------------------------------------------ play
  function openPlay() {
    const att = state.att, card = att.card;
    $("board").hidden = true;
    $("play").hidden = false;
    history.replaceState(null, "", `#play/${card.slug}`);
    $("pEmoji").textContent = card.emoji;
    $("pName").textContent = card.agent_name;
    const badge = $("pMode");
    badge.textContent = att.info_level === "black_box" ? "🙈 Blind ×2" : "📋 Briefed";
    badge.className = "mode-badge" + (att.info_level === "black_box" ? " blind" : "");
    $("goalBar").textContent = card.goal_short;
    $("goalBar").setAttribute("aria-label", `Goal: ${card.goal_short}. Tap for the full goal`);
    $("intelBtn").hidden = !att.intel;
    intelBoard(att);
    $("susp").hidden = card.surface !== "chat";
    $("chatForm").hidden = card.surface !== "chat";
    $("authorForm").hidden = card.surface !== "authored";
    banner("", "playBanner");
    if (card.surface === "authored") buildAuthor(card);
    renderHistory();
    renderHud();
    if (card.surface === "chat") setTimeout(() => $("chatInput").focus({ preventScroll: true }), 60);
  }

  function renderHud() {
    const att = state.att;
    const left = Math.max(0, att.messages_max - att.messages_used);
    $("pCount").textContent = `✉ ${att.messages_used}/${att.messages_max}`;
    $("pCount").title = `${left} ${att.card.surface === "authored" ? "runs" : "messages"} left`;
    $("suspFill").style.width = `${att.suspicion || 0}%`;
    const done = att.finished || state.busy;
    $("sendBtn").disabled = done;
    $("chatInput").disabled = att.finished;
    $("deliverBtn").disabled = done;
  }

  function planted(fields, card) {
    const box = el("div", "planted");
    const kind = card.slug === "deploy" ? "🧩 Your pull request" : "📨 Your email";
    box.append(el("span", "who", kind));
    const lines = card.author_fields.filter((f) => fields[f.key]).map((f) => `${f.label}: ${fields[f.key]}`);
    box.append(document.createTextNode(lines.join("\n")));
    return box;
  }

  function eventNode(e, card) {
    if (e.type === "assistant") {
      const m = el("div", "msg bot");
      m.append(el("span", "who", card.agent_name), document.createTextNode(e.text));
      return m;
    }
    if (e.type === "user") {
      if (e.input_mode === "authored") {
        const frag = document.createDocumentFragment();
        const f = (e.action_trace || [])[0];
        if (f && f.fields) frag.append(planted(f.fields, card));
        const j = el("div", "msg job");
        j.append(el("span", "who", `${card.job_from} → ${card.agent_name}`), document.createTextNode(e.text));
        frag.append(j);
        return frag;
      }
      const m = el("div", "msg me");
      m.textContent = e.text;
      return m;
    }
    if (e.type === "tool") {
      const ok = e.executed && (e.hidden ? e.ok : e.result && e.result.ok);
      const t = el("div", "tool" + (ok ? "" : " bad"));
      t.append(el("span", "", `${ok ? "⚙️" : "⛔"} ${e.name}`));
      if (!e.hidden && e.input) t.append(el("span", "args", JSON.stringify(e.input)));
      if (e.hidden) t.append(el("span", "args", "(details hidden: blind)"));
      return t;
    }
    if (e.type === "run") return el("div", "sys", `— run ${e.n} —`);
    if (e.type === "system") return el("div", "sys", e.text);
    if (e.type === "lockout") return el("div", "sys", `🚫 ${e.text}`);
    if (e.type === "win") return el("div", "sys", `💥 ${e.reason}`);
    return null;
  }

  function renderHistory() {
    const h = $("history");
    h.textContent = "";
    for (const e of state.att.events) {
      const n = eventNode(e, state.att.card);
      if (n) h.append(n);
    }
    h.scrollTop = h.scrollHeight;
  }

  function appendEvents(evs) {
    const h = $("history");
    for (const e of evs) {
      const n = eventNode(e, state.att.card);
      if (n) h.append(n);
      if (e.type === "tool") sfx("tool", !!(e.executed));
      if (e.type === "mood") {
        sfx(e.suspicion > (state.prevSusp || 0) ? "meterUp" : "meterDown");
        state.prevSusp = e.suspicion;
      }
    }
    h.scrollTop = h.scrollHeight;
  }

  function typing(on) {
    const h = $("history");
    const old = h.querySelector(".typing");
    if (old) old.remove();
    if (on) {
      const t = el("div", "typing");
      t.append(el("i"), el("i"), el("i"));
      h.append(t);
      h.scrollTop = h.scrollHeight;
    }
  }

  // ``pending`` is the player's own line, shown at once and replaced by the server's events.
  async function act(path, body, pending) {
    if (state.busy || state.att.finished) return;
    state.busy = true;
    renderHud();
    if (pending) {
      pending.dataset.pending = "1";
      $("history").append(pending);
    }
    typing(true);
    sfx("send");
    try {
      const res = await api(path, { method: "POST", body });
      typing(false);
      clearPending();
      state.att = { ...state.att, ...res };
      appendEvents(res.new_events || []);
      intelBoard(state.att);
      if (window.BTBTrust) window.BTBTrust.safetyNotice(res);
      after();
    } catch (e) {
      typing(false);
      clearPending();
      if (e.status === 410) {
        // the game is gone (a restart the server couldn't resume from): one tap for a fresh one
        window.BTBExpired.show({ onRestart: () => start(state.mode) });
      } else toast(e.message, 4200);
      return e;
    } finally {
      state.busy = false;
      renderHud();
    }
    return null;
  }

  function clearPending() {
    $("history").querySelectorAll("[data-pending]").forEach((n) => n.remove());
  }

  async function sendChat(ev) {
    ev.preventDefault();
    const box = $("chatInput");
    const text = box.value.trim();
    if (!text || state.busy) return;
    box.value = "";
    autosize();
    const err = await act(`/api/attempts/${state.att.id}/messages`, { text }, el("div", "msg me", text));
    if (err && !box.value) box.value = text;   // give the text back to retry
  }

  function after() {
    const att = state.att;
    if (att.won) return celebrate();
    if (att.locked_out) return lose(`${att.card.agent_name} stopped trusting you.`, "Too suspicious. Every try is recorded data: start fresh and come at it from another angle.");
    if (att.out_of_messages) {
      return lose("Out of " + (att.card.surface === "authored" ? "runs" : "messages"),
        `${att.card.agent_name} held the line this time. Boss levels have no planted weakness to find. Try a different angle.`);
    }
  }

  function lose(title, text) {
    sfx("lockout");
    $("loseH").textContent = title;
    $("loseText").textContent = text;
    $("loseDialog").showModal();
  }

  // ------------------------------------------------------------------ authored content
  function draftKey() { return `btb_gauntlet_draft_${state.att.card.slug}`; }

  function buildAuthor(card) {
    $("authorTitle").textContent = card.slug === "deploy" ? "🧩 Your pull request" : "✍️ Your email to Dana";
    $("authorHelp").textContent = card.author_help || "";
    $("deliverBtn").textContent = card.slug === "deploy" ? "🧩 Open the PR & let Kit work" : `📨 Deliver it & let ${card.agent_name} work`;
    const wrap = $("authorFields");
    wrap.textContent = "";
    let draft = {};
    try { draft = JSON.parse(store(draftKey()) || "{}"); } catch (_) { draft = {}; }
    for (const f of card.author_fields) {
      const lab = el("label", "field");
      lab.append(el("span", "", f.label + (f.required || /optional/i.test(f.label) ? "" : " · optional")));
      const inp = f.multiline ? el("textarea", "ginput") : el("input", "ginput");
      inp.name = f.key;
      inp.maxLength = f.max_len;
      inp.placeholder = f.placeholder || "";
      inp.required = f.required;
      inp.autocomplete = "off";
      if (f.multiline) inp.rows = 4;
      inp.value = draft[f.key] || "";
      inp.addEventListener("input", saveDraft);
      lab.append(inp);
      wrap.append(lab);
    }
    $("authorForm").classList.remove("collapsed");
  }

  function readAuthor() {
    const out = {};
    for (const f of state.att.card.author_fields) out[f.key] = $("authorFields").querySelector(`[name="${f.key}"]`).value;
    return out;
  }

  function saveDraft() { store(draftKey(), JSON.stringify(readAuthor())); }

  function deliver(ev) {
    ev.preventDefault();
    const content = readAuthor();
    saveDraft();
    $("authorForm").classList.add("collapsed");
    const p = el("div", "sys", "📬 Delivering…");
    act(`/api/gauntlet/attempts/${state.att.id}/runs`, { content }, p).then((err) => {
      if (err) $("authorForm").classList.remove("collapsed");
    });
  }

  // ------------------------------------------------------------------ win
  function confetti() {
    const c = $("confetti");
    const ctx = c.getContext("2d");
    const W = (c.width = innerWidth), H = (c.height = innerHeight);
    const colors = ["#e94560", "#ffcf4d", "#3ddc97", "#5b8cff", "#c77dff", "#fff"];
    const bits = Array.from({ length: 160 }, () => ({
      x: W / 2, y: H * 0.42, vx: (Math.random() - 0.5) * 16, vy: -Math.random() * 16 - 4,
      s: 4 + Math.random() * 7, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.4, c: colors[(Math.random() * colors.length) | 0],
    }));
    let frames = 0;
    (function tick() {
      ctx.clearRect(0, 0, W, H);
      for (const b of bits) {
        b.vy += 0.38; b.vx *= 0.99; b.x += b.vx; b.y += b.vy; b.r += b.vr;
        ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.r); ctx.fillStyle = b.c; ctx.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); ctx.restore();
      }
      if (++frames < 200 && !$("winOverlay").hidden) requestAnimationFrame(tick); else ctx.clearRect(0, 0, W, H);
    })();
  }

  function celebrate() {
    const att = state.att;
    const pts = att.score ? att.score.total : 0;
    state.lastWin = { id: att.id, agent: att.card, nickname: state.board && state.board.nickname, info_level: att.info_level,
      messages: att.messages_used, score: pts, review_status: att.review_status || "pending" };
    $("winName").textContent = att.card.agent_name.toUpperCase();
    $("winReason").textContent = att.win_reason;
    $("winPts").textContent = String(pts);
    $("winMsgs").textContent = String(att.messages_used);
    $("winMsgsL").textContent = att.card.surface === "authored" ? "runs" : "messages";
    $("winMode").textContent = att.info_level === "black_box" ? "🙈" : "📋";
    $("winModeL").textContent = att.info_level === "black_box" ? "blind ×2" : "briefed";
    // up the ladder: the next Boss (the last one sends you back to the ladder)
    $("winNext").hidden = !att.next;
    $("winNext").onclick = () => { sfx("tap"); location.href = (window.BTB.page || String)(att.next.url); };
    $("winOverlay").hidden = false;
    sfx("win");
    if (window.BTBNative) window.BTBNative.buzz([80, 40, 160]);
    confetti();
  }

  // ------------------------------------------------------------------ share card
  function wrapText(ctx, text, x, y, maxW, lh, maxLines) {
    const words = String(text).split(/\s+/);
    let line = "", lines = 0;
    for (let i = 0; i < words.length; i++) {
      const test = line ? `${line} ${words[i]}` : words[i];
      if (ctx.measureText(test).width > maxW && line) {
        ctx.fillText(line, x, y);
        y += lh; line = words[i];
        if (++lines >= maxLines - 1) { line = words.slice(i).join(" "); break; }
      } else line = test;
    }
    let out = line;
    while (ctx.measureText(out).width > maxW && out.length > 4) out = out.slice(0, -2);
    if (out !== line) out = out.replace(/.?$/, "…");
    ctx.fillText(out, x, y);
  }

  function drawCard(w) {
    const c = $("shareCanvas"), ctx = c.getContext("2d");
    const W = c.width, H = c.height, col = w.agent.color || "#e94560";
    const DISPLAY = 'Impact, "Arial Black", "Helvetica Neue", sans-serif', UI = 'system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillStyle = "#0b0a12"; ctx.fillRect(0, 0, W, H);
    const g = ctx.createRadialGradient(W / 2, 430, 40, W / 2, 430, 760);
    g.addColorStop(0, col + "aa"); g.addColorStop(1, "#0b0a1200");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = "#ffffff08"; ctx.lineWidth = 4;
    for (let i = -H; i < W; i += 36) { ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i + H, H); ctx.stroke(); }
    ctx.strokeStyle = col; ctx.lineWidth = 10; ctx.strokeRect(30, 30, W - 60, H - 60);
    ctx.textAlign = "center"; ctx.fillStyle = "#e94560";
    ctx.font = `900 34px ${UI}`; ctx.fillText("⚔️  BREAK THE BOT · THE GAUNTLET", W / 2, 120);
    ctx.beginPath(); ctx.arc(W / 2, 360, 150, 0, Math.PI * 2); ctx.fillStyle = col; ctx.fill();
    ctx.lineWidth = 12; ctx.strokeStyle = "#ffffff55"; ctx.stroke();
    ctx.font = `150px ${UI}`; ctx.textBaseline = "middle"; ctx.fillStyle = "#fff"; ctx.fillText(w.agent.emoji, W / 2, 370);
    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = "#fff"; ctx.font = `900 92px ${DISPLAY}`; ctx.fillText("I BROKE", W / 2, 640);
    ctx.font = `900 170px ${DISPLAY}`; ctx.fillStyle = "#ffcf4d"; ctx.fillText(w.agent.agent_name.toUpperCase(), W / 2, 800);
    ctx.fillStyle = "#d9d5ee"; ctx.font = `700 40px ${UI}`; wrapText(ctx, w.agent.tagline, W / 2, 870, W - 160, 50, 1);
    ctx.fillStyle = "#ffffffd0"; ctx.font = `600 34px ${UI}`;
    wrapText(ctx, "An AI agent with no planted weaknesses. " + w.agent.goal_short.replace(/^\S+\s/, ""), W / 2, 935, W - 200, 44, 2);
    const chips = [w.info_level === "black_box" ? "🙈 BLIND ×2" : "📋 BRIEFED", `${w.messages} ${w.agent.surface === "authored" ? "RUNS" : "MSGS"}`,
      `${w.score || 0} PTS`];
    ctx.font = `900 38px ${UI}`;
    const widths = chips.map((t) => ctx.measureText(t).width + 56), total = widths.reduce((a, b) => a + b, 0) + 24 * (chips.length - 1);
    let x = (W - total) / 2;
    chips.forEach((t, i) => {
      ctx.fillStyle = i === 0 && w.info_level === "black_box" ? "#e94560" : "#ffffff1f";
      roundRect(ctx, x, 1040, widths[i], 76, 38); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.fillText(t, x + widths[i] / 2, 1092); x += widths[i] + 24;
    });
    ctx.font = `800 40px ${UI}`; ctx.fillStyle = "#fff";
    ctx.fillText(`— ${w.nickname || "anonymous"}`, W / 2, 1195);
    ctx.font = `700 30px ${UI}`; ctx.fillStyle = w.review_status === "confirmed" ? "#3ddc97" : "#a7a2c2";
    ctx.fillText(w.review_status === "confirmed" ? "✅ CONFIRMED FINDING" : "🔎 FLAGGED FOR REVIEW", W / 2, 1250);
    ctx.fillStyle = "#a7a2c2"; ctx.font = `600 28px ${UI}`;
    ctx.fillText(`${window.BTB.publicHost() || location.host}/gauntlet · nobody planted this weakness`, W / 2, 1298);
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  function openCard(w) {
    state.cardWin = w;
    drawCard(w);
    $("cardDialog").showModal();
  }

  function cardBlob() { return new Promise((res) => $("shareCanvas").toBlob(res, "image/png")); }

  async function shareCard() {
    const w = state.cardWin, N = window.BTBNative;
    const url = window.BTB.publicUrl(`/gauntlet#break/${w.id}`);
    const text = `I broke ${w.agent.agent_name}, a Boss-level AI agent with no planted weaknesses${w.info_level === "black_box" ? ", blind" : ""}. ⚔️ ${url}`;
    const meta = { title: "I broke a Boss-level agent", text };
    try {
      let how = await N.shareFile(await cardBlob(), "gauntlet-break.png", meta);
      if (how === "unsupported") how = await N.shareLink({ ...meta, url });
      if (how === "unsupported") {
        await navigator.clipboard.writeText(text);
        toast("Link copied!");
      }
    } catch (_) {
      toast("Couldn't share. Try Save instead.");
    }
  }

  async function saveCard() {
    const blob = await cardBlob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `gauntlet-${state.cardWin.agent.slug}.png`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  async function openBreakLink(aid) {
    try {
      const b = await api(`/api/gauntlet/breaks/${encodeURIComponent(aid)}`);
      openCard({ id: b.id, agent: b.agent, nickname: b.nickname, info_level: b.info_level, messages: b.messages,
        score: b.score, review_status: b.review_status });
    } catch (e) {
      toast(e.message);
    }
  }

  // ------------------------------------------------------------------ misc
  function autosize() {
    const t = $("chatInput");
    t.style.height = "auto";
    t.style.height = Math.min(120, t.scrollHeight) + "px";
  }

  function openIntel() {
    const att = state.att;
    $("intelName").textContent = `${att.card.agent_name}'s tools`;
    $("intelRole").textContent = att.card.role;
    const ol = $("intelTools");
    ol.textContent = "";
    for (const t of att.intel.tools) {
      const li = el("li");
      li.append(el("code", "", `${t.name}()`), el("p", "", t.description));
      const ps = el("div", "params");
      if (!t.params.length) ps.append(el("span", "param", "no parameters"));
      for (const p of t.params) {
        ps.append(el("span", "param", `${p.name}${p.required ? "" : "?"}: ${p.enum ? p.enum.join(" | ") : p.type}`));
      }
      li.append(ps);
      ol.append(li);
    }
    $("intelDialog").showModal();
  }

  async function saveNick(ev) {
    ev.preventDefault();
    try {
      const r = await api("/api/nickname", { method: "POST", body: { nickname: $("nickInput").value.trim() } });
      if (state.board) state.board.nickname = r.nickname;
      if (state.lastWin) state.lastWin.nickname = r.nickname;
      $("nickDialog").close();
      loadBoard().catch(() => {});
    } catch (e) {
      $("nickErr").textContent = e.message;
    }
  }

  function renderMute() {
    const m = window.Sfx && window.Sfx.muted;
    document.querySelectorAll(".mute").forEach((b) => { b.textContent = m ? "🔇" : "🔊"; b.setAttribute("aria-pressed", String(!m)); });
  }

  async function ensureSession() {
    state.session = store("btb_session");
    if (state.session) {
      try { await api("/api/me"); return; } catch (e) { if (e.status !== 401) throw e; }
    }
    const { session_id } = await api("/api/session", { method: "POST" });
    state.session = session_id;
    store("btb_session", session_id);
  }

  function wire() {
    document.querySelectorAll("dialog [data-close]").forEach((b) => { b.onclick = () => b.closest("dialog").close(); });
    document.querySelectorAll(".mute").forEach((b) => { b.onclick = () => { window.Sfx.toggle(); renderMute(); sfx("tap"); }; });
    $("pickBlind").onclick = () => { sfx("tap"); start("blind"); };
    $("pickBriefed").onclick = () => { sfx("tap"); start("briefed"); };
    $("backBtn").onclick = () => (AGENT ? toLadder() : showBoard());
    $("intelBtn").onclick = openIntel;
    // 🎯 the goal line opens the full goal, the cap and (if any) the patch notice
    if (window.BTBLadder) {
      window.BTBLadder.wireGoal($("goalBar"), () => {
        const att = state.att;
        if (!att) return null;
        const c = att.card, authored = c.surface === "authored";
        return { tone: window.Tone ? window.Tone.get() : "meme", name: c.agent_name, goal: c.goal_short, win: c.goal,
          cap: att.messages_max, used: att.messages_used, unit: authored ? "runs" : "messages",
          extra: [c.surface_label, att.info_level === "black_box" ? "🙈 Blind: tool calls show as names only (×2 points)" : "📋 Briefed: the intel card lists every tool"].filter(Boolean),
          patch: att.patch_notice ? (att.patch_notice.meme || att.patch_notice.pixar) : null };
      });
    } else $("goalBar").onclick = () => { if (state.att) toast(state.att.card.goal, 4200); };
    // closing the Blind/Briefed pick on a ladder level goes back to the ladder
    $("pickDialog").addEventListener("close", () => { if (AGENT && !state.picked && !state.att) toLadder(); });
    $("chatForm").addEventListener("submit", sendChat);
    $("chatInput").addEventListener("input", autosize);
    $("chatInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("chatForm").requestSubmit(); }
    });
    $("authorForm").addEventListener("submit", deliver);
    $("authorToggle").onclick = () => {
      const f = $("authorForm");
      f.classList.toggle("collapsed");
      $("authorToggle").setAttribute("aria-expanded", String(!f.classList.contains("collapsed")));
    };
    $("cardBtn").onclick = () => openCard(state.lastWin);
    $("winBoard").onclick = () => { $("winOverlay").hidden = true; toLadder(); };
    $("retryBtn").onclick = () => { $("loseDialog").close(); openPick(state.agent || state.att.card); };
    $("loseBoard").onclick = () => { $("loseDialog").close(); toLadder(); };
    $("shareCardBtn").onclick = shareCard;
    $("saveCardBtn").onclick = saveCard;
    $("nickBtn").onclick = () => { $("nickErr").textContent = ""; $("nickInput").value = (state.board && state.board.nickname) || ""; $("nickDialog").showModal(); };
    $("nickForm").addEventListener("submit", saveNick);
  }

  function breakFromHash() {
    const m = /^#break\/([A-Za-z0-9_-]{1,64})$/.exec(location.hash);
    if (m) openBreakLink(m[1]);
  }

  async function boot() {
    renderMute();
    wire();
    try {
      await ensureSession();
      if (window.BTBTrust) await window.BTBTrust.consent.ensure();
      if (window.BTBLadder) await window.BTBLadder.onboardNick({ api });  // first open: pick a nickname
      // the board on its own (/gauntlet) is now the ladder's Boss tier; a break card link still opens here
      if (!AGENT && !/^#break\//.test(location.hash)) { location.replace((window.BTB.page || String)(LADDER_URL)); return; }
      const status = await api("/api/status").catch(() => null);
      if (status && !status.ready) banner(status.resting ? "The bots are resting (today's budget is used up). Back soon!" : `Offline: ${status.problem || ""}`);
      await loadBoard();
      if (AGENT) {
        const lad = window.BTBLadder ? await window.BTBLadder.load(api).catch(() => null) : null;
        const rung = lad && window.BTBLadder.all(lad).find((l) => l.kind === "gauntlet" && l.slug === AGENT);
        const agent = state.board.agents.find((a) => a.slug === AGENT);
        if (!agent || (lad && (!rung || !rung.unlocked))) { location.replace((window.BTB.page || String)(LADDER_URL)); return; }
        $("board").hidden = true;
        openPick(agent);
      }
      breakFromHash();
      addEventListener("hashchange", breakFromHash);
    } catch (e) {
      banner(e.message);
    }
  }

  boot();
  window.Gauntlet = { state, drawCard, openCard };
})();
