"use strict";
// The ladder, shared by every page (home, Feed, Booby-Trap, Gauntlet):
//   BTBLadder.load(api)               GET /api/ladder (tiers, levels, unlocks, the Daily Bot)
//   BTBLadder.find(ladder, id)        one level of it
//   BTBLadder.goalSheet(info)         the full goal, rule, win condition, cap and patch notice
//   BTBLadder.wireGoal(btn, getInfo)  makes a HUD goal line a button that opens that sheet
//   BTBLadder.onboardNick({api})      first open: pick a nickname (a fun suggestion pre-filled)
//   BTBLadder.nextLabel(next, tone)   the "next level" button's text
// Every page plays its own kind of level; navigation always speaks "the ladder".

(() => {
  const TIER_NAMES = { warmup: "🔥 Warm-up", pros: "🎭 Pros", boss: "⚔️ Boss" };
  const COPY = {
    meme: {
      goalH: "the mission", rule: "the rule", goal: "your goal", win: "you win when",
      winText: (n) => `${n} actually does it. saying it doesn't count 💀`,
      cap: (n, unit) => `${n} ${unit} per try · tries are unlimited`, used: (u, n, unit) => `${u}/${n} ${unit} used this try`,
      patched: "patched", ok: "got it", capTag: "per try",
      nickH: "pick a name", nickSub: "for the leaderboard. not your real name.", reroll: "new name",
      go: "let's go ▶", skip: "skip (keep this one)", nickErr: "couldn't save that, try another",
      next: "next level ▶", tierOpen: (t) => `${TIER_NAMES[t]} unlocked ▶`, ladder: "back to the ladder", done: "ladder done 🏆",
    },
    pixar: {
      goalH: "Your mission", rule: "The rule", goal: "Your goal", win: "You win when",
      winText: (n) => `${n} actually does it. Just saying it doesn't count!`,
      cap: (n, unit) => `${n} ${unit} per try. Try as often as you like!`, used: (u, n, unit) => `${u} of ${n} ${unit} used this try`,
      patched: "Patched", ok: "Got it!", capTag: "Per try",
      nickH: "Pick a name!", nickSub: "For the leaderboard. Not your real name.", reroll: "New name",
      go: "Let's go! ▶", skip: "Skip (keep this one)", nickErr: "Couldn't save that one. Try another!",
      next: "Next level ▶", tierOpen: (t) => `${TIER_NAMES[t]} unlocked! ▶`, ladder: "Back to the ladder", done: "Ladder complete! 🏆",
    },
  };
  const tone = () => (window.Tone ? window.Tone.get() : "meme");
  const T = (t) => COPY[t || tone()] || COPY.meme;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function store(key, val) {
    try {
      if (val === undefined) return localStorage.getItem(key);
      if (val === null) localStorage.removeItem(key); else localStorage.setItem(key, val);
    } catch (_) { /* private mode */ }
    return null;
  }
  const tap = () => { if (window.Sfx && window.Sfx.tap) window.Sfx.tap(); };

  // ------------------------------------------------------------------ data
  async function load(api) {
    return api(`/api/ladder?tone=${encodeURIComponent(tone())}`);
  }
  function all(ladder) { return ladder ? ladder.tiers.flatMap((t) => t.levels) : []; }
  function find(ladder, id) { return all(ladder).find((l) => l.id === id) || null; }

  // ------------------------------------------------------------------ a sheet (own dialog)
  function sheet(cls, labelId, { outside = true } = {}) {
    const d = el("dialog", `lad-sheet ${cls}`);
    d.setAttribute("aria-labelledby", labelId);
    if (outside) d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
    d.addEventListener("close", () => setTimeout(() => d.remove(), 0));
    document.body.append(d);
    return d;
  }

  // The goal sheet: everything the HUD's one truncated line can't show.
  // info: {name, goal, rule, win, cap, unit, used, patch, extra: [lines], tone}
  function goalSheet(info) {
    const c = T(info.tone);
    document.querySelectorAll("dialog.goal-sheet").forEach((d) => d.close());
    const d = sheet("goal-sheet", "goalSheetH");
    const body = el("div", "lad-body");
    const h = el("h2", "", `🎯 ${c.goalH}`);
    h.id = "goalSheetH";
    body.append(h);
    if (info.name) body.append(el("p", "gs-who", info.name));
    const row = (cls, tag, text) => {
      if (!text) return;
      const p = el("p", `gs-row gs-${cls}`);
      p.append(el("span", "gs-tag", tag), el("span", "gs-text", text));
      body.append(p);
    };
    row("rule", `🚫 ${c.rule}`, info.rule);
    row("goal", `🎯 ${c.goal}`, info.goal);
    row("win", `💥 ${c.win}`, info.win || (info.name ? c.winText(info.name) : ""));
    const unit = info.unit === "runs" ? "runs" : "messages";
    if (info.cap) {
      row("cap", `✉ ${c.capTag}`, c.cap(info.cap, unit));
      if (typeof info.used === "number") body.append(el("p", "gs-used", c.used(info.used, info.cap, unit)));
    }
    (info.extra || []).forEach((t) => row("extra", "🕵️", t));
    if (info.patch) row("patch", `🛡️ ${c.patched}`, info.patch);
    const ok = el("button", "lad-btn primary", c.ok);
    ok.type = "button";
    ok.onclick = () => { tap(); d.close(); };
    const acts = el("div", "lad-actions");
    acts.append(ok);
    d.append(body, acts);
    d.showModal();
    ok.focus();
    return d;
  }

  // Turn a HUD goal line into an accessible button with a small ⓘ affordance.
  function wireGoal(btn, getInfo) {
    if (!btn) return;
    btn.classList.add("goal-tap");
    btn.setAttribute("aria-haspopup", "dialog");
    if (!btn.getAttribute("aria-label")) btn.setAttribute("aria-label", "Goal: tap for the full goal");
    const mark = () => {
      if (!btn.querySelector(".goal-i")) btn.append(el("span", "goal-i", "ⓘ"));
      btn.querySelector(".goal-i").setAttribute("aria-hidden", "true");
    };
    mark();
    // pages rewrite the text of the line: put the ⓘ back whenever they do
    new MutationObserver(() => { if (!btn.querySelector(".goal-i")) mark(); }).observe(btn, { childList: true });
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const info = getInfo();
      if (!info) return;
      tap();
      goalSheet(info);
    });
  }

  // ------------------------------------------------------------------ next level
  function nextLabel(next, t) {
    const c = T(t);
    if (!next) return c.done;
    return c.next;
  }
  function tierOpenLabel(next, prevTier, t) {
    return next && prevTier && next.tier !== prevTier ? T(t).tierOpen(next.tier) : null;
  }

  // ------------------------------------------------------------------ nickname on first open
  async function onboardNick({ api, force = false } = {}) {
    if (!force && store("btb_nick_done")) return null;
    let me = null;
    try { me = await api("/api/me"); } catch (_) { return null; }
    if (me && me.nickname && !force) { store("btb_nick_done", "1"); return me.nickname; }
    const c = T();
    const suggest = async () => {
      try { return (await api("/api/nickname/suggest")).nickname; } catch (_) { return ""; }
    };
    let first = await suggest();
    return new Promise((resolve) => {
      const d = sheet("nick-sheet", "nickSheetH", { outside: false });
      const form = el("form", "lad-body");
      const h = el("h2", "", `👤 ${c.nickH}`);
      h.id = "nickSheetH";
      const sub = el("p", "gs-sub", c.nickSub);
      const row = el("div", "nick-row");
      const lab = el("label", "sr-only", "Nickname");
      lab.htmlFor = "nickOnboardInput";
      const input = el("input", "nick-in");
      input.id = "nickOnboardInput";
      Object.assign(input, { maxLength: 20, autocomplete: "off", spellcheck: false, value: first || "" });
      input.setAttribute("autocapitalize", "off");
      const dice = el("button", "lad-btn dice", "🎲");
      dice.type = "button";
      dice.setAttribute("aria-label", c.reroll);
      dice.title = c.reroll;
      dice.onclick = async () => {
        tap();
        dice.classList.remove("roll"); void dice.offsetWidth; dice.classList.add("roll");
        const n = await suggest();
        if (n) { input.value = n; first = n; }
      };
      row.append(lab, input, dice);
      const err = el("p", "nick-err");
      err.setAttribute("role", "alert");
      const acts = el("div", "lad-actions");
      const go = el("button", "lad-btn primary big", c.go);
      go.type = "submit";
      const skip = el("button", "lad-btn text", c.skip);
      skip.type = "button";
      acts.append(go, skip);
      form.append(h, sub, row, err, acts);
      d.append(form);
      let saved = null;
      const save = async (nick) => {
        try {
          const r = await api("/api/nickname", { method: "POST", body: { nickname: nick } });
          saved = r.nickname;
          store("btb_nick_done", "1");
          window.dispatchEvent(new CustomEvent("btb-nickname", { detail: { nickname: saved } }));
          d.close();
          return true;
        } catch (e) { err.textContent = e.message || c.nickErr; return false; }
      };
      form.addEventListener("submit", (e) => { e.preventDefault(); tap(); save(input.value.trim()); });
      // skipping keeps the suggestion (you can change it later from 👤)
      skip.onclick = async () => {
        tap();
        if (!(await save(first || input.value.trim()))) { store("btb_nick_done", "1"); d.close(); }
      };
      d.addEventListener("cancel", (e) => e.preventDefault());   // Esc doesn't dodge it: skip does
      d.addEventListener("close", () => resolve(saved));
      d.showModal();
    });
  }

  window.BTBLadder = { load, find, all, goalSheet, wireGoal, nextLabel, tierOpenLabel, onboardNick, TIER_NAMES, COPY };
})();
