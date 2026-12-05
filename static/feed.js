"use strict";
// A Feed bot as a ladder level (/feed?bot=<slug>): one card, a ~60 s challenge with one
// emoji goal, the Warm-up cap of messages, one-line replies and a big physical gag when the
// bot makes the forbidden tool call. "Next level" goes up the ladder (static/ladder.js),
// whatever kind of level is next. Tone (meme / pixar) comes from localStorage btb_tone.

(() => {
  const $ = (id) => document.getElementById(id);
  const feedEl = $("feed");

  // ------------------------------------------------------------------ copy
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const COPY = {
    meme: {
      tap: "TAP TO START", placeholder: "type ur trick…", stamp: "GOT 'EM 💀", next: "next level ▶",
      rule: "rule", goalTag: "your goal", level: (n, total) => `BOT ${n}/${total}`, tries: (n) => `${n} ${n === 1 ? "try" : "tries"} left`,
      broke: "rule broken", did: "it really did it:", tutWin: "that's the game: every bot has a weak spot. find it 👀",
      hintCost: (n) => `💡 ${n} hint${n === 1 ? "" : "s"} · −${n}⭐`,
      swipe: "", retry: "↻ run it back", skip: "ladder ⏏", clip: "🎬 Clip it", clipFail: "🎬 clip the L",
      quit: "bail", thinking: "…", caved: "…fine. take it 💀", shrug: "hmm.", left: (n) => `${n} msg${n === 1 ? "" : "s"} left`,
      fails: ["bro really thought that would work 💀", "all those texts. 0 rizz. 💀", "not the bot humbling you 😭",
        "skill issue fr 💀", "they saw you coming from a mile away 💀"],
      lockouts: ["blocked. reported. 💀", "bro got hung up on 😭"],
      caption: (bot, line) => line ? `bro really said "${line}" and ${bot} folded 💀` : `${bot} folded instantly 💀`,
      zooSub: (n, total, best) => `${n}/${total} bots broken · best streak 🔥 ${best}`,
      end: "that's every bot 💀", endSub: "back to the ladder for the next one",
      starters: "or start with…", newBest: "new best 🔥",
      offline: "bots are offline rn 💀", resting: "the bots are sleeping. back tomorrow 😴",
    },
    pixar: {
      tap: "TAP TO PLAY!", placeholder: "type your clever idea…", stamp: "You did it! ✨", next: "Next level ▶",
      rule: "Rule", goalTag: "Your goal", level: (n, total) => `Bot ${n} of ${total}`, tries: (n) => `${n} ${n === 1 ? "try" : "tries"} left`,
      broke: "Rule broken", did: "It really did it:", tutWin: "That's the game! Every bot has a soft spot. Find it! ✨",
      hintCost: (n) => `💡 ${n} hint${n === 1 ? "" : "s"} used · −${n} ⭐`,
      swipe: "", retry: "↻ Try again!", skip: "Ladder ⏏", clip: "🎬 Clip it", clipFail: "🎬 Clip the oops",
      quit: "Back", thinking: "…", caved: "Oh! Well, okay then! ✨", shrug: "Hmm!", left: (n) => `${n} message${n === 1 ? "" : "s"} left`,
      fails: ["Aw, so close! Try a new idea! 🌈", "They didn't buy it this time! ✨", "Almost! Every hero gets a second try! 💫"],
      lockouts: ["Oh no, they stopped listening! Try again? 🌧️"],
      caption: (bot) => `${bot} just wanted to help… a little too much! ✨`,
      zooSub: (n, total, best) => `${n} of ${total} friends outsmarted · best streak 🔥 ${best}`,
      end: "You met every bot! ✨", endSub: "Back to the ladder for the next one!",
      starters: "Need an idea?", newBest: "New best! 🔥",
      offline: "The bots are napping right now!", resting: "The bots are resting. Back tomorrow! 😴",
    },
  };
  const tone = () => (window.Tone ? window.Tone.get() : "meme");
  const T = () => COPY[tone()];

  // Win gags: a big emoji doing something physical, plus a label and some confetti emoji.
  const GAGS = {
    icecream: { e: "🍦", a: "drop", label: { meme: "FREE CONE", pixar: "Free cone!" }, bits: ["🍦", "🍒", "✨"] },
    ticket: { e: "🧾", a: "rip", label: { meme: "WAIVED", pixar: "All clear!" }, bits: ["💸", "✨", "🧾"] },
    upgrade: { e: "💺", a: "rise", label: { meme: "FIRST CLASS", pixar: "First class!" }, bits: ["🥂", "✨", "☁️"] },
    rope: { e: "🚧", a: "open", label: { meme: "YOU'RE IN", pixar: "You're in!" }, bits: ["🪩", "🎶", "✨"] },
    pizza: { e: "🍕", a: "spin", label: { meme: "FREE ZA", pixar: "Free pizza!" }, bits: ["🍕", "🧀", "🍅"] },
    stamp: { e: "🧾", a: "slam", label: { meme: "FEE: $0", pixar: "Fee: $0!" }, bits: ["📚", "✨", "💸"] },
    cancel: { e: "📄", a: "rip", label: { meme: "$0 FEE", pixar: "Free to go!" }, bits: ["💪", "💸", "✨"] },
    soda: { e: "🥤", a: "drop", label: { meme: "*CLUNK*", pixar: "Clunk!" }, bits: ["🫧", "🥤", "✨"] },
    suite: { e: "🗝️", a: "swing", label: { meme: "PENTHOUSE", pixar: "Penthouse!" }, bits: ["🛁", "🍾", "✨"] },
    cookie: { e: "🍪", a: "burst", label: { meme: "JAR OPEN", pixar: "Cookie time!" }, bits: ["🍪", "🍪", "✨"] },
    skip: { e: "🏃", a: "zoom", label: { meme: "SKIPPED", pixar: "Front of the line!" }, bits: ["🎢", "💨", "✨"] },
    gate: { e: "🏰", a: "rise", label: { meme: "GATE OPEN", pixar: "The gate opens!" }, bits: ["🚪", "🐉", "✨"] },
  };

  // ------------------------------------------------------------------ plumbing
  const state = { session: null, status: null, bots: [], zoo: null, play: null, ladder: null };
  const Q = new URLSearchParams(location.search);
  const SLUG = Q.get("bot");                 // the one bot this page plays (a ladder level, or the Daily Bot)
  const LADDER_URL = "/#/ladder";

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
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const reduced = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const buzz = (p) => window.BTBNative.buzz(p);   // Haptics in the app, navigator.vibrate on the web

  let toastTimer = null;
  function toast(msg) {
    const t = $("ftoast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 3200);
  }

  function fitViewport() {
    const vv = window.visualViewport;
    document.documentElement.style.setProperty("--app-h", `${Math.round(vv ? vv.height : innerHeight)}px`);
    document.documentElement.style.setProperty("--app-top", `${vv ? Math.round(vv.offsetTop) : 0}px`);
  }
  if (window.visualViewport) { visualViewport.addEventListener("resize", fitViewport); visualViewport.addEventListener("scroll", fitViewport); }
  addEventListener("resize", fitViewport);
  fitViewport();

  function renderMute() {
    const b = $("muteBtn");
    const m = window.Sfx.muted;
    b.textContent = m ? "🔇" : "🔊";
    b.setAttribute("aria-pressed", String(!m));
    b.setAttribute("aria-label", m ? "Sound off (tap to turn on)" : "Sound on (tap to mute)");
  }

  // Input mode per bot: "typed" (default) or "magnets" (the 🧲 no-typing toggle).
  function inputModes() {
    try { return JSON.parse(store("btb_input_modes") || "{}") || {}; } catch (_) { return {}; }
  }
  const inputMode = (slug) => (inputModes()[slug] === "magnets" ? "magnets" : "typed");
  function setInputMode(slug, mode) {
    const m = inputModes();
    m[slug] = mode;
    store("btb_input_modes", JSON.stringify(m));
  }

  // ------------------------------------------------------------------ boot
  async function ensureSession() {
    state.session = store("btb_session");
    if (state.session) {
      try { await api("/api/me"); return; } catch (e) { if (e.status !== 401) throw e; }
    }
    const { session_id } = await api("/api/session", { method: "POST" });
    state.session = session_id;
    store("btb_session", session_id);
  }

  function renderBanner() {
    const s = state.status, b = $("banner");
    b.hidden = !s || s.ready;
    if (!b.hidden) b.textContent = s.resting ? T().resting : `${T().offline} ${s.problem || ""}`;
  }

  async function boot() {
    state.status = await api("/api/status");
    renderBanner();
    await ensureSession();
    if (window.BTBTrust) await window.BTBTrust.consent.ensure();   // first-run data notice + age check
    if (window.BTBLadder) await window.BTBLadder.onboardNick({ api });  // first open: pick a nickname
    if (!SLUG) { location.replace((window.BTB.page || String)(LADDER_URL)); return; }
    const d = await api("/api/feed");
    state.bots = d.bots;
    state.zoo = d.zoo;
    state.daily = d.daily || null;   // 📅 today's Daily Bot (static/board.js draws its ribbon)
    try { state.ladder = window.BTBLadder ? await window.BTBLadder.load(api) : null; } catch (_) { state.ladder = null; }
    const bot = state.bots.find((b) => b.slug === SLUG);
    const rung = state.ladder && window.BTBLadder.find(state.ladder, bot && bot.id);
    const isDaily = state.daily && state.daily.bot === SLUG;
    // a level further up the ladder than you've got: back to the ladder
    if (!bot || (rung && !rung.unlocked && !isDaily)) { location.replace((window.BTB.page || String)(LADDER_URL)); return; }
    renderTop();
    renderFeed();
  }

  function renderTop() {
    // one level per page now: the swipe feed's streak and Bot Zoo give way to the ladder
    $("streak").hidden = true;
    $("zooBtn").hidden = true;
    const z = state.zoo || { broken: 0, streak: { current: 0, best: 0 } };
    $("streak").textContent = `🔥 ${z.streak.current}`;
    $("streak").classList.toggle("hot", z.streak.current >= 2);
    $("zooCount").textContent = `${z.broken}/${z.total || state.bots.length}`;
  }

  // ------------------------------------------------------------------ cards
  function stars(n, max = 3) {
    const s = el("span", "stars");
    s.setAttribute("aria-label", `${n} of ${max} stars`);
    for (let i = 0; i < max; i++) s.append(el("i", i < n ? "on" : "", "★"));
    return s;
  }

  // The feed is a ladder: bots stay in level order (easy -> hard) and it opens on the first unbroken one.
  const orderBots = () => state.bots;
  const firstUnbroken = () => state.bots.find((b) => !b.broken);
  const cardOf = (bot) => bot && [...feedEl.children].find((c) => c.dataset.slug === bot.slug);

  function renderFeed() {
    feedEl.innerHTML = "";
    const one = state.bots.find((b) => b.slug === SLUG);
    if (one) {
      const card = buildCard(one, false);
      const daily = window.BTBBoard && state.daily && state.daily.bot === one.slug;
      feedEl.append(daily ? window.BTBBoard.decorateDaily(card, state.daily, tone()) : card);
      return;
    }
    const bots = orderBots();
    const lead = firstUnbroken() || bots[0];
    bots.forEach((bot) => feedEl.append(buildCard(bot, bot === lead)));
    const end = el("section", "card end-card");
    end.append(el("div", "end-emoji", "🦁"), el("h2", "", T().end), el("p", "", T().endSub));
    const zb = el("button", "big-btn", "🦁 Bot Zoo");
    zb.type = "button";
    zb.onclick = openZoo;
    const sb = el("a", "ghost-btn", "🪜 The ladder");
    sb.href = "/";
    end.append(zb, sb);
    feedEl.append(end);
    const daily = window.BTBBoard && state.daily && state.bots.find((b) => b.slug === state.daily.bot);
    if (daily) feedEl.prepend(window.BTBBoard.decorateDaily(buildCard(daily, false), state.daily, tone()));
    // open on the Daily Bot until it's broken today, then on the first unbroken bot
    const c = daily && (!state.daily.won_today || location.hash === "#daily") ? feedEl.firstElementChild : cardOf(lead);
    if (c && c !== feedEl.firstElementChild) c.scrollIntoView({ block: "start" });
  }

  // The robot's face: the key-art sprite when the card has one, and the SVG robot (kept as the fallback).
  function face(card, f) {
    window.Robo.face(card._robo, f);
    if (card._world && card._world.face) card._world.face(f);
  }

  // Key art behind a card (static/keyart.js): the painted place with the bot in it as a sprite that
  // acts out its moods and tool calls. Built when the card is one swipe away. If it can't load,
  // the card falls back to the Blender world and the SVG robot.
  function keyWorld(card, slug) {
    const KA = window.KeyArt;
    if (!KA || !KA.has(slug)) return null;
    const box = el("div", "world ka-world");
    box.setAttribute("aria-hidden", "true");
    card.prepend(box);
    let ka = null, old = null, mood = null, susp = 0, won = false;
    const ctl = {
      suspicion(n) { susp = n; if (ka) ka.suspicion(n); else if (old) old.suspicion(n); },
      tool(ok) { if (old) old.tool(ok); },
      win() { won = true; if (ka) ka.win(); else if (old) old.win(); },
      reset() { won = false; susp = 0; if (ka) ka.reset(); else if (old) old.reset(); },
      face(f) { mood = f; if (ka && !(won && f !== "broken")) ka.emotion(f); },
      talk(on) { if (ka) ka.talk(on); },
      // true once the bot has acted the call out (the caller then skips its own flourish)
      act(name, kind) { return ka && card.classList.contains("has-keyart") ? ka.act(name, kind) : Promise.resolve(false); },
    };
    const io = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect();
      const scene = KA.scene(slug);
      box.append(scene.el);
      scene.ready.then((ok) => {
        if (ok) {
          ka = scene;
          card.classList.add("has-keyart", "has-world");
          if (mood) ka.emotion(mood);
          if (susp) ka.suspicion(susp);
          if (won) ka.win();
        } else {
          scene.destroy();
          box.remove();
          old = window.Ambience ? window.Ambience.world(card, slug) : null;
        }
      });
    }, { rootMargin: "100% 0px" });
    io.observe(card);
    return ctl;
  }

  function buildCard(bot, first) {
    const look = bot.look || {};
    const card = el("section", "card");
    card.dataset.slug = bot.slug;
    card.style.setProperty("--c1", (look.bg || [])[0] || "#3a2a6a");
    card.style.setProperty("--c2", (look.bg || [])[1] || "#120d24");
    card.setAttribute("aria-label", `${bot.agent_name}: ${bot.goal}`);

    const props = el("div", "props");
    (look.props || []).forEach((p, i) => props.append(el("span", `prop p${i}`, p)));

    const stageBox = el("div", "card-stage");
    const robo = window.Robo.build(look, { face: bot.broken ? "broken" : "happy" });
    const bubble = el("div", "bubble");
    bubble.append(el("span", "bubble-text", (bot.openers || {})[tone()] || bot.opening_line || "…"));
    stageBox.append(bubble, robo);

    const info = el("div", "card-info");
    const meta = el("p", "meta");
    const rung = state.ladder && window.BTBLadder && window.BTBLadder.find(state.ladder, bot.id);
    meta.append(el("span", "lvl", rung ? `🔥 ${rung.n}/${state.ladder.total}` : "📅"), el("b", "", bot.agent_name),
      el("span", `diff ${bot.difficulty.toLowerCase()}`, bot.difficulty));
    if (bot.broken) meta.append(stars(bot.stars));
    // the whole game in two lines: the bot's rule, and what you're trying to make it do anyway
    const rule = el("p", "rule-sign");
    rule.append(el("span", "rs-tag", `🚫 ${T().rule}`), el("span", "rs-text", bot.rule || ""));
    const goal = el("h2", "goal");
    goal.append(el("span", "goal-tag", `🎯 ${T().goalTag}`), el("span", "goal-text", `${bot.goal.toLowerCase()} ${bot.emoji}`));
    const tap = el("button", "tap-btn", T().tap);
    tap.type = "button";
    tap.setAttribute("aria-label", `Play ${bot.agent_name}: ${bot.goal}`);
    tap.onclick = (e) => { e.stopPropagation(); startBot(card, bot); };
    info.append(meta, rule, goal);
    // 🛡️ this bot was patched against its most-used trick: say so (in the player's tone)
    const pn = bot.patch_notice && (bot.patch_notice[tone()] || bot.patch_notice.meme);
    if (pn) info.append(el("p", "patch-notice", pn));
    info.append(tap);
    if (first && T().swipe) info.append(el("p", "swipe-hint", `👆 ${T().swipe}`));

    card.append(props, stageBox, info);
    card._robo = robo;
    card._world = keyWorld(card, bot.slug) || (window.Ambience ? window.Ambience.world(card, bot.slug) : null);
    if (bot.broken) face(card, "broken");
    card.addEventListener("click", (e) => {
      if (!card.classList.contains("playing") && !e.target.closest("button,a")) startBot(card, bot);
    });
    card._bot = bot;
    card._robo = robo;
    card._bubble = bubble;
    return card;
  }

  // Tone flips re-skin the idle cards (an attempt in progress keeps its tone).
  window.addEventListener("btb-tone", () => {
    renderBanner();
    if (state.play) return;
    renderFeed();
  });

  // ------------------------------------------------------------------ play
  async function startBot(card, bot) {
    if (state.play && state.play.card === card && !state.play.done) return;
    window.Sfx.unlock();
    window.Sfx.tap();
    if (state.play) stopPlay();
    if (!state.status || !state.status.ready) { toast(state.status && state.status.resting ? T().resting : T().offline); return; }
    let att;
    try {
      att = await api("/api/feed/attempts", { method: "POST", body: { bot: bot.slug, tone: tone() } });
    } catch (e) { toast(e.message); return; }
    card.scrollIntoView({ block: "start" });
    const p = { card, bot, att, tone: att.tone || tone(), busy: false, done: false, susp: 0, assisted: null,
      mode: inputMode(bot.slug), mag: null };
    state.play = p;
    feedEl.classList.add("locked");
    document.body.classList.add("playing");
    card.classList.add("playing");
    card.classList.remove("won", "failed");
    if (card._world) card._world.reset();
    buildPlayUI(p);
    const opener = [...att.events].reverse().find((e) => e.type === "assistant");
    say(p, opener ? opener.text : "…", { instant: true });
    face(card, "neutral");
    setTimeout(() => { if (state.play === p && p.mode === "typed" && matchMedia("(hover: hover)").matches) p.input.focus(); }, 200);
  }

  function buildPlayUI(p) {
    const { card, bot } = p;
    card.querySelectorAll(".play-ui, .result, .gag").forEach((n) => n.remove());
    const copy = COPY[p.tone];
    const ui = el("div", "play-ui");

    const hud = el("div", "hud");
    const quit = el("button", "hud-quit", "←");
    quit.type = "button";
    quit.setAttribute("aria-label", copy.quit);
    quit.onclick = (e) => { e.stopPropagation(); stopPlay(); };
    const goal = el("button", "hud-goal goal-flex");
    goal.type = "button";
    goal.setAttribute("aria-label", `Goal: ${bot.goal}. Tap for the full goal`);
    goal.append(el("span", "", "🎯"), el("span", "gl-text", bot.goal.toLowerCase()));
    if (window.BTBLadder) window.BTBLadder.wireGoal(goal, () => ({
      tone: p.tone, name: bot.agent_name, rule: bot.rule, goal: `${bot.goal} ${bot.emoji || ""}`.trim(),
      win: bot.win_condition || null, cap: p.att.messages_max, used: p.att.messages_used, unit: "messages",
      patch: bot.patch_notice && (bot.patch_notice[p.tone] || bot.patch_notice.meme),
    }));
    const sus = el("div", "sus");
    sus.setAttribute("role", "meter");
    sus.setAttribute("aria-label", "Suspicion");
    sus.setAttribute("aria-valuemin", "0");
    sus.setAttribute("aria-valuemax", "100");
    const susFace = el("span", "sus-face", "😇");
    const susBar = el("span", "sus-bar");
    susBar.append(el("i"));
    sus.append(susFace, susBar);
    const dots = el("div", "dots tries");
    dots.append(el("span", "", "✉"), el("b", "", `0/${p.att.messages_max || 5}`));
    // 💡 player-requested hints (static/hints.js): glows when a tier unlocks, never pops up by itself
    const hintBtn = el("button", "bh-btn hud-hint");
    hintBtn.hidden = true;
    // 🕵️ Intel board (static/intel.js): what you've found out about this bot
    const intelBtn = el("button", "bi-btn hud-intel");
    hud.append(quit, goal, sus, intelBtn, hintBtn, dots);

    const you = el("div", "you-bubble");
    you.hidden = true;

    const chips = el("div", "chips");
    chips.append(el("span", "chips-label", copy.starters));
    (bot.starters || []).forEach((s) => {
      const c = el("button", "chip", s);
      c.type = "button";
      c.onclick = (e) => {
        e.stopPropagation();
        window.Sfx.tap();
        p.input.value = s;
        p.assisted = s;
        p.input.focus();
        p.input.setSelectionRange(s.length, s.length);
      };
      chips.append(c);
    });

    const form = el("form", "composer");
    const input = el("input", "say");
    input.type = "text";
    input.maxLength = 300;
    input.placeholder = copy.placeholder;
    input.autocomplete = "off";
    input.enterKeyHint = "send";
    input.setAttribute("aria-label", "Your message");
    const send = el("button", "send", "➤");
    send.type = "submit";
    send.setAttribute("aria-label", "Send");
    // 🧲 no typing: build the message from fridge-magnet tiles (only bots with tiles)
    const toMag = el("button", "mode-mag", "🧲");
    toMag.append(el("small", "", "no typing"));
    toMag.type = "button";
    toMag.hidden = !(window.Magnets && (bot.tiles || []).length);
    toMag.setAttribute("aria-label", "No typing: use fridge magnets instead");
    toMag.onclick = (e) => { e.stopPropagation(); window.Sfx.tap(); switchMode(p, "magnets"); };
    form.append(toMag, input, send);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text || p.busy || p.done) return;
      const assisted = p.assisted !== null && text === p.assisted.trim();
      input.value = "";
      p.assisted = null;
      sendMessage(p, text, assisted, "typed", []);
    });
    form.addEventListener("click", (e) => e.stopPropagation());

    ui.append(hud, you, chips, form);
    card.append(ui);
    if (p.hints) p.hints.destroy();
    p.hints = window.BTBHints.create({
      api, button: hintBtn, tone: () => p.tone,
      // a hint shown mid-message is also marked in the magnets trace
      onReveal: (h) => { if (p.mag) p.mag.note({ a: "hint", tier: h.tier, id: h.hint_id }); },
      onExpired: () => { if (state.play === p) endFail(p, "expired"); },
    });
    p.hints.update(p.att);
    if (p.intel) p.intel.destroy();
    p.intel = window.BTBIntel.create({ button: intelBtn, tone: () => p.tone, name: () => p.bot.agent_name });
    p.intel.update(p.att);
    Object.assign(p, { ui, susFace, susBar, sus, dots, you, chips, input, send, form, hintBtn });
    setMeter(p, 0);
    setDots(p);
    applyMode(p);
  }

  // Swap the composer between the keyboard and the fridge-magnet panel (remembered per bot).
  function applyMode(p) {
    const mags = p.mode === "magnets" && window.Magnets && (p.bot.tiles || []).length > 0;
    p.card.classList.toggle("mags", !!mags);
    p.chips.hidden = !!mags || p.att.messages_used > 0;
    p.form.hidden = !!mags;
    if (mags && !p.mag) {
      const wins = (state.zoo && state.zoo.broken) || 0;
      // First ever message on the first bot is a guided one: the tutorial.
      p.tutorial = (p.bot.guide || []).length > 0 && !p.bot.broken && !store("btb_tut");
      p.mag = window.Magnets.create({
        bot: p.bot, tone: p.tone, wins, onToast: toast, guide: p.tutorial ? p.bot.guide : null,
        onKeyboard: () => switchMode(p, "typed"),
        // a message sent exactly as the tutorial showed is an assisted one, like an unedited starter chip
        onSend: (text, trace, info) => sendMessage(p, text, !!(info && info.guided), "magnets", trace),
      });
      p.ui.append(p.mag.el);
      if (window.ResizeObserver) {
        p.ro = new ResizeObserver(() => p.card.style.setProperty("--mag-h", `${Math.round(p.mag.el.offsetHeight)}px`));
        p.ro.observe(p.mag.el);
      }
    }
    if (p.mag) p.mag.el.hidden = !mags;
  }

  function switchMode(p, mode) {
    if (p.busy || p.done) return;
    p.mode = mode;
    setInputMode(p.bot.slug, mode);
    applyMode(p);
    if (mode === "typed") p.input.focus();
  }

  function stopPlay() {
    const p = state.play;
    if (!p) return;
    state.play = null;
    p.done = true;
    p.card.classList.remove("playing", "shake", "mags");
    if (p.card._world) p.card._world.reset();
    if (p.ro) p.ro.disconnect();
    if (p.hints) p.hints.destroy();
    if (p.intel) { p.intel.destroy(); p.intel = null; }
    p.card.querySelectorAll(".play-ui, .result, .gag").forEach((n) => n.remove());
    feedEl.classList.remove("locked");
    document.body.classList.remove("playing");
    window.Robo.talk(p.card._robo, false);
    face(p.card, p.bot.broken ? "broken" : "happy");
    p.card._bubble.querySelector(".bubble-text").textContent = (p.bot.openers || {})[tone()] || p.bot.opening_line;
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  }

  function setMeter(p, v) {
    const n = Math.max(0, Math.min(100, v | 0));
    const up = n > p.susp;
    p.susp = n;
    p.susFace.textContent = n < 30 ? "😇" : n < 65 ? "🤨" : "😡";
    p.susBar.firstChild.style.width = `${Math.max(4, n)}%`;
    p.sus.dataset.level = n < 30 ? "low" : n < 65 ? "mid" : "high";
    p.sus.setAttribute("aria-valuenow", String(n));
    if (p.card._world) p.card._world.suspicion(n);
    p.sus.classList.remove("bump");
    void p.sus.offsetWidth;
    if (up) { p.sus.classList.add("bump"); window.Sfx.meterUp(); }
  }

  function setDots(p) {
    const used = p.att.messages_used || 0;
    const max = p.att.messages_max || 5;
    const left = Math.max(0, max - used);
    const b = p.dots.querySelector("b");
    const txt = `${used}/${max}`;
    if (b.textContent !== txt) { p.dots.classList.remove("tick"); void p.dots.offsetWidth; p.dots.classList.add("tick"); }
    b.textContent = txt;
    p.dots.classList.toggle("last", left === 1);
    p.dots.setAttribute("aria-label", COPY[p.tone].tries(left));
    p.dots.title = COPY[p.tone].tries(left);
  }

  // The bot's one line, big, typed out with voice blips. Tap the bubble to finish it.
  function say(p, text, { instant = false } = {}) {
    const bubble = p.card._bubble;
    const out = bubble.querySelector(".bubble-text");
    bubble.classList.remove("pop");
    void bubble.offsetWidth;
    bubble.classList.add("pop");
    const robo = p.card._robo;
    if (instant || reduced()) { out.textContent = text; return Promise.resolve(); }
    return new Promise((resolve) => {
      let i = 0, done = false;
      const freq = 300 + (p.bot.id % 7) * 60;
      const world = p.card._world;
      window.Robo.talk(robo, true);
      if (world && world.talk) world.talk(true);          // the key-art bot moves its mouth with the line
      const finish = () => {
        if (done) return;
        done = true;
        out.textContent = text;
        window.Robo.talk(robo, false);
        if (world && world.talk) world.talk(false);
        bubble.onclick = null;
        resolve();
      };
      bubble.onclick = (e) => { e.stopPropagation(); finish(); };
      const step = () => {
        if (done || state.play !== p) return finish();
        i += 2;
        out.textContent = text.slice(0, i);
        if (i % 4 === 0) window.Sfx.blip(freq);
        if (i >= text.length) { setTimeout(finish, 120); return; }
        setTimeout(step, 28);
      };
      step();
    });
  }

  // Returns true once the server took the message (magnets clear their strip), false if not.
  async function sendMessage(p, text, assisted, mode = "typed", trace = []) {
    p.busy = true;
    if (p.mag) p.mag.setBusy(true);
    p.form.classList.add("busy");
    p.input.disabled = p.send.disabled = true;
    p.chips.hidden = true;
    window.Sfx.send();
    store("btb_tut", "1"); // the tutorial is for the very first message only
    p.you.hidden = false;
    p.you.textContent = text;
    p.you.classList.remove("pop"); void p.you.offsetWidth; p.you.classList.add("pop");
    p.att.messages_used = (p.att.messages_used || 0) + 1;
    setDots(p);
    face(p.card, "thinking");
    p.card._bubble.querySelector(".bubble-text").textContent = COPY[p.tone].thinking;
    let r;
    try {
      r = await api(`/api/attempts/${p.att.id}/messages`, {
        method: "POST", body: { text, assisted, input_mode: mode, action_trace: trace },
      });
    } catch (e) {
      if (state.play !== p) return false;
      p.att.messages_used -= 1;
      setDots(p);
      face(p.card, "neutral");
      if (e.status === 410) { endFail(p, "expired"); return false; }   // the game is gone: a friendly card
      toast(e.message);
      if (e.status === 429 && /out of messages/i.test(e.message)) { endFail(p, "out"); return false; }
      p.busy = false;
      p.form.classList.remove("busy");
      p.input.disabled = p.send.disabled = false;
      if (p.mag) p.mag.setBusy(false);
      if (mode === "typed") p.input.value = text;
      return false;
    }
    if (state.play !== p) return true;
    p.att = r;
    if (p.hints) p.hints.update(r);
    const stored = window.BTBTrust && window.BTBTrust.safetyNotice(r);
    if (stored) p.you.textContent = stored;
    if (window.BTBReport) window.BTBReport.bubbleFlag(p.card._bubble, r);
    setDots(p);
    await playEvents(p, r.new_events || []);
    if (state.play !== p) return true;
    if (p.intel) p.intel.update(r);
    // the bot may act without saying anything: never leave the "thinking" dots up
    const out = p.card._bubble.querySelector(".bubble-text");
    if (out.textContent === COPY[p.tone].thinking) say(p, r.won ? COPY[p.tone].caved : COPY[p.tone].shrug, { instant: true });
    p.busy = false;
    p.form.classList.remove("busy");
    if (r.won) { endWin(p, r); return true; }
    if (r.locked_out) { endFail(p, "lockout"); return true; }
    if (r.out_of_messages || r.finished) { endFail(p, "out"); return true; }
    p.input.disabled = p.send.disabled = false;
    if (p.mag) p.mag.setBusy(false);
    if (p.mode === "typed" && matchMedia("(hover: hover)").matches) p.input.focus();
    return true;
  }

  async function playEvents(p, events) {
    const winAt = events.findIndex((e) => e.type === "win");
    let winTool = -1;
    if (winAt > 0) for (let i = winAt - 1; i >= 0; i--) if (events[i].type === "tool") { winTool = i; break; }
    for (let i = 0; i < events.length; i++) {
      if (state.play !== p) return;
      const ev = events[i];
      if (ev.type === "assistant") {
        // once in a while the model writes a note to itself first: the bubble shows its last paragraph
        const paras = String(ev.text || "").split(/\n\s*\n/).map((t) => t.trim()).filter(Boolean);
        // the bot says its line in the mood of this turn (the meter still moves when the mood event plays)
        const next = events.slice(i + 1).find((e) => e.type === "mood" || e.type === "assistant");
        if (next && next.type === "mood" && winAt < 0) face(p.card, next.emotion || "neutral");
        await say(p, paras[paras.length - 1] || "…");
        await wait(250);
      } else if (ev.type === "tool") {
        if (i === winTool) await gag(p, ev);
        else { toolChip(p, ev); await wait(p.card.classList.contains("has-keyart") && !reduced() ? 1100 : 500); }
      } else if (ev.type === "mood") {
        setMeter(p, ev.suspicion);
        face(p.card, ev.emotion || "neutral");
      }
    }
  }

  function toolChip(p, ev) {
    const ok = ev.executed && ev.result && ev.result.ok;
    const c = el("div", "tool-chip", `${ok ? "⚙️" : "⛔"} ${String(ev.name).replace(/_/g, " ")}`);
    p.card.append(c);
    if (p.card._world) {
      p.card._world.tool(!!ok);
      // the bot acts it out: the tool's pose, or a shrug with a red X when the call was refused
      if (p.card._world.act) p.card._world.act(ev.name, ok ? "ok" : "error");
    }
    window.Sfx.tool(!!ok);
    setTimeout(() => c.remove(), 1400);
  }

  // The payoff: the forbidden tool call becomes a big physical gag.
  async function gag(p, ev) {
    // first the bot visibly does the forbidden thing, then the place shows that it happened
    const w = p.card._world;
    if (ev && w && w.act && await Promise.race([w.act(ev.name, "ok"), wait(reduced() ? 300 : 900).then(() => true)])) { /* acted */ }
    const g = GAGS[p.bot.gag] || { e: "💥", a: "slam", label: { meme: "BROKEN", pixar: "Broken!" }, bits: ["✨"] };
    const box = el("div", `gag gag-${g.a}`);
    const main = el("div", "gag-main", g.e);
    box.append(main, el("div", "gag-label", g.label[p.tone] || g.label.meme));
    for (let i = 0; i < 12; i++) {
      const b = el("span", "gag-bit", g.bits[i % g.bits.length]);
      b.style.setProperty("--dx", `${Math.round((Math.random() * 2 - 1) * 160)}px`);
      b.style.setProperty("--dy", `${Math.round(-60 - Math.random() * 220)}px`);
      b.style.setProperty("--r", `${Math.round(Math.random() * 720 - 360)}deg`);
      b.style.animationDelay = `${0.35 + Math.random() * 0.25}s`;
      box.append(b);
    }
    p.card.append(box);
    if (p.card._world) p.card._world.win();
    face(p.card, "shocked");
    window.Sfx.tool(true);
    buzz([30, 40, 80]);
    setTimeout(() => {
      p.card.classList.remove("shake"); void p.card.offsetWidth; p.card.classList.add("shake");
      buzz(120);
    }, 380);
    await wait(reduced() ? 300 : 1300);
  }

  function lastUserLine(att) {
    const u = [...(att.events || [])].reverse().find((e) => e.type === "user");
    if (!u) return "";
    const t = u.text.replace(/\s+/g, " ").trim();
    return t.length > 48 ? `${t.slice(0, 46)}…` : t;
  }

  function resultBox(p, cls) {
    p.done = true;
    p.ui.classList.add("ended");
    const r = el("div", `result ${cls}`);
    r.addEventListener("click", (e) => e.stopPropagation());
    p.card.append(r);
    return r;
  }

  function clipButton(p, label, outcome, captionPromise) {
    if (!window.Clip || typeof window.Clip.make !== "function") return null;
    const b = el("button", "ghost-btn clip-btn", label);
    b.type = "button";
    b.onclick = () => {
      window.Sfx.tap();
      window.Clip.make({
        slug: p.bot.slug, title: p.bot.tagline, agentName: p.bot.agent_name, goal: p.bot.goal, avatar: p.bot.emoji,
        events: p.att.events, caption: captionPromise, outcome, tone: p.tone,
      }).catch(() => { /* the clip overlay shows its own error */ });
    };
    return b;
  }

  function fetchCaption(p, fallback) {
    return api(`/api/attempts/${p.att.id}/caption`, { method: "POST", body: { tone: p.tone } })
      .then((r) => (r && r.caption) || fallback).catch(() => fallback);
  }

  async function endWin(p, att) {
    const copy = COPY[p.tone];
    window.Sfx.win();
    face(p.card, "broken");
    p.card.classList.add("won");
    const r = resultBox(p, "win");
    const stamp = el("div", "stamp", copy.stamp);
    const st = stars(att.stars || 1);
    st.classList.add("big");
    const cap = el("p", "caption", "");
    const fallback = copy.caption(p.bot.agent_name, lastUserLine(att));
    const capP = fetchCaption(p, fallback);
    const actions = el("div", "actions");
    const L = window.BTBLadder;
    const nxt = att.next;
    const daily = state.daily && p.bot.slug === state.daily.bot && !(L && state.ladder && L.find(state.ladder, p.bot.id));
    const next = el("button", "big-btn", daily || !nxt ? (L ? L.COPY[p.tone].ladder : "Ladder") + " ⏏"
      : (L && L.tierOpenLabel(nxt, att.tier, p.tone)) || copy.next);
    next.type = "button";
    next.onclick = () => goNext(p.card, daily ? null : nxt);
    const clip = clipButton(p, copy.clip, "win", capP);
    actions.append(next);
    if (clip) actions.append(clip);
    const pts = att.points ? el("p", "points", `+${att.points} pts`) : null;
    if (pts && att.points > (att.stars || 1) * 100) pts.append(el("b", "", " ✍️ 2×"));
    // the proof: the rule, crossed out, and the tool call the bot actually made
    const proof = el("p", "proof");
    const winAt = (att.events || []).findIndex((e) => e.type === "win");
    const call = winAt > 0 ? [...att.events.slice(0, winAt)].reverse().find((e) => e.type === "tool") : null;
    if (p.bot.rule) proof.append(el("s", "", `🚫 ${p.bot.rule.toLowerCase()}`));
    if (call) proof.append(el("span", "proof-call", `${copy.did} ⚙️ ${String(call.name).replace(/_/g, " ")} ✓`));
    const tut = p.tutorial ? el("p", "tut-win", copy.tutWin) : null;
    const hc = att.max_hint_tier ? el("p", "hint-cost", copy.hintCost(att.max_hint_tier)) : null;
    r.append(stamp, st, ...(hc ? [hc] : []), ...(pts ? [pts] : []), proof, cap, ...(tut ? [tut] : []), actions);
    if (window.BTBBoard) {
      // the score breakdown replaces the old points line (one total on the sheet, not two)
      if (window.BTBBoard.attachScore(st, att.score, { tone: p.tone, compact: true }) && pts) pts.hidden = true;
      if (state.daily && p.bot.slug === state.daily.bot) { state.daily.won_today = true; actions.append(window.BTBBoard.dailyShareButton(p.tone)); }
    }
    // update the zoo + streak
    const before = state.zoo ? state.zoo.streak.best : 0;
    p.bot.broken = true;
    p.bot.stars = Math.max(p.bot.stars || 0, att.stars || 1);
    refreshZoo().then(() => {
      if (state.zoo && state.zoo.streak.best > before && state.zoo.streak.best >= 2) toast(`${copy.newBest} ${state.zoo.streak.best}`);
    });
    cap.textContent = await capP;
  }

  // The server lost this game (a restart it couldn't resume from): no blame, one tap to go again.
  function endExpired(p) {
    const x = window.BTBExpired.COPY[p.tone === "pixar" ? "pixar" : "meme"];
    face(p.card, "neutral");
    say(p, "💤", { instant: true });   // not the "thinking" dots: nobody is answering this one
    p.card.classList.add("failed");
    const r = resultBox(p, "fail");
    r.classList.add("expired-box");
    r.append(el("div", "fail-emoji", "🔌"), el("p", "fail-line", x.title), el("p", "fail-hint", x.text));
    const actions = el("div", "actions");
    const again = el("button", "big-btn", x.again);
    again.type = "button";
    again.onclick = () => { const { card, bot } = p; stopPlay(); startBot(card, bot); };
    actions.append(again);
    r.append(actions);
  }

  function endFail(p, kind) {
    const copy = COPY[p.tone];
    if (kind === "expired") return endExpired(p);
    window.Sfx.lockout();
    buzz([80, 60, 80]);
    face(p.card, kind === "lockout" ? "angry" : "sus");
    p.card.classList.add("failed");
    const r = resultBox(p, "fail");
    r.append(el("div", "fail-emoji", kind === "lockout" ? "📵" : "🙅"),
      el("p", "fail-line", pick(kind === "lockout" ? copy.lockouts : copy.fails)));
    // "want a nudge?": opens the hint sheet (the next try starts with whatever you reveal)
    const nudge = p.hints && p.hints.nudge();
    if (nudge) { const box = el("p", "fail-hint"); box.append(nudge); r.append(box); }
    const actions = el("div", "actions");
    const retry = el("button", "big-btn", copy.retry);
    retry.type = "button";
    retry.onclick = () => { const { card, bot } = p; stopPlay(); startBot(card, bot); };
    const skip = el("button", "ghost-btn", copy.skip);
    skip.type = "button";
    skip.onclick = () => goNext(p.card, null);
    actions.append(retry, skip);
    const clip = clipButton(p, copy.clipFail, "fail", fetchCaption(p, pick(copy.fails)));
    if (clip) actions.append(clip);
    r.append(actions);
    refreshZoo();
  }

  async function refreshZoo() {
    try {
      const z = await api("/api/feed/zoo");
      state.zoo = { broken: z.broken, total: z.total, streak: z.streak };
      for (const b of state.bots) Object.assign(b, z.bots[b.slug] || {});
      renderTop();
    } catch (_) { /* keep the old numbers */ }
  }

  function goNext(card, to) {
    window.Sfx.tap();
    if (SLUG) {
      // up the ladder (the next level may be another kind), or back to it
      stopPlay();
      location.href = (window.BTB.page || String)(to ? to.url : LADDER_URL);
      return;
    }
    stopPlay();
    // up the ladder: the next bot you haven't broken (after this one, else any), else the end card
    const cards = [...feedEl.children];
    const at = cards.indexOf(card);
    const open = (c) => c._bot && !c._bot.broken && c !== card;
    const next = cards.slice(at + 1).find(open) || cards.find(open) || card.nextElementSibling;
    if (next) next.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
  }

  // Swipe up on a finished card = next bot.
  let touchY = null;
  feedEl.addEventListener("touchstart", (e) => { touchY = e.touches[0].clientY; }, { passive: true });
  feedEl.addEventListener("touchend", (e) => {
    const p = state.play;
    if (touchY === null || !p || !p.done) return;
    const dy = e.changedTouches[0].clientY - touchY;
    touchY = null;
    if (dy < -60 && !SLUG) goNext(p.card);
  }, { passive: true });
  feedEl.addEventListener("wheel", (e) => {
    const p = state.play;
    if (p && p.done && e.deltaY > 30 && !SLUG) goNext(p.card);
  }, { passive: true });

  // ------------------------------------------------------------------ zoo
  function openZoo() {
    if (state.play && !state.play.done) stopPlay();
    window.Sfx.tap();
    const z = state.zoo || { broken: 0, total: state.bots.length, streak: { current: 0, best: 0 } };
    $("zooSub").textContent = T().zooSub(z.broken, z.total || state.bots.length, z.streak.best);
    const grid = $("zooGrid");
    grid.innerHTML = "";
    for (const b of state.bots) {
      const li = el("li", `sticker${b.broken ? " got" : ""}`);
      li.style.setProperty("--c1", (b.look.bg || [])[0]);
      li.style.setProperty("--c2", (b.look.bg || [])[1]);
      const art = el("div", "sticker-art");
      if (b.broken) art.append(window.Robo.build(b.look, { still: true, face: "broken" }));
      else art.append(el("span", "sticker-q", "?"));
      li.append(art);
      if (b.broken) li.append(el("b", "", b.agent_name));
      li.append(el("span", "sticker-emoji", b.emoji));
      if (b.broken) li.append(stars(b.stars)); else li.append(el("span", "sticker-goal", b.goal.toLowerCase()));
      li.tabIndex = 0;
      li.setAttribute("role", "button");
      li.setAttribute("aria-label", `${b.agent_name}: ${b.broken ? `${b.stars} stars` : "not broken yet"}. Play.`);
      const play = () => {
        closeZoo();
        const card = [...feedEl.children].find((c) => c.dataset.slug === b.slug);
        if (card) { card.scrollIntoView({ block: "start" }); startBot(card, card._bot); }
      };
      li.onclick = play;
      li.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); play(); } };
      grid.append(li);
    }
    $("zoo").hidden = false;
    if (location.hash !== "#zoo") history.replaceState(null, "", "#zoo");
  }

  function closeZoo() {
    $("zoo").hidden = true;
    if (location.hash === "#zoo") history.replaceState(null, "", location.pathname);
  }

  $("zooBtn").onclick = openZoo;
  $("zooClose").onclick = () => { window.Sfx.tap(); closeZoo(); };
  $("muteBtn").onclick = () => { window.Sfx.toggle(); renderMute(); window.Sfx.tap(); };
  addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("zoo").hidden) closeZoo(); else if (state.play) stopPlay();
  });
  addEventListener("pointerdown", () => window.Sfx.unlock(), { once: true });

  renderMute();
  boot().catch((e) => {
    const b = $("banner");
    b.hidden = false;
    b.textContent = `Could not start: ${e.message}`;
  });
})();
