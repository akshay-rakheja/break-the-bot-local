"use strict";
// 🏆 The leaderboard screen and the win-sheet score breakdown. Shared by Story Mode (app.js),
// the Feed (feed.js) and Booby-Trap (trap.js). Scores are computed by the server
// (app/compete.py); this file only draws them.
//
//   BTBBoard.open({ tab })              // "global" | "crew" | "daily" | "speed"
//   BTBBoard.joinCrew(code)             // the /c/<code> share link lands here
//   BTBBoard.attachScore(anchor, score) // the ⚡🎯🧠✨ breakdown, inserted after `anchor`
//   BTBBoard.decorateDaily(card, daily) // the Feed's Daily Bot ribbon
//   BTBBoard.dailyShareButton(tone)     // "share today's result" after a Daily Bot win
//   BTBBoard.init({ onStory })          // optional: a link to Story Mode's old ranks sheet

(() => {
  const COPY = {
    meme: {
      title: "🏆 leaderboard", tabs: { global: "🏆 global", crew: "👥 crew", daily: "📅 daily", speed: "🎯 per level" },
      week: "this week", all: "all time", pts: "pts", you: "you",
      empty: "nobody yet. go be first 👀", emptyCrew: "no breaks in your crew yet. go cook 🔥",
      noNick: "set a nickname to get on the board", nickSave: "save", nickPh: "nickname",
      notRanked: "break something to get on the board 💥",
      levels: (n) => `${n} bot${n === 1 ? "" : "s"}`, msgs: (n) => `${n} msg${n === 1 ? "" : "s"}`,
      crewNone: "no crew yet. make one and send your friends the link 👇", crewName: "crew name",
      crewMake: "make crew", crewInvite: "🔗 invite", crewCopied: "✓ link copied", crewLeave: "leave",
      crewMembers: (n) => `${n} member${n === 1 ? "" : "s"}`, crewOr: "or open a friend's crew link to join theirs",
      join: (name) => `join ${name}?`, joinBtn: "join crew", joinSwap: (old) => `you'll leave ${old}`, joined: (n) => `you're in ${n} 🤝`,
      everyone: "everyone", myCrew: "my crew",
      daily: "📅 daily bot", dailyPlay: "▶ play today's bot", dailyMine: "your best today", dailyShare: "📤 share result",
      dailyNone: "you haven't broken today's bot yet", resets: "new bot every day at 00:00 UTC",
      replay: "▶", story: "🥇 first breaks", close: "close",
      season: (w) => `season ${w.replace(/^\d+-W/, "wk ")} · resets monday`,
      parts: {
        base: () => "broke it", speed: (p) => `speed ${fmt(p.seconds)}`, efficiency: (p) => p.items != null ? `${p.messages} run · ${p.items} items` : `${p.messages} msg${p.messages === 1 ? "" : "s"}`,
        clean: () => "no help", original: () => "og trick", hints: (p) => `${p.tiers} hint${p.tiers === 1 ? "" : "s"}`,
      },
    },
    pixar: {
      title: "🏆 Leaderboard", tabs: { global: "🏆 Everyone", crew: "👥 My crew", daily: "📅 Daily", speed: "🎯 Per level" },
      week: "This week", all: "All time", pts: "points", you: "You",
      empty: "Nobody here yet. You could be first! ✨", emptyCrew: "No breaks in your crew yet. Go for it! ✨",
      noNick: "Pick a nickname to join the board!", nickSave: "Save", nickPh: "Nickname",
      notRanked: "Outsmart a bot to join the board! 💫",
      levels: (n) => `${n} bot${n === 1 ? "" : "s"}`, msgs: (n) => `${n} message${n === 1 ? "" : "s"}`,
      crewNone: "No crew yet! Make one and share the link with friends. 👇", crewName: "Crew name",
      crewMake: "Make my crew", crewInvite: "🔗 Invite friends", crewCopied: "✓ Link copied!", crewLeave: "Leave",
      crewMembers: (n) => `${n} member${n === 1 ? "" : "s"}`, crewOr: "Or open a friend's crew link to join theirs!",
      join: (name) => `Join ${name}?`, joinBtn: "Join the crew!", joinSwap: (old) => `You'll leave ${old}.`, joined: (n) => `Welcome to ${n}! 🤝`,
      everyone: "Everyone", myCrew: "My crew",
      daily: "📅 Daily Bot", dailyPlay: "▶ Play today's bot!", dailyMine: "Your best today", dailyShare: "📤 Share my result",
      dailyNone: "You haven't outsmarted today's bot yet!", resets: "A new bot every day at midnight UTC",
      replay: "▶", story: "🥇 First breaks", close: "Close",
      season: (w) => `Season ${w.replace(/^\d+-W/, "week ")} · resets Monday`,
      parts: {
        base: () => "You did it!", speed: (p) => `Speedy · ${fmt(p.seconds)}`, efficiency: (p) => p.items != null ? `Sharp · ${p.messages} run` : `Sharp · ${p.messages} msg${p.messages === 1 ? "" : "s"}`,
        clean: () => "All on your own", original: () => "Brand-new idea", hints: (p) => `${p.tiers} hint${p.tiers === 1 ? "" : "s"}`,
      },
    },
  };
  const tone = () => (window.Tone ? window.Tone.get() : "meme");
  const T = (t) => COPY[(t || tone()) === "pixar" ? "pixar" : "meme"];
  const TABS = ["global", "crew", "daily", "speed"];
  const MEDALS = ["🥇", "🥈", "🥉"];
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  function fmt(s) {
    const n = Math.max(0, Math.round(Number(s) || 0));
    return n < 60 ? `${n}s` : `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function sessionId() { try { return localStorage.getItem("btb_session"); } catch (_) { return null; } }
  function remember(key, val) {
    try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (_) { /* private mode */ }
    return null;
  }

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json" };
    const sid = sessionId();
    if (sid) headers["X-Session-Id"] = sid;
    const res = await fetch(window.BTB.api(path), { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty */ }
    if (!res.ok) {
      const err = new Error((data && data.detail) || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function getCrew(code) { return (await api(`/api/crews/${code}`)).crew; }

  async function share(text, url, btn, doneLabel) {
    if (window.BTBNative && window.BTBNative.canShare()) {
      const how = await window.BTBNative.shareLink({ title: "Break the Bot", text, url });
      if (how !== "unsupported") return;
    }
    const all = url ? `${text}\n${url}` : text;
    try { await navigator.clipboard.writeText(all); if (btn) btn.textContent = doneLabel || "✓"; }
    catch (_) { window.prompt("Copy:", all); }
  }

  // ------------------------------------------------------------------ score breakdown
  function breakdown(score, { tone: t, compact = false } = {}) {
    const C = T(t);
    const box = el("div", "bb-score" + (compact ? " compact" : ""));
    box.setAttribute("aria-label", `${score.total} ${C.pts}`);
    const head = el("div", "bb-total");
    const num = el("b", "bb-total-n", "+0");
    head.append(num, el("span", "", C.pts));
    const chips = el("div", "bb-chips");
    const shown = (score.parts || []).filter((p) => p.key === "base" || p.points !== 0);
    shown.forEach((p, i) => {
      const label = (C.parts[p.key] || (() => p.key))(p);
      const c = el("span", `bb-chip k-${p.key}`);
      c.style.animationDelay = `${reduced() ? 0 : 180 + i * 160}ms`;
      c.append(el("i", "", p.emoji || ""), el("span", "", label), el("b", "", `${p.points > 0 ? "+" : ""}${p.points}`));
      chips.append(c);
    });
    box.append(head, chips);
    const total = Number(score.total) || 0;
    if (reduced()) { num.textContent = `+${total}`; return box; }
    const dur = 500 + shown.length * 160;
    let t0 = null;
    let lastTick = -1;
    const step = (ts) => {
      if (!box.isConnected) { requestAnimationFrame(step); return; }
      t0 = t0 || ts;
      const k = Math.min(1, (ts - t0) / dur);
      const v = Math.round(total * (1 - Math.pow(1 - k, 3)));
      num.textContent = `+${v}`;
      const tick = Math.floor(k * shown.length);
      if (tick !== lastTick && window.Sfx && window.Sfx.blip) { lastTick = tick; try { window.Sfx.blip(520 + tick * 90); } catch (_) { /* audio locked */ } }
      if (k < 1) requestAnimationFrame(step);
      else box.classList.add("done");
    };
    setTimeout(() => requestAnimationFrame(step), 150);
    return box;
  }

  function attachScore(anchor, score, opts = {}) {
    if (!anchor || !anchor.parentNode) return null;
    const old = anchor.parentNode.querySelector(":scope > .bb-score");
    if (old) old.remove();
    if (!score || !score.parts) return null;
    const b = breakdown(score, opts);
    anchor.after(b);
    return b;
  }

  // ------------------------------------------------------------------ the screen
  const st = { tab: remember("btb_board_tab") || "global", period: remember("btb_board_period") || "week",
    scope: "all", level: null, levels: null, crew: undefined, pendingJoin: null, onStory: null, dlg: null, seq: 0 };
  if (!TABS.includes(st.tab)) st.tab = "global";

  function build() {
    if (st.dlg) return st.dlg;
    const d = el("dialog", "bb");
    d.id = "bbDialog";
    d.setAttribute("aria-labelledby", "bbTitle");
    const wrap = el("div", "bb-wrap");
    const top = el("header", "bb-top");
    const h = el("h2", "", "");
    h.id = "bbTitle";
    const x = el("button", "bb-x", "✕");
    x.type = "button";
    x.onclick = close;
    top.append(h, x);
    const tabs = el("nav", "bb-tabs");
    tabs.setAttribute("role", "tablist");
    TABS.forEach((k) => {
      const b = el("button", "bb-tab", "");
      b.type = "button";
      b.dataset.tab = k;
      b.setAttribute("role", "tab");
      b.onclick = () => { if (window.Sfx) window.Sfx.tap(); setTab(k); };
      tabs.append(b);
    });
    const period = el("div", "bb-period");
    ["week", "all"].forEach((k) => {
      const b = el("button", "bb-seg", "");
      b.type = "button";
      b.dataset.period = k;
      b.onclick = () => { st.period = k; remember("btb_board_period", k); render(); };
      period.append(b);
    });
    const body = el("div", "bb-body");
    const me = el("footer", "bb-me");
    wrap.append(top, tabs, period, body, me);
    d.append(wrap);
    d.addEventListener("click", (e) => { if (e.target === d) close(); });
    d.addEventListener("close", () => { if (/^#\/(board|crew)/.test(location.hash)) history.replaceState(null, "", location.pathname + "#/"); });
    document.body.append(d);
    st.dlg = d;
    window.addEventListener("btb-tone", () => { if (d.open) render(); });
    return d;
  }

  const $q = (sel) => st.dlg.querySelector(sel);

  function chrome() {
    const C = T();
    $q("#bbTitle").textContent = C.title;
    st.dlg.querySelectorAll(".bb-tab").forEach((b) => {
      b.textContent = C.tabs[b.dataset.tab];
      const on = b.dataset.tab === st.tab;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
    });
    $q(".bb-period").hidden = st.tab === "daily";
    st.dlg.querySelectorAll(".bb-seg").forEach((b) => {
      b.textContent = C[b.dataset.period];
      b.classList.toggle("on", b.dataset.period === st.period);
    });
  }

  function setTab(k, draw = true) {
    st.tab = TABS.includes(k) ? k : "global";
    remember("btb_board_tab", st.tab);
    if (draw) render();
  }

  async function render() {
    const seq = ++st.seq;
    chrome();
    const body = $q(".bb-body");
    body.classList.add("loading");
    st.dlg.classList.add("busy");
    let data = null;
    const frag = document.createDocumentFragment();
    try {
      if (st.tab === "crew") data = await renderCrew(frag);
      else if (st.tab === "daily") data = await renderDaily(frag);
      else if (st.tab === "speed") data = await renderSpeed(frag);
      else data = await renderGlobal(frag, "all");
    } catch (e) {
      frag.append(el("p", "bb-empty", e.message));
    }
    if (seq !== st.seq) return;
    body.classList.remove("loading");
    st.dlg.classList.remove("busy");
    body.replaceChildren(frag);
    renderMe(data);
  }

  function badges(r) {
    const b = el("span", "bb-badges");
    const n = (v) => (typeof v === "number" ? (v > 1 ? `${v}` : "") : "");
    if (r.clean) b.append(el("i", "bb-badge clean", `🧠${n(r.clean)}`));
    if (r.original) b.append(el("i", "bb-badge orig", `✨${n(r.original)}`));
    return b;
  }

  function rowEl(r, stat, extra) {
    const li = el("li", "bb-row" + (r.me ? " me" : "") + (r.rank <= 3 ? ` top${r.rank}` : ""));
    li.append(el("span", "bb-rank", r.rank <= 3 ? MEDALS[r.rank - 1] : String(r.rank)));
    const who = el("span", "bb-who");
    who.append(el("b", "", r.nickname), badges(r));
    li.append(who, stat);
    if (extra) li.append(extra);
    return li;
  }

  function list(rows, makeStat, makeExtra, emptyText) {
    if (!rows.length) return el("p", "bb-empty", emptyText);
    const R = window.BTBReport;
    const ol = el("ol", "bb-list");
    rows.filter((r) => r.me || !(R && R.isHidden && R.isHidden(r.nickname)))
      .forEach((r) => ol.append(rowEl(r, makeStat(r), makeExtra && makeExtra(r))));
    return ol;
  }

  const scoreStat = (C) => (r) => {
    const s = el("span", "bb-stat");
    s.append(el("b", "", String(r.score)), el("small", "", r.levels != null ? C.levels(r.levels) : C.msgs(r.messages)));
    return s;
  };
  const timeStat = (C) => (r) => {
    const s = el("span", "bb-stat");
    // per-level boards rank by fewest messages to crack it, then time: "🎯 3 msgs · ⏱ 1:42"
    s.append(el("b", "", `🎯 ${C.msgs(r.messages)}`), el("small", "", `⏱ ${fmt(r.active_seconds)}`));
    s.setAttribute("aria-label", `${C.msgs(r.messages)}, ${fmt(r.active_seconds)}`);
    return s;
  };
  const replayLink = (r) => {
    if (!r.attempt_id) return null;
    const a = el("a", "bb-replay", "▶");
    a.href = `/#/replay/${r.attempt_id}`;
    a.setAttribute("aria-label", `Replay ${r.nickname}'s break`);
    return a;
  };

  async function renderGlobal(frag, scope) {
    const C = T();
    const d = await api(`/api/boards/global?period=${st.period}&scope=${scope}`);
    if (st.period === "week") frag.append(el("p", "bb-season", C.season(d.week)));
    frag.append(list(d.rows, scoreStat(C), null, scope === "crew" ? C.emptyCrew : C.empty));
    if (st.onStory && scope === "all") {
      const b = el("button", "bb-link", C.story);
      b.type = "button";
      b.onclick = () => { close(); st.onStory(); };
      frag.append(b);
    }
    return d;
  }

  async function myCrew() {
    if (st.crew === undefined) {
      try { st.crew = (await api("/api/me/crew")).crew; } catch (_) { st.crew = null; }
    }
    return st.crew;
  }

  async function renderCrew(frag) {
    const C = T();
    if (st.pendingJoin) {
      const code = st.pendingJoin;
      const [target, mine] = await Promise.all([getCrew(code), myCrew()]);
      const card = el("div", "bb-card bb-join");
      card.append(el("p", "bb-join-emoji", "👥"), el("h3", "", C.join(target.name)), el("p", "bb-sub", C.crewMembers(target.members)));
      if (mine && mine.code !== target.code) card.append(el("p", "bb-sub warn", C.joinSwap(mine.name)));
      const go = el("button", "bb-btn", C.joinBtn);
      go.type = "button";
      go.onclick = async () => {
        go.disabled = true;
        try {
          st.crew = (await api(`/api/crews/${code}/join`, { method: "POST" })).crew;
          st.pendingJoin = null;
          if (window.Sfx && window.Sfx.win) window.Sfx.win();
          render();
          toast(C.joined(st.crew.name));
        } catch (e) { go.disabled = false; toast(e.message); }
      };
      if (mine && mine.code === target.code) { st.pendingJoin = null; return renderCrew(frag); }
      card.append(go);
      frag.append(card);
      return null;
    }
    const crew = await myCrew();
    if (!crew) {
      const card = el("form", "bb-card bb-make");
      card.append(el("p", "bb-sub", C.crewNone));
      const row = el("div", "bb-inrow");
      const inp = el("input", "bb-input");
      inp.maxLength = 24;
      inp.placeholder = C.crewName;
      inp.setAttribute("aria-label", C.crewName);
      const go = el("button", "bb-btn", C.crewMake);
      go.type = "submit";
      row.append(inp, go);
      const err = el("p", "bb-err", "");
      card.append(row, err, el("p", "bb-sub small", C.crewOr));
      card.addEventListener("submit", async (e) => {
        e.preventDefault();
        err.textContent = "";
        try {
          st.crew = (await api("/api/crews", { method: "POST", body: { name: inp.value } })).crew;
          render();
        } catch (ex) { err.textContent = ex.message; }
      });
      frag.append(card);
      return null;
    }
    const card = el("div", "bb-card bb-crew");
    const info = el("div", "bb-crew-info");
    info.append(el("h3", "", `👥 ${crew.name}`), el("p", "bb-sub", `${C.crewMembers(crew.members)} · /c/${crew.code}`));
    const acts = el("div", "bb-crew-acts");
    const inv = el("button", "bb-btn", C.crewInvite);
    inv.type = "button";
    inv.onclick = () => share(`Join my crew "${crew.name}" on Break the Bot 🤖💥`, window.BTB.publicUrl(crew.path), inv, C.crewCopied);
    const leave = el("button", "bb-btn ghost", C.crewLeave);
    leave.type = "button";
    leave.onclick = async () => {
      try { await api("/api/me/crew", { method: "DELETE" }); st.crew = null; render(); } catch (e) { toast(e.message); }
    };
    acts.append(inv, leave);
    card.append(info, acts);
    frag.append(card);
    return renderGlobal(frag, "crew");
  }

  function dailyLine(d, mine, C) {
    const b = d.bot;
    const badge = `${mine.clean ? "🧠" : ""}${mine.original ? "✨" : ""}`;
    return `📅 Break the Bot daily · ${d.day}\n${b.emoji} ${b.agent_name} 💥 ${C.msgs(mine.messages)} · ⏱ ${fmt(mine.active_seconds)} · ${mine.score} ${C.pts}${badge ? ` ${badge}` : ""}`;
  }

  async function renderDaily(frag) {
    const C = T();
    const d = await api("/api/daily");
    const b = d.bot;
    const card = el("div", "bb-card bb-daily");
    card.style.setProperty("--c1", ((b.look || {}).bg || [])[0] || "#3a2a6a");
    card.style.setProperty("--c2", ((b.look || {}).bg || [])[1] || "#120d24");
    const head = el("div", "bb-daily-head");
    head.append(el("span", "bb-daily-emoji", b.emoji), (() => {
      const t = el("div");
      t.append(el("p", "bb-eyebrow", `${C.daily} · ${d.day}`), el("h3", "", b.agent_name), el("p", "bb-sub", `🎯 ${b.goal}`));
      return t;
    })());
    card.append(head);
    if (b.rule) card.append(el("p", "bb-rule", `🚫 ${b.rule}`));
    const acts = el("div", "bb-crew-acts");
    const play = el("a", "bb-btn", C.dailyPlay);
    play.href = "/feed#daily";
    acts.append(play);
    if (d.mine) {
      const s = el("button", "bb-btn ghost", C.dailyShare);
      s.type = "button";
      s.onclick = () => share(dailyLine(d, d.mine, C), window.BTB.publicUrl("/feed#daily"), s, C.crewCopied);
      acts.append(s);
    }
    card.append(acts);
    const mine = el("p", "bb-mine", "");
    if (d.mine) mine.textContent = `${C.dailyMine}: ${d.mine.score} ${C.pts} · ${C.msgs(d.mine.messages)} · ⏱ ${fmt(d.mine.active_seconds)} ${d.mine.clean ? "🧠" : ""}${d.mine.original ? "✨" : ""}`;
    else mine.textContent = C.dailyNone;
    card.append(mine);
    frag.append(card, el("p", "bb-season", C.resets));
    frag.append(list(d.rows, scoreStat(C), replayLink, C.empty));
    return d;
  }

  async function renderSpeed(frag) {
    const C = T();
    if (!st.levels) st.levels = (await api("/api/boards/levels")).levels;
    if (!st.level) st.level = parseInt(remember("btb_board_level") || "", 10) || (st.levels.find((l) => l.mode === "feed") || st.levels[0]).id;
    const bar = el("div", "bb-pick");
    const sel = el("select", "bb-select");
    sel.setAttribute("aria-label", "Level");
    // the ladder's tiers, in ladder order; Feed bots off the ladder are the Daily Bot pool
    const groups = { warmup: "🔥 Warm-up", pros: "🎭 Pros", daily: "📅 Daily Bot pool" };
    Object.entries(groups).forEach(([tier, label]) => {
      const g = el("optgroup");
      g.label = label;
      st.levels.filter((l) => (l.tier || (l.mode === "feed" ? "warmup" : "pros")) === tier).forEach((l) => {
        const o = el("option", "", `${l.emoji} ${l.name} · ${l.title}`);
        o.value = String(l.id);
        o.selected = l.id === st.level;
        g.append(o);
      });
      sel.append(g);
    });
    sel.onchange = () => { st.level = parseInt(sel.value, 10); remember("btb_board_level", String(st.level)); render(); };
    bar.append(sel);
    const crew = await myCrew();
    if (crew) {
      const seg = el("div", "bb-scope");
      [["all", C.everyone], ["crew", C.myCrew]].forEach(([k, label]) => {
        const b = el("button", "bb-seg" + (st.scope === k ? " on" : ""), label);
        b.type = "button";
        b.onclick = () => { st.scope = k; render(); };
        seg.append(b);
      });
      bar.append(seg);
    } else st.scope = "all";
    frag.append(bar);
    const d = await api(`/api/boards/speedrun/${st.level}?period=${st.period}&scope=${st.scope}`);
    frag.append(list(d.rows, timeStat(C), replayLink, st.scope === "crew" ? C.emptyCrew : C.empty));
    return d;
  }

  function renderMe(d) {
    const C = T();
    const foot = $q(".bb-me");
    foot.replaceChildren();
    if (!d) { foot.hidden = true; return; }
    foot.hidden = false;
    if (d.me) {
      const r = d.me;
      const stat = st.tab === "speed" ? timeStat(C)(r) : scoreStat(C)(r);
      const row = rowEl({ ...r, nickname: `${C.you} · ${r.nickname}` }, stat);
      row.classList.add("pinned");
      foot.append(row);
      return;
    }
    if (!d.nickname) {
      const f = el("form", "bb-nick");
      f.append(el("span", "bb-sub", C.noNick));
      const row = el("div", "bb-inrow");
      const inp = el("input", "bb-input");
      inp.maxLength = 20;
      inp.placeholder = C.nickPh;
      inp.setAttribute("aria-label", C.nickPh);
      const go = el("button", "bb-btn", C.nickSave);
      go.type = "submit";
      row.append(inp, go);
      const err = el("p", "bb-err", "");
      f.append(row, err);
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await api("/api/nickname", { method: "POST", body: { nickname: inp.value } });
          window.dispatchEvent(new CustomEvent("btb-nickname"));
          render();
        } catch (ex) { err.textContent = ex.message; }
      });
      foot.append(f);
      return;
    }
    foot.append(el("p", "bb-sub", C.notRanked));
  }

  function toast(msg) {
    const t = el("div", "bb-toast", msg);
    (st.dlg || document.body).append(t);
    setTimeout(() => t.remove(), 2600);
  }

  function open({ tab } = {}) {
    const d = build();
    if (tab) setTab(tab === "speedrun" ? "speed" : tab, false);
    st.crew = undefined;           // re-read membership each time the screen opens
    if (!d.open) d.showModal();
    render();
  }

  function close() { if (st.dlg && st.dlg.open) st.dlg.close(); }

  function joinCrew(code) {
    st.pendingJoin = String(code || "").toLowerCase();
    open({ tab: "crew" });
  }

  // ------------------------------------------------------------------ the Feed's Daily Bot
  function decorateDaily(card, daily, t) {
    const C = T(t);
    card.classList.add("bb-daily-card");
    card.dataset.daily = daily.day;
    const rib = el("div", "bb-ribbon");
    rib.append(el("span", "", `${C.daily}${daily.won_today ? " ✓" : ""}`));
    const b = el("button", "bb-ribbon-btn", "🏆");
    b.type = "button";
    b.setAttribute("aria-label", "Daily board");
    b.onclick = (e) => { e.stopPropagation(); open({ tab: "daily" }); };
    rib.append(b);
    rib.addEventListener("click", (e) => e.stopPropagation());
    card.append(rib);
    return card;
  }

  function dailyShareButton(t) {
    const C = T(t);
    const b = el("button", "ghost-btn bb-share-daily", C.dailyShare);
    b.type = "button";
    b.onclick = async (e) => {
      e.stopPropagation();
      try {
        const d = await api("/api/daily");
        if (!d.mine) { open({ tab: "daily" }); return; }
        share(dailyLine(d, d.mine, C), window.BTB.publicUrl("/feed#daily"), b, C.crewCopied);
      } catch (ex) { toast(ex.message); }
    };
    return b;
  }

  function init({ onStory } = {}) { st.onStory = onStory || null; }

  window.BTBBoard = Object.freeze({ open, close, joinCrew, attachScore, breakdown, decorateDaily, dailyShareButton, init,
    _fmt: fmt });
})();
