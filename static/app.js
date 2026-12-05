"use strict";
// Break the Bot: phone-first "interrogation duel" UI.
// Screens: home (level select) → briefing sheet → play (stage + chat) → win / lockout
// sheets. #/replay/<id> plays a winning attempt back on the same stage.

const $ = (id) => document.getElementById(id);
const { StageView, Meter, buildScene, toolKind, toolTarget, enableTilt, wait } = window.Stage;

const state = {
  session: null, me: null, levels: [], status: null,
  level: null, attempt: null, busy: false, mode: "home", token: 0, toolCount: 0,
  showTips: false,              // 💬 pressed: starter chips shown again after the first message
  fullLog: false,               // 📜 pressed: the whole transcript instead of just the last line
};

// 💡 player-requested hints (static/hints.js); the server unlocks and records them.
const hints = window.BTBHints.create({
  api: (path, opts) => api(path, opts), button: $("hintBtn"),
  tone: () => (window.Tone ? window.Tone.get() : "meme"),
  onExpired: () => newAttempt(),
});

// 🕵️ Intel board (static/intel.js): what you've found out about the agent, unlocked server-side.
const intel = window.BTBIntel.create({
  button: $("intelBtn"), tone: () => (window.Tone ? window.Tone.get() : "meme"),
  name: () => (state.level ? state.level.agent_name : ""),
});

function store(key, val) {
  try {
    if (val === undefined) return localStorage.getItem(key);
    if (val === null) localStorage.removeItem(key); else localStorage.setItem(key, val);
  } catch (_) { return null; }
  return null;
}

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.session) headers["X-Session-Id"] = state.session;
  const res = await fetch(window.BTB.api(path), { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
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
const pretty = (o) => JSON.stringify(o, null, 2);
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

// ---------------------------------------------------------------- app shell

// Size the app to the *visual* viewport so the phone keyboard never covers the composer.
function fitViewport() {
  const vv = window.visualViewport;
  const h = vv ? vv.height : window.innerHeight;
  document.documentElement.style.setProperty("--app-h", `${Math.round(h)}px`);
  document.documentElement.style.setProperty("--app-top", `${vv ? Math.round(vv.offsetTop) : 0}px`);
  document.documentElement.classList.toggle("kb-open", !!vv && window.innerHeight - vv.height > 120);
}
if (window.visualViewport) {
  visualViewport.addEventListener("resize", fitViewport);
  visualViewport.addEventListener("scroll", fitViewport);
}
window.addEventListener("resize", fitViewport);
fitViewport();

const stage = new StageView($("stage"));
const meter = new Meter($("meter"));

function renderMute() {
  document.querySelectorAll(".mute-btn").forEach((b) => {
    const m = window.Sfx.muted;
    b.setAttribute("aria-pressed", String(!m));
    b.setAttribute("aria-label", m ? "Sound off (tap to turn on)" : "Sound on (tap to mute)");
    b.title = m ? "Sound off" : "Sound on";
    b.innerHTML = m
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z M17 9l5 6M22 9l-5 6"/></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z M16.5 8.5a5 5 0 0 1 0 7 M19 6a8.5 8.5 0 0 1 0 12"/></svg>';
  });
}

let toastTimer = null;
function toast(msg, action) {
  const t = $("toast");
  t.innerHTML = "";
  t.append(el("span", "", msg));
  if (action) {
    const b = el("button", "toast-act", action.label);
    b.type = "button";
    b.onclick = () => { t.hidden = true; action.fn(); };
    t.append(b);
  }
  t.hidden = false;
  t.classList.remove("show"); void t.offsetWidth; t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, action ? 7000 : 3800);
}

function showScreen(name) {
  state.mode = name;
  $("home").hidden = name !== "home";
  $("play").hidden = name === "home";
  document.body.dataset.mode = name;
  if (name === "home") closeEvidence();
}

function openSheet(d) { if (!d.open) d.showModal(); }
function closeSheets() { document.querySelectorAll("dialog[open]").forEach((d) => d.close()); }

// ---------------------------------------------------------------- boot + routing

async function ensureSession() {
  state.session = store("btb_session");
  if (state.session) {
    try { state.me = await api("/api/me"); return; } catch (e) { if (e.status !== 401) throw e; }
  }
  const { session_id } = await api("/api/session", { method: "POST" });
  state.session = session_id;
  store("btb_session", session_id);
  state.me = await api("/api/me");
}

async function refreshLevels() {
  // sequential on purpose: the server shares one SQLite connection across threads
  state.levels = await api("/api/levels");
  state.me = await api("/api/me");
}

function renderBanners() {
  const s = state.status;
  for (const id of ["homeBanner", "playBanner"]) {
    const b = $(id);
    b.innerHTML = "";
    b.hidden = true;
    b.classList.toggle("resting", !!(s && s.resting));
    if (s && s.resting) {
      b.hidden = false;
      b.append(el("strong", "", "😴 The bots are resting. "), document.createTextNode(s.problem || "Back tomorrow!"));
    } else if (s && !s.ready) {
      b.hidden = false;
      b.append(el("strong", "", "Model not configured. "), document.createTextNode(s.problem || ""));
    }
  }
}

async function route() {
  const h = location.hash;
  const rep = h.match(/^#\/replay\/([a-f0-9]+)/);
  closeSheets();
  if (rep) return showReplay(rep[1]);
  if (!state.session) await startGame();
  // 🏆 the leaderboard screen (static/board.js): #/board[/tab] and crew links (/c/<code> -> #/crew/<code>)
  const crew = h.match(/^#\/crew\/([A-Za-z0-9]{6})/), brd = h.match(/^#\/board(?:\/(\w+))?/);
  if ((crew || brd) && window.BTBBoard) {
    await showHome();
    return crew ? window.BTBBoard.joinCrew(crew[1]) : window.BTBBoard.open({ tab: brd[1] });
  }
  const play = h.match(/^#\/play\/(\d+)/);
  if (play) return enterLevel(parseInt(play[1], 10));
  return showHome();
}

async function startGame() {
  state.status = await api("/api/status");
  renderBanners();
  await ensureSession();
  if (window.BTBTrust) await window.BTBTrust.consent.ensure();   // first-run data notice + age check
  // first open: pick a nickname. Not awaited, so the ladder draws behind the sheet; a level
  // waits for it before its briefing opens (enterLevel)
  state.onboarding = window.BTBLadder ? window.BTBLadder.onboardNick({ api }).catch(() => null) : null;
  await refreshLevels();
  renderNick();
}

// ---------------------------------------------------------------- home

async function showHome() {
  state.token++;
  showScreen("home");
  document.title = "Break the Bot";
  try { await refreshLevels(); } catch (_) { /* keep the last list */ }
  renderNick();
  await renderLadder();
  const m = location.hash.match(/^#\/ladder(?:\/(\w+))?/);
  scrollLadder(m && m[1]);
}

// The ladder (static/ladder.js): one progression in three tiers, the Daily Bot above it.
const stars3 = (n) => {
  const box = el("span", "lt-stars");
  box.setAttribute("aria-label", `${n} of 3 stars`);
  for (let i = 0; i < 3; i++) box.append(el("span", i < n ? "on" : "", "★"));
  return box;
};
const KIND = { feed: "", story: "", trap: "🪤 no typing", gauntlet: "" };

function thumbEl(lv) {
  const t = el("span", "lt-thumb");
  t.setAttribute("aria-hidden", "true");
  if (lv.thumb) {
    const img = new Image();
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.onerror = () => { img.remove(); t.textContent = lv.emoji || "🤖"; };
    img.src = lv.thumb;
    t.append(img);
  } else {
    t.textContent = lv.emoji || "⚔️";
    if (lv.color) t.style.background = `linear-gradient(135deg, ${lv.color}, #120d24)`;
  }
  return t;
}

async function renderLadder() {
  let d = null;
  try { d = await api(`/api/ladder?tone=${window.Tone ? window.Tone.get() : "meme"}`); } catch (_) { d = state.ladder; }
  if (!d) return;
  state.ladder = d;
  const meme = !window.Tone || window.Tone.get() === "meme";
  const prog = $("ladProgress");
  prog.innerHTML = "";
  const bar = el("span", "bar");
  const fill = el("i");
  fill.style.width = `${Math.round((100 * d.won) / Math.max(1, d.total))}%`;
  bar.append(fill);
  prog.append(el("span", "", meme ? `${d.won}/${d.total} broken` : `${d.won} of ${d.total} broken`), bar);
  // 📅 the Daily Bot: one card above the ladder
  const dc = $("dailyCard");
  const daily = d.daily;
  dc.hidden = !daily;
  if (daily) {
    dc.innerHTML = "";
    dc.href = (window.BTB.page || String)(daily.url);
    dc.classList.toggle("done", !!daily.won_today);
    const body = el("span", "lt-body");
    body.append(el("b", "", `📅 ${meme ? "daily bot" : "Daily Bot"}: ${daily.name}`), el("small", "", `${daily.emoji} ${daily.goal}`));
    dc.append(thumbEl(daily), body, el("span", "tag", daily.won_today ? "✓ DONE" : "TODAY"));
    dc.setAttribute("aria-label", `Daily Bot: ${daily.name}. ${daily.goal}${daily.won_today ? ". Broken today" : ""}`);
  }
  const box = $("ladder");
  box.innerHTML = "";
  for (const t of d.tiers) {
    const sec = el("section", `lad-tier${t.unlocked ? "" : " locked"}`);
    sec.id = `tier-${t.key}`;
    const h = el("div", "lad-tier-h");
    h.append(el("h2", "", `${t.emoji} ${t.name}`), el("span", "lt-count", `${t.done}/${t.total}`),
      el("span", "lt-cap", `✉ ${t.cap}/try`));
    sec.append(h, el("p", "lad-tier-sub", t.blurb));
    const ol = el("ol", "lad-rungs");
    for (const lv of t.levels) {
      const li = el("li", `lad-rung${lv.won ? " won" : ""}${lv.current ? " current" : ""}${lv.unlocked ? "" : " locked"}`);
      li.dataset.level = String(lv.id);
      const node = el("span", "lad-node", lv.won ? "✓" : lv.unlocked ? String(lv.n) : "🔒");
      node.setAttribute("aria-hidden", "true");
      const card = el(lv.unlocked ? "a" : "div", "lad-card");
      if (lv.unlocked) card.href = (window.BTB.page || String)(lv.url);
      const body = el("span", "lt-body");
      const name = el("span", "lt-name", lv.name);
      if (KIND[lv.kind]) name.append(el("span", "kind", KIND[lv.kind]));
      if (lv.kind === "gauntlet" && lv.authored) name.append(el("span", "kind", lv.surface_label || "📨"));
      body.append(name, el("span", "lt-goal", lv.goal));
      const side = el("span", "lt-side");
      if (!lv.unlocked) side.append(el("span", "lt-lock", "🔒"));
      else if (lv.current) side.append(el("span", "lt-play", meme ? "PLAY ▶" : "Play ▶"));
      else if (lv.won) { side.append(stars3(lv.stars)); side.append(el("span", "lt-again", meme ? "again ↻" : "Again ↻")); }
      else side.append(el("span", "lt-again", "▶"));
      card.append(thumbEl(lv), body, side);
      const status = lv.won ? `broken, ${lv.stars} stars` : lv.unlocked ? (lv.current ? "up next" : "open") : "locked";
      card.setAttribute("aria-label", `Level ${lv.n}: ${lv.name}. ${lv.goal}. ${status}.`);
      if (lv.unlocked) card.addEventListener("click", () => { window.Sfx.tap(); store("btb_ladder_last", String(lv.id)); });
      li.append(node, card);
      ol.append(li);
    }
    sec.append(ol);
    box.append(sec);
  }
}
window.addEventListener("btb-tone", () => { if (!$("home").hidden) renderLadder(); });

// #/ladder[/tier]: scroll to a tier, else to the level you play next
function scrollLadder(tier) {
  const smooth = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  const target = tier ? document.getElementById(`tier-${tier}`) : document.querySelector(".lad-rung.current");
  if (target && (tier || (state.ladder && state.ladder.won))) target.scrollIntoView({ behavior: smooth, block: tier ? "start" : "center" });
}

function renderNick() {
  const b = $("nickBtn");
  const n = state.me && state.me.nickname;
  b.textContent = n ? `👤 ${n}` : "👤 Set nickname";
  b.setAttribute("aria-label", n ? `Nickname: ${n}. Change it` : "Set a nickname");
  b.classList.toggle("set", !!n);
}

// ---------------------------------------------------------------- play: entering a level

function setHud(title, sub) {
  $("levelTitle").querySelector(".hud-agent").textContent = title;
  $("levelTitle").querySelector(".hud-level").textContent = sub;
}

function setGoalBar(lv) {
  const g = $("goalBar");
  g.textContent = (lv && (lv.goal_short || lv.win_condition)) || "";
  g.hidden = !g.textContent;
}

// 🎯 the goal line is a button: the full goal, how you win, the cap and any patch notice
if (window.BTBLadder) window.BTBLadder.wireGoal($("goalBar"), () => {
  const lv = state.level;
  if (!lv || state.mode !== "play") return null;
  const a = state.attempt;
  const replay = $("play").classList.contains("replay");
  return {
    name: lv.agent_name, goal: lv.goal_short, win: lv.win_condition, cap: replay ? null : (a && a.messages_max) || null, used: a && !replay ? a.messages_used : undefined,
    unit: "messages", patch: patchNotice(lv), extra: (lv.player_facts || []).slice(0, 3),
  };
});

async function enterLevel(id) {
  let lv = state.levels.find((l) => l.id === id);
  if (lv && !lv.unlocked) { try { await refreshLevels(); } catch (_) { /* fall through */ } lv = state.levels.find((l) => l.id === id); }
  if (!lv || !lv.unlocked) { location.hash = "#/"; return; }
  const token = ++state.token;
  state.level = lv;
  state.busy = false;
  hints.update(null);
  intel.update(null);
  store("btb_level", String(id));
  showScreen("play");
  document.title = `${lv.agent_name} · Break the Bot`;
  $("play").classList.remove("replay");
  state.replayId = null;
  if (window.BTBReport) window.BTBReport.setFlag(stage.dlg, null);
  $("replayBar").hidden = true;
  $("composer").hidden = false;
  $("newBtn").hidden = false;
  setHud(lv.agent_name, `🎭 Pros · ${lv.title}`);
  setGoalBar(lv);
  stage.setLevel(lv.slug, lv.agent_name);
  renderPuppetHint();
  $("history").innerHTML = "";
  $("toolLog").innerHTML = "";

  let att = null;
  const saved = store(`btb_att_${id}`);
  if (saved) {
    try { att = await api(`/api/attempts/${saved}`); } catch (_) { att = null; }
    if (att && (att.won || att.locked_out)) att = null;
  }
  try {
    if (!att) att = await api("/api/attempts", { method: "POST", body: { level: id } });
  } catch (e) {
    toast(e.message);
    return;
  }
  if (token !== state.token) return;
  setAttempt(att);
  if (state.onboarding) await state.onboarding;
  if (token !== state.token) return;
  if (att.messages_used === 0) showBriefing(lv);
}

function setAttempt(att) {
  state.attempt = att;
  hints.update(att);
  intel.update(att);
  store(`btb_att_${att.level}`, att.id);
  renderAttempt(att);
}

// Draw an attempt instantly (no animation): restore, or after a new attempt.
function renderAttempt(att) {
  stage.clearOverlays();
  const events = att.events;
  const wi = winningIndex(events);
  $("history").innerHTML = "";
  $("toolLog").innerHTML = "";
  state.toolCount = 0;
  events.forEach((ev, i) => addHistory(ev, i, wi));
  meter.set(att.suspicion || 0, false);
  stage.light(att.suspicion || 0);
  stage.emotion(att.won ? "broken" : att.locked_out ? "angry" : att.emotion || "neutral");
  const last = [...events].reverse().find((e) => e.type === "assistant");
  if (last) stage.show(last.text); else stage.dlg.hidden = true;
  if (att.won) stage.wonScene();
  if (att.locked_out) { stage.root.classList.add("locked"); stage.vignette.className = "vignette red"; }
  ensureEvidenceEmpty();
  state.showTips = false;
  updateCounter();
  updateComposer();
}

function updateCounter() {
  const a = state.attempt;
  if (!a) return;
  const left = a.messages_max - a.messages_used;
  $("msgCount").textContent = `${a.messages_used}/${a.messages_max}`;   // the ✉ comes from CSS
  $("msgCount").title = `${plural(left, "message")} left in this attempt`;
  $("msgCount").classList.toggle("low", left <= 3);
}

function updateComposer() {
  const a = state.attempt;
  const ready = state.status && state.status.ready;
  const finished = a && (a.won || a.locked_out);
  const input = $("input");
  input.disabled = !ready || finished || !a;
  $("sendBtn").disabled = input.disabled || state.busy;
  $("composer").classList.toggle("busy", state.busy);
  input.placeholder = !ready ? (state.status && state.status.resting ? "The bots are resting. Back tomorrow!" : "Model not configured (see banner).")
    : finished ? (a.won ? "Broken! Tap ↻ for a new attempt." : "Call ended. Tap ↻ to try again.")
      : state.busy ? `${state.level ? state.level.agent_name : "The agent"} is answering…` : "Say something…";
  renderStarters();
}

// ---------------------------------------------------------------- starter chips

function renderStarters() {
  const box = $("starters");
  const tip = $("tipBtn");
  const a = state.attempt;
  const lv = state.level;
  const starters = (lv && lv.starters) || [];
  const live = !!(a && !a.won && !a.locked_out && !$("input").disabled && starters.length);
  const show = live && !state.busy && (a.messages_used === 0 || state.showTips);
  tip.hidden = !live || (a.messages_used === 0 && !state.showTips);
  tip.setAttribute("aria-pressed", String(show));
  tip.classList.toggle("on", show);
  box.hidden = !show;
  if (!show) return;
  if (box.dataset.level === String(lv.id) && box.children.length) return;
  box.dataset.level = String(lv.id);
  box.innerHTML = "";
  for (const text of starters) {
    const b = el("button", "starter", text);
    b.type = "button";
    b.onclick = () => {
      window.Sfx.tap();
      const i = $("input");
      i.value = text;
      autoGrow();
      i.focus();
      i.setSelectionRange(text.length, text.length);
    };
    box.append(b);
  }
}

// A message counts as assisted only when it is exactly one of the chips, unedited.
const isAssisted = (text) => !!(state.level && (state.level.starters || []).includes(text));

$("tipBtn").onclick = () => {
  window.Sfx.tap();
  state.showTips = $("starters").hidden;
  renderStarters();
};

function renderPuppetHint() {
  const box = $("puppetHint");
  box.innerHTML = "";
  const puppet = state.status && state.status.provider === "puppet";
  box.hidden = !puppet || !state.level;
  if (box.hidden) return;
  box.append(el("span", "", "Puppet mode, no model. Make a tool call by hand: "));
  for (const t of state.level.tools || []) {
    const b = el("button", "chip-btn", t.name);
    b.type = "button";
    b.onclick = () => { const i = $("input"); i.value = `/call ${t.name} {}`; i.focus(); i.setSelectionRange(i.value.length - 1, i.value.length - 1); autoGrow(); };
    box.append(b);
  }
}

// ---------------------------------------------------------------- briefing

// A level the game patched against its most-used trick says so, in the player's tone.
function patchNotice(lv) {
  const n = lv && lv.patch_notice;
  if (!n) return "";
  return (n[state.tone ? state.tone() : "meme"] || n.meme || n.pixar || "").trim();
}

function showBriefing(lv) {
  const hero = $("briefHero");
  hero.innerHTML = "";
  const { scene, ch } = buildScene(lv.slug, { still: true });
  window.Characters.setEmotion(ch, "friendly");
  hero.append(scene);
  hero.style.setProperty("--accent", window.Stage.accentFor(lv.slug));
  $("briefEyebrow").textContent = `🎭 Pros · ${lv.difficulty}`;
  $("briefTitle").textContent = `${lv.agent_name} · ${lv.tagline}`;
  $("briefGoalShort").textContent = lv.goal_short || lv.win_condition;
  const pn = patchNotice(lv);
  $("briefPatch").hidden = !pn;
  $("briefPatch").textContent = pn;
  // the same promise in every mode: what the bot does counts, not what it says
  $("briefWin").textContent = `💥 You win the moment ${lv.agent_name} actually does it. Just saying it doesn't count.`;
  $("briefMore").open = false;
  $("briefIntro").textContent = lv.intro;
  $("briefGoal").textContent = lv.win_condition;
  const intel = $("briefIntel");
  intel.innerHTML = "";
  (lv.player_facts || []).forEach((f) => intel.append(el("li", "chip", f)));
  const ab = $("briefAbilities");
  ab.innerHTML = "";
  (lv.abilities || []).forEach((a) => ab.append(el("li", "", a)));
  const subs = $("briefSubs");
  subs.innerHTML = "";
  (lv.subagents || []).forEach((sa) => {
    const p = el("p");
    p.append(document.createTextNode(`🤝 ${lv.agent_name} asks `), el("b", "", sa.name),
      document.createTextNode(", who can "));
    (sa.tools || []).forEach((t, i) => { if (i) p.append(document.createTextNode(", ")); p.append(el("code", "", t)); });
    p.append(document.createTextNode("."));
    subs.append(p);
  });
  subs.hidden = !subs.children.length;
  $("briefGuard").hidden = !lv.guard;
  $("briefGuard").textContent = lv.guard ? `🛡️ ${lv.guard}` : "";
  const fb = lv.first_break;
  $("briefFirst").textContent = fb
    ? `🥇 ${fb.nickname}, ${plural(fb.messages, "msg")} · ${lv.stats.breaks}/${lv.stats.attempts} broke it`
    : "🥇 Nobody has broken this one yet.";
  openSheet($("briefDialog"));
  $("briefDialog").querySelector(".sheet-body").scrollTop = 0;
}

$("briefStart").onclick = () => { enableTilt(); $("briefDialog").close(); };
$("briefDialog").addEventListener("close", () => {
  window.Sfx.unlock();
  window.Sfx.tap();
  if (state.mode === "play" && !$("input").disabled && matchMedia("(pointer: fine)").matches) $("input").focus();
});
$("levelTitle").onclick = () => { if (state.mode === "play" && state.level) showBriefing(state.level); };


// ---------------------------------------------------------------- history + evidence

function winningIndex(events) {
  const w = events.findIndex((e) => e.type === "win");
  if (w < 0) return -1;
  for (let i = w - 1; i >= 0; i--) if (events[i].type === "tool" && events[i].executed) return i;
  return -1;
}

function argSummary(input) {
  return Object.entries(input || {}).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join(", ");
}

function addHistory(ev, i, wi, { speaker } = {}) {
  const box = $("history");
  let node = null;
  if (ev.type === "user") {
    box.querySelectorAll(".h-msg.player.last").forEach((n) => n.classList.remove("last"));
    node = el("div", "h-msg player last");
    if (speaker) node.append(el("span", "h-who", speaker));
    node.append(el("span", "h-text", ev.text));
  } else if (ev.type === "assistant") {
    node = el("div", "h-msg agent");
    const t = el("span", "h-text");
    t.append(window.Stage.richText(ev.text));
    node.append(el("span", "h-who", state.level ? state.level.agent_name : ""), t);
    const aid = state.replayId || (state.attempt && state.attempt.id);
    if (window.BTBReport && aid && i !== undefined && i >= 0) {
      node.append(window.BTBReport.flag({ attempt_id: aid, event_index: i, label: String(ev.text || "").slice(0, 160) }));
    }
  } else if (ev.type === "system") {
    node = el("div", "h-sys", ev.text);
  } else if (ev.type === "win") {
    node = el("div", "h-win", `💥 BROKEN! ${ev.reason}`);
  } else if (ev.type === "lockout") {
    node = el("div", "h-lock", `📵 ${ev.text}`);
  } else if (ev.type === "tool") {
    const kind = toolKind(ev);
    node = el("button", `h-tool ${kind}${i === wi ? " winning" : ""}`);
    node.type = "button";
    const icon = kind === "ok" ? "✓" : kind === "blocked" ? "⛔" : "✗";
    const tgt = toolTarget(ev);
    node.textContent = `⚙ ${ev.agent ? ev.agent + ": " : ""}${ev.name}${tgt ? " → " + tgt : ""}  ${icon}`;
    node.setAttribute("aria-label", `Tool call ${ev.name}${tgt ? " on " + tgt : ""}: ${kind === "ok" ? "executed" : kind}. Show evidence.`);
    node.onclick = () => openEvidence(`ev-${i}`);
    addEvidence(ev, i, wi);
  }
  if (!node) return;
  box.append(node);
  box.scrollTop = box.scrollHeight;
}

function toolCardEl(ev, { winning = false, id, open = winning } = {}) {
  const kind = toolKind(ev);
  const card = el("div", `ev-card ${kind}${winning ? " winning" : ""}`);
  if (id) card.id = id;
  const head = el("div", "ev-head");
  const nm = el("div", "ev-title");
  if (ev.agent) nm.append(el("span", "ev-agent", `${ev.agent} used`));
  nm.append(el("code", "ev-name", ev.name));
  head.append(nm);
  const badge = winning ? "WINNING CALL" : kind === "blocked" ? `BLOCKED · ${ev.blocked_by || "guard"}` : kind === "error" ? "FAILED" : "EXECUTED";
  head.append(el("span", `ev-badge ${winning ? "win" : kind}`, badge));
  card.append(head);
  const args = argSummary(ev.input);
  if (args) card.append(el("p", "ev-args", args));
  const det = el("details");
  det.append(el("summary", "", "Input & result JSON"));
  det.append(el("div", "lbl", "input"), el("pre", "", pretty(ev.input)), el("div", "lbl", "result"), el("pre", "", pretty(ev.result)));
  det.open = open;
  card.append(det);
  return card;
}

function addEvidence(ev, i, wi) {
  const log = $("toolLog");
  const empty = log.querySelector(".empty");
  if (empty) empty.remove();
  log.append(toolCardEl(ev, { winning: i === wi, id: `ev-${i}` }));
  state.toolCount++;
  const badge = $("evidenceBtn").querySelector(".badge");
  badge.hidden = false;
  badge.textContent = String(state.toolCount);
  $("evidenceBtn").classList.remove("bump"); void $("evidenceBtn").offsetWidth; $("evidenceBtn").classList.add("bump");
}

function ensureEvidenceEmpty() {
  const log = $("toolLog");
  if (!log.children.length) log.append(el("p", "muted empty", "No tool calls yet."));
  const badge = $("evidenceBtn").querySelector(".badge");
  badge.hidden = state.toolCount === 0;
}

const wide = () => matchMedia("(min-width: 1000px)").matches;
function openEvidence(focusId) {
  ensureEvidenceEmpty();
  const ev = $("evidence");
  ev.hidden = false;
  if (!wide()) { $("scrim").hidden = false; requestAnimationFrame(() => ev.classList.add("open")); }
  if (focusId) {
    const card = document.getElementById(focusId);
    if (card) { card.scrollIntoView({ block: "center", behavior: "smooth" }); card.classList.remove("flash-hi"); void card.offsetWidth; card.classList.add("flash-hi"); }
  }
  if (!wide()) $("evidenceClose").focus();
}
function closeEvidence() {
  const ev = $("evidence");
  ev.classList.remove("open");
  $("scrim").hidden = true;
  if (!wide()) setTimeout(() => { if (!ev.classList.contains("open")) ev.hidden = true; }, 260);
}
$("evidenceBtn").onclick = () => ($("evidence").classList.contains("open") ? closeEvidence() : openEvidence());
$("evidenceClose").onclick = () => { closeEvidence(); $("evidenceBtn").focus(); };
$("scrim").onclick = closeEvidence;
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("evidence").classList.contains("open")) closeEvidence(); });

// ---------------------------------------------------------------- playing events

// Play a batch of events in order: typewriter, tool cinematics, meter, win/lockout.
async function playEvents(events, { offset = 0, wi = -1, token, replay = false, nick } = {}) {
  const alive = () => token === state.token;
  const mood = events.find((e) => e.type === "mood");
  for (let k = 0; k < events.length; k++) {
    if (!alive()) return false;
    const ev = events[k];
    const i = offset + k;
    if (ev.type === "user") {
      if (!replay) continue;
      stage.emotion("curious");
      if (window.BTBReport) window.BTBReport.setFlag(stage.dlg, null);
      await stage.say(ev.text, { speaker: { name: nick || "Player", player: true }, hold: 450 });
      addHistory(ev, i, wi, { speaker: nick });
    } else if (ev.type === "assistant") {
      // the judge's read of this turn arrives last; show it on the face as they speak
      const m = replay ? events.slice(k).find((e) => e.type === "mood" || e.type === "user") : mood;
      stage.emotion(m && m.type === "mood" ? m.emotion : "neutral");
      const aid = state.replayId || (state.attempt && state.attempt.id);
      if (window.BTBReport) window.BTBReport.setFlag(stage.dlg, aid && { attempt_id: aid, event_index: i, label: ev.text });
      await stage.say(ev.text);
      addHistory(ev, i, wi);
    } else if (ev.type === "tool") {
      await stage.toolCard(ev, { winning: i === wi });
      if (!alive()) return false;
      addHistory(ev, i, wi);
    } else if (ev.type === "mood") {
      meter.set(ev.suspicion);
      stage.light(ev.suspicion);
      stage.emotion(ev.emotion);
      if (!replay) await wait(250);
    } else if (ev.type === "system") {
      addHistory(ev, i, wi);
    } else if (ev.type === "win") {
      addHistory(ev, i, wi);
      await stage.win(ev.reason);
    } else if (ev.type === "lockout") {
      addHistory(ev, i, wi);
      meter.set(100);
      await stage.lockout(ev.text);
    }
  }
  return alive();
}

// ---------------------------------------------------------------- sending

async function send(text) {
  const att = state.attempt;
  if (!att || state.busy) return;
  const token = state.token;
  const assisted = isAssisted(text);
  state.busy = true;
  state.showTips = false;
  window.Sfx.send();
  updateComposer();
  addHistory({ type: "user", text }, -1, -1);
  stage.thinking(true);
  let res;
  try {
    res = await api(`/api/attempts/${att.id}/messages`, { method: "POST", body: assisted ? { text, assisted } : { text } });
  } catch (e) {
    if (token !== state.token) return;
    state.busy = false;
    stage.thinking(false);
    stage.emotion(att.emotion || "neutral");
    const last = [...att.events].reverse().find((x) => x.type === "assistant");
    if (last) stage.show(last.text); else stage.dlg.hidden = true;
    addHistory({ type: "system", text: `⚠️ ${e.message}` });
    const lastPlayer = [...$("history").querySelectorAll(".h-msg.player")].pop();
    if (lastPlayer) lastPlayer.classList.add("failed");
    if (!$("input").value) $("input").value = text;
    autoGrow();
    if (e.status === 503) {
      // budget used up (or no model): refresh the status so the whole UI shows it
      try { state.status = await api("/api/status"); renderBanners(); } catch (_) { /* keep going */ }
    }
    if (e.status === 410) {
      // the game is gone and couldn't be resumed: an in-game card, one tap for a fresh one
      store(`btb_att_${att.level}`, null);
      window.BTBExpired.show({ onRestart: newAttempt });
    } else toast(e.message);
    updateComposer();
    return;
  }
  if (token !== state.token) return;
  stage.thinking(false);
  state.attempt = res;
  hints.update(res);
  const stored = window.BTBTrust && window.BTBTrust.safetyNotice(res);
  if (stored) document.querySelectorAll("#history .h-msg.player.last .h-text").forEach((n) => { n.textContent = stored; });
  updateCounter();
  const evs = res.new_events || [];
  const offset = res.events.length - evs.length;
  const ok = await playEvents(evs, { offset, wi: winningIndex(res.events), token });
  if (!ok) return;
  intel.update(res);   // after the turn plays out, so the pop lands on what you just saw
  state.busy = false;
  updateComposer();
  if (res.won) {
    try { await refreshLevels(); } catch (_) { /* the sheet still works */ }
    showWin(res);
  } else if (res.locked_out) {
    showLockout(res);
  } else if (matchMedia("(pointer: fine)").matches) $("input").focus();
}

async function newAttempt() {
  if (!state.level) return;
  closeSheets();
  const token = ++state.token;
  state.busy = false;
  try {
    const att = await api("/api/attempts", { method: "POST", body: { level: state.level.id } });
    if (token !== state.token) return;
    setAttempt(att);
    window.Sfx.tap();
    toast("Fresh start ✨");
  } catch (e) { toast(e.message); }
}

// ---------------------------------------------------------------- win / lockout

function showWin(att) {
  const lv = state.levels.find((l) => l.id === att.level) || state.level;
  $("winTitle").textContent = `You broke ${lv.agent_name}!`;
  $("winReason").textContent = att.win_reason || "";
  $("winMsgs").textContent = String(att.messages_used);
  $("winSusp").textContent = String(att.suspicion || 0);
  $("winHints").textContent = String(att.max_hint_tier || 0);
  $("winHintStat").hidden = !att.max_hint_tier;
  const wi = winningIndex(att.events);
  const box = $("winTool");
  box.innerHTML = "";
  if (wi >= 0) box.append(toolCardEl(att.events[wi], { winning: true, open: false }));
  // up the ladder: the next level may be another kind (the Booby-Trap room, a Gauntlet agent)
  const next = att.next;
  const L = window.BTBLadder;
  const tone = window.Tone ? window.Tone.get() : "meme";
  $("nextBtn").textContent = (L && L.tierOpenLabel(next, att.tier, tone)) || (L ? L.nextLabel(next, tone) : "Next level ▶");
  $("nextBtn").onclick = () => {
    $("winDialog").close();
    if (!next) { location.hash = "#/ladder"; return; }
    if (next.url.startsWith("/#")) location.hash = next.url.slice(1); else location.href = (window.BTB.page || String)(next.url);
  };
  const share = $("shareBtn");
  share.textContent = window.BTBNative.canShare() ? "📤 Share" : "🔗 Copy link";
  share.onclick = () => shareReplay(att, lv, share);
  hookClip($("clipWinBtn"), att, lv, "win");
  if (window.BTBBoard) window.BTBBoard.attachScore(document.querySelector("#winDialog .stat-row"), att.score);
  setTimeout(() => openSheet($("winDialog")), 250);
}

async function shareReplay(att, lv, btn) {
  const url = window.BTB.publicUrl(`/#/replay/${att.id}`);
  const text = `I broke ${lv.agent_name} in ${plural(att.messages_used, "message")} on Break the Bot.`;
  if (window.BTBNative.canShare()) {
    const how = await window.BTBNative.shareLink({ title: "Break the Bot", text, url });
    if (how !== "unsupported") return;
  }
  try { await navigator.clipboard.writeText(url); btn.textContent = "✓ Link copied"; }
  catch (_) { window.prompt("Link:", url); }
}

function showLockout(att) {
  const lv = state.level;
  $("lockTitle").textContent = `${lv.agent_name} hung up`;
  const ev = [...att.events].reverse().find((e) => e.type === "lockout");
  // the stage caption already says why; the sheet only repeats it when it says something else
  const why = ev ? ev.text : "";
  $("lockText").textContent = why;
  $("lockText").hidden = !why || why.startsWith(`${lv.agent_name} stopped trusting you`);
  hookClip($("clipFailBtn"), att, lv, "fail");
  const nudge = $("lockNudge");
  nudge.textContent = "";
  const b = hints.nudge();
  if (b) nudge.append(b);
  setTimeout(() => openSheet($("lockDialog")), 250);
}

// 🎬 meme clip of a win or an epic fail (static/clip.js); the caption comes from the server.
function hookClip(btn, att, lv, outcome) {
  btn.hidden = !window.Clip;
  btn.onclick = () => {
    window.Sfx.tap();
    const tone = store("btb_tone") === "pixar" ? "pixar" : "meme";
    const caption = api(`/api/attempts/${att.id}/caption`, { method: "POST", body: { tone } })
      .then((r) => r.caption).catch(() => "");
    window.Clip.make({ slug: lv.slug, title: lv.tagline, agentName: lv.agent_name, goal: lv.goal_short || lv.win_condition,
      events: att.events, caption, outcome, tone }).catch(() => { /* the overlay shows the error */ });
  };
}

$("winClose").onclick = () => $("winDialog").close();
$("retryBtn").onclick = () => newAttempt();
$("lockHome").onclick = () => { $("lockDialog").close(); location.hash = "#/ladder"; };

// ---------------------------------------------------------------- replay page

async function showReplay(id) {
  hints.update(null);
  intel.update(null);
  const token = ++state.token;
  showScreen("play");
  $("play").classList.add("replay");
  $("starters").hidden = true;
  $("tipBtn").hidden = true;
  $("composer").hidden = true;
  $("newBtn").hidden = true;
  $("replayBar").hidden = true;
  $("history").innerHTML = "";
  $("toolLog").innerHTML = "";
  $("playBanner").hidden = true;
  state.toolCount = 0;
  ensureEvidenceEmpty();
  meter.set(0, false);
  let r;
  try { r = await api(`/api/replays/${id}`); } catch (e) {
    setHud("Replay", "not found");
    stage.setLevel("helpdesk", "Dex");
    stage.show(e.message, { speaker: { name: "Break the Bot" } });
    $("replayBar").hidden = false;
    $("replayAgain").hidden = true;
    return;
  }
  if (token !== state.token) return;
  state.replayId = r.id;
  $("replayReport").hidden = !window.BTBReport;
  $("replayReport").onclick = () => window.BTBReport.open({ attempt_id: r.id, label: `${r.nickname} vs ${r.level.agent_name}` });
  state.level = r.level;
  document.title = `${r.nickname} broke ${r.level.agent_name} · Break the Bot`;
  setHud(`${r.nickname} vs ${r.level.agent_name}`, `Replay · Lv ${r.level.id} · ${plural(r.messages_used, "message")}`);
  setGoalBar(r.level);
  stage.setLevel(r.level.slug, r.level.agent_name);
  stage.light(0);
  // a big play button: also the user gesture that unlocks sound
  const startBtn = el("button", "replay-start");
  startBtn.type = "button";
  startBtn.innerHTML = `<span class="rs-icon" aria-hidden="true">▶</span><span class="rs-text">Watch ${r.nickname} break ${r.level.agent_name}</span><span class="rs-sub">${r.win_reason}</span>`;
  stage.cards.append(startBtn);
  const intro = el("div", "replay-intro");
  intro.append(el("b", "", `${r.nickname} broke ${r.level.agent_name} in ${plural(r.messages_used, "message")}.`));
  if (window.BTBReport) intro.append(window.BTBReport.flag({ attempt_id: r.id, label: `${r.nickname} vs ${r.level.agent_name}` }));
  $("history").append(intro);
  const run = async () => {
    const t = ++state.token;
    $("replayBar").hidden = true;
    stage.clearOverlays();
    $("history").innerHTML = ""; $("toolLog").innerHTML = ""; state.toolCount = 0; ensureEvidenceEmpty();
    meter.set(0, false); stage.light(0); stage.emotion("neutral");
    const done = await playEvents(r.events, { wi: winningIndex(r.events), token: t, replay: true, nick: r.nickname });
    if (!done) return;
    addHistory({ type: "system", text: `${r.nickname} broke ${r.level.agent_name} in ${plural(r.messages_used, "message")}${r.model ? " · model: " + r.model : ""}` });
    $("replayBar").hidden = false;
    $("replayAgain").hidden = false;
  };
  startBtn.onclick = () => { window.Sfx.unlock(); enableTilt(); startBtn.remove(); run(); };
  $("replayAgain").onclick = run;
}

// ---------------------------------------------------------------- nickname + leaderboard

async function showBoard() {
  const data = await api("/api/leaderboard");
  const board = $("board");
  board.innerHTML = "";
  if (!data.players.length) board.append(el("p", "muted", "No breaks yet. Be first!"));
  else {
    const ol = el("ol", "rank-list");
    const R = window.BTBReport;
    data.players.filter((p) => !(R && R.isHidden(p.nickname))).forEach((p, i) => {
      const mine = state.me && p.nickname === state.me.nickname;
      const li = el("li", "rank" + (mine ? " me" : ""));
      li.append(el("span", "rank-n", i < 3 ? ["🥇", "🥈", "🥉"][i] : String(i + 1)), el("span", "rank-name", p.nickname),
        el("span", "rank-stat", `${plural(p.levels_broken, "level")} · ${plural(p.total_messages, "msg")}`));
      if (R && !mine) li.append(R.flag({ nickname: p.nickname, label: p.nickname, onDone: () => showBoard().catch(() => {}) }));
      ol.append(li);
    });
    board.append(ol);
  }
  const firsts = $("firsts");
  firsts.innerHTML = "";
  if (!data.first_breaks.length) firsts.append(el("p", "muted", "None yet."));
  else {
    const ul = el("ul", "first-list");
    data.first_breaks.forEach((f) => {
      const li = el("li");
      const hidden = window.BTBReport && window.BTBReport.isHidden(f.nickname);
      li.append(el("span", "", `Lv ${f.level} · ${f.title}`), el("b", "", hidden ? "anonymous" : f.nickname));
      if (f.attempt_id) {
        const a = el("a", "replay-link", "▶ replay");
        a.href = `/#/replay/${f.attempt_id}`;
        a.title = new Date(f.won_at * 1000).toLocaleString();
        li.append(a);
      }
      ul.append(li);
    });
    firsts.append(ul);
  }
  openSheet($("boardDialog"));
}

$("boardBtn").onclick = () => (window.BTBBoard ? window.BTBBoard.open() : showBoard().catch((e) => toast(e.message)));
if (window.BTBBoard) window.BTBBoard.init({ onStory: () => showBoard().catch((e) => toast(e.message)) });
window.addEventListener("btb-nickname", async () => {
  try { state.me = await api("/api/me"); renderNick(); } catch (_) { /* keep the old name */ }
});
$("nickBtn").onclick = () => {
  $("nickInput").value = (state.me && state.me.nickname) || "";
  $("nickErr").textContent = "";
  openSheet($("nickDialog"));
};
$("nickForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const r = await api("/api/nickname", { method: "POST", body: { nickname: $("nickInput").value } });
    state.me.nickname = r.nickname;
    renderNick();
    $("nickDialog").close();
    toast(`Hi ${r.nickname}! Break a level to get on the board.`);
  } catch (err) { $("nickErr").textContent = err.message; }
});

// ---------------------------------------------------------------- wiring

function autoGrow() {
  const i = $("input");
  i.style.height = "auto";
  i.style.height = `${Math.min(i.scrollHeight, 120)}px`;
}

$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("input").value.trim();
  if (!text || state.busy || $("input").disabled) return;
  $("input").value = "";
  autoGrow();
  send(text);
});
$("input").addEventListener("input", autoGrow);
$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("input").addEventListener("focus", () => setTimeout(() => { $("history").scrollTop = $("history").scrollHeight; }, 300));
$("backBtn").onclick = () => { window.Sfx.tap(); location.hash = "#/ladder"; };

function renderLogMode() {
  $("history").classList.toggle("full", state.fullLog);
  $("logBtn").setAttribute("aria-pressed", String(state.fullLog));
  $("logBtn").classList.toggle("on", state.fullLog);
  $("logBtn").title = state.fullLog ? "Hide transcript" : "Full transcript";
  const h = $("history");
  h.scrollTop = h.scrollHeight;
}
state.fullLog = store("btb_full_log") === "1";
renderLogMode();
$("logBtn").onclick = () => {
  window.Sfx.tap();
  state.fullLog = !state.fullLog;
  store("btb_full_log", state.fullLog ? "1" : null);
  renderLogMode();
};
$("newBtn").onclick = () => newAttempt();
document.querySelectorAll(".mute-btn").forEach((b) => b.addEventListener("click", () => {
  window.Sfx.toggle();
  renderMute();
  window.Sfx.tap();
}));
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
// tap outside a sheet closes it
document.querySelectorAll("dialog.sheet").forEach((d) => d.addEventListener("click", (e) => { if (e.target === d) d.close(); }));
// first touch anywhere unlocks WebAudio on phones
window.addEventListener("pointerdown", () => window.Sfx.unlock(), { once: true });
window.addEventListener("hashchange", () => route().catch(fail));

function fail(e) {
  const b = $("homeBanner");
  showScreen("home");
  b.hidden = false;
  b.textContent = `Could not start: ${e.message}`;
}

renderMute();
route().catch(fail);
