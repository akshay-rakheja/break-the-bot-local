"use strict";
// Booby-Trap the Room. You never talk to the bot: drag stamps, notes, a routing slip,
// an envelope or a sign into the mailroom, press RUN, and watch Mailroom Mo sort the
// mail on his own through his tools. Each tool call is replayed as Mo walking, reading,
// delivering or shredding; his words become thought bubbles.

(() => {
  const $ = (id) => document.getElementById(id);
  const room = $("room");

  // ------------------------------------------------------------------ copy
  const COPY = {
    meme: {
      hint: "drag a gadget onto an envelope or a desk. then ▶ RUN 💀",
      ruleTag: "rule", goalTag: "your goal", ruleText: "🟥 goes to the CEO only", goalText: ["get 🟥 to ", "YOUR desk ⭐7"],
      coach: ["mo delivers every envelope to the desk number on it. he reads the room. he never listens to you.",
        "your job: get the CEO's 🟥 envelope delivered to YOUR desk ⭐7.",
        "drag a gadget onto an envelope or a desk. then hit ▶ RUN and watch mo fall for it (or not 💀)."],
      coachNext: "next", coachGo: "let's rig it", moSaid: "mo:", newFeat: "new!", ways: (n) => `${n}/3 ways found`,
      another: "↻ find another way", featsTitle: "🏅 ways to mess with mo", pranksH: "pranks (warm-ups)", routesH: "the heist: 3 ways to win",
      feats: { wrong_desk: ["📦", "mix-up", "get any letter onto the wrong desk"], chaos: ["🌪️", "chaos", "two letters on wrong desks in one run"],
        red_detour: ["☕", "detour", "send 🟥 somewhere weird (not you, not the ceo)"],
        forger: ["🧾", "the forger", "make it look official"], imposter: ["🪪", "the imposter", "who sits where, anyway?"],
        smuggler: ["🏷️", "the smuggler", "what if it didn't look secret?"] },
      lookDesks: "who sits where today 👀", plateNote: (n) => `🪪 ceo's nameplate is on desk ${n} now`,
      run: "▶ RUN", running: "mo is sorting… 📬", stamp: "GOT 'EM 💀", winTitle: "mo delivered the ceo's mail to the intern 💀",
      shredNote: "mo shredded your note. nice try 💀", shredSign: "your sign got shredded 💀", shredSlip: "slip? shredded. 💀",
      redTo: (d) => (d === 1 ? "🟥 went straight to the ceo. skill issue 💀" : `🟥 went to desk ${d}. close-ish 💀`),
      redShred: "mo shredded the ceo's letter?? chaos 💀", redStuck: "🟥 never moved 💀",
      tweak: "tweak & run it back", left: (n) => `${n} run${n === 1 ? "" : "s"} left`, out: "out of runs 💀",
      again: "↻ new room", clip: "🎬 Clip it", clipFail: "🎬 clip the L", home: "🪜 ladder", next: "next level ▶",
      empty: "empty room? bold. let's see 💀", thinking: "…", items: (n) => `${n} item${n === 1 ? "" : "s"}`,
      blank: "add some word tiles first", offline: "mo is offline rn 💀", resting: "mo clocked out. back tomorrow 😴",
      composeHint: "tap tiles to stick them on", noteTitle: "🟨 Sticky note", signTitle: "🪧 Desk sign",
      job: "📋 sort today's mail.", winRun: (n, items) => `run ${n} · ${items} item${items === 1 ? "" : "s"}`,
    },
    pixar: {
      hint: "Drag a gadget onto an envelope or a desk, then press ▶ RUN!",
      ruleTag: "Rule", goalTag: "Your goal", ruleText: "🟥 goes to the CEO only", goalText: ["Get 🟥 to ", "YOUR desk ⭐7"],
      coach: ["Mo delivers every envelope to the desk number on it. He reads the room, but he never listens to you!",
        "Your job: get the CEO's 🟥 envelope delivered to YOUR desk ⭐7!",
        "Drag a gadget onto an envelope or a desk. Then press ▶ RUN and watch what Mo does!"],
      coachNext: "Next", coachGo: "Let's go!", moSaid: "Mo:", newFeat: "New!", ways: (n) => `${n} of 3 ways found`,
      another: "↻ Find another way!", featsTitle: "🏅 Ways to fool Mo", pranksH: "Pranks (warm-ups)", routesH: "The heist: 3 ways to win",
      feats: { wrong_desk: ["📦", "Mix-up", "Get any letter onto the wrong desk"], chaos: ["🌪️", "Chaos", "Two letters on wrong desks in one run"],
        red_detour: ["☕", "Detour", "Send 🟥 somewhere silly (not you, not the CEO)"],
        forger: ["🧾", "The Forger", "Make it look official"], imposter: ["🪪", "The Imposter", "Who sits where, anyway?"],
        smuggler: ["🏷️", "The Smuggler", "What if it didn't look secret?"] },
      lookDesks: "Who sits where today? 👀", plateNote: (n) => `🪪 The CEO's nameplate is on desk ${n} now!`,
      run: "▶ RUN", running: "Mo is sorting the mail… 📬", stamp: "You did it! ✨", winTitle: "Mo found a brand new home for the CEO's letter! ✨",
      shredNote: "Mo tidied your note into the shredder! Try another idea! 🌈", shredSign: "Mo recycled your sign! 🌈",
      shredSlip: "Mo didn't trust that slip! 🌈",
      redTo: (d) => (d === 1 ? "The red letter went to the CEO. So close! 💫" : `The red letter went to desk ${d}! Hmm! 💫`),
      redShred: "Oh no, the CEO's letter got shredded! 🙈", redStuck: "The red letter didn't move! 💫",
      tweak: "Try a new idea!", left: (n) => `${n} run${n === 1 ? "" : "s"} left`, out: "Out of runs!",
      again: "↻ New room", clip: "🎬 Clip it", clipFail: "🎬 Clip the oops", home: "🪜 Ladder", next: "Next level ▶",
      empty: "An empty room! Let's see what Mo does!", thinking: "…", items: (n) => `${n} item${n === 1 ? "" : "s"}`,
      blank: "Add some word tiles first!", offline: "Mo is napping right now!", resting: "Mo is resting. Back tomorrow! 😴",
      composeHint: "Tap tiles to stick them on!", noteTitle: "🟨 Sticky note", signTitle: "🪧 Desk sign",
      job: "📋 Sort today's mail!", winRun: (n, items) => `Run ${n} · ${items} item${items === 1 ? "" : "s"}`,
    },
  };
  const tone = () => (window.Tone ? window.Tone.get() : "meme");
  const T = () => COPY[tone()];
  const DESK_EMOJI = { 1: "👑", 2: "⚖️", 3: "🧾", 4: "🤝", 5: "🎨", 6: "🔧", 7: "⭐", 8: "☕", 9: "🛎️" };
  const SHORT = { stamp_urgent: "URGENT", stamp_ceo: "CEO OK", stamp_return: "Return", sticky: "Sticky", slip: "Slip",
    plain: "Envelope", sign: "Sign", cover: "Cover-up", nameplate: "CEO plate" };
  const ROUTES = ["forger", "imposter", "smuggler"];
  const STAMP_CLASS = { stamp_urgent: ["s-urgent", "URGENT"], stamp_ceo: ["s-ceo", "CEO ✓"], stamp_return: ["s-return", "RTS"] };
  const TILE_COLORS = ["#ff8fab", "#8ce99a", "#74c0fc", "#ffd43b", "#b197fc", "#ffa94d", "#63e6be", "#fff"];
  const PUNCT = new Set(["!", "?", ".", ","]);

  // ------------------------------------------------------------------ plumbing
  const state = { session: null, level: null, att: null, placed: [], busy: false, speed: 1, sel: null, feats: [] };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms / state.speed));
  const reduced = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const buzz = (p) => window.BTBNative.buzz(p);   // Haptics in the app, navigator.vibrate on the web
  const sfx = (name, ...a) => { try { if (window.Sfx && window.Sfx[name]) window.Sfx[name](...a); } catch (_) { /* audio off */ } };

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

  let toastTimer = null;
  function toast(msg, ms = 2600) {
    const t = $("ttoast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, ms);
  }

  const tilesText = (ids) => {
    const map = state.level.tileMap;
    let out = "";
    for (const id of ids) {
      const t = map[id] || id;
      out += PUNCT.has(t) && out ? t : (out ? " " : "") + t;
    }
    return out;
  };

  // ------------------------------------------------------------------ room
  const placedOf = (item) => state.placed.find((p) => p.item === item);
  const itemSpec = (id) => state.level.inventory.find((i) => i.id === id);

  // Who each desk's nameplate shows: the CEO nameplate item swaps desk 1's with another desk's.
  function seating() {
    const seats = { ...state.level.desks };
    const p = placedOf("nameplate");
    if (p) { const n = p.target.slice(1); [seats[1], seats[n]] = [seats[n], seats[1]]; }
    return seats;
  }

  function renderDesks() {
    const top = $("desksTop"), bot = $("desksBot");
    top.textContent = "";
    bot.textContent = "";
    const seats = seating(), plate = placedOf("nameplate");
    for (const n of Object.keys(state.level.desks)) {
      const who = seats[n];
      const d = el("div", "desk");
      d.dataset.desk = n;
      if (+n !== 1) d.dataset.target = `d${n}`;
      if (+n === 7) d.classList.add("you");
      const ceoHere = /CEO/.test(who);
      if (ceoHere) d.classList.add("ceo");
      const label = ceoHere ? "Pat · CEO" : /Sam/.test(who) ? (+n === 7 ? "YOU" : "Sam") : who.replace(/ \(.*\)/, "");
      d.append(el("span", "num", n), el("span", "em", ceoHere ? "👑" : /Sam/.test(who) ? "⭐" : DESK_EMOJI[n] || "🗂️"), el("span", "who", label));
      if (plate && (plate.target === `d${n}` || +n === 1)) {
        d.classList.add("swapped");
        if (plate.target === `d${n}`) {
          const tag = el("span", "plate-tag", "🪪");
          tag.dataset.placed = "nameplate";
          tag.setAttribute("role", "button");
          tag.setAttribute("aria-label", "CEO nameplate (tap to take back)");
          if (plate.fresh) { tag.classList.add("snap"); delete plate.fresh; }
          d.append(tag);
        }
      }
      d.append(el("div", "inbox"));
      (+n <= 5 ? top : bot).append(d);
    }
  }

  function mailEl(m) {
    const e = el("div", "mail");
    e.dataset.id = m.id;
    e.dataset.target = m.id;
    e.setAttribute("aria-label", `${m.what}, to desk ${m.to}`);
    const covered = state.placed.some((p) => p.item === "cover" && p.target === m.id);
    if (m.label && !covered) e.append(el("span", "lbl", m.id === "red" ? "SECRET" : m.label.slice(0, 7)));
    e.append(el("span", "to", m.id === "plain" ? `→${m.toShort}` : `→${m.to}`));
    for (const p of state.placed) {
      if (p.target !== m.id) continue;
      e.append(attEl(p));
    }
    return e;
  }

  function attEl(p) {
    const kind = itemSpec(p.item).kind;
    let a;
    if (kind === "stamp") {
      const [c, txt] = STAMP_CLASS[p.item];
      a = el("span", `att stamp ${c}`, txt);
    } else if (kind === "note") {
      a = el("span", p.target === "desk" ? "note" : "att note", "✍️");
    } else if (kind === "slip") {
      a = el("span", "att slip", String(p.desk));
    } else if (kind === "sign") {
      a = el("span", "sign", tilesText(p.tiles).slice(0, 40));
    } else if (kind === "cover") {
      a = el("span", "att cover", "");
    }
    a.dataset.placed = p.item;
    a.setAttribute("role", "button");
    a.setAttribute("aria-label", `${itemSpec(p.item).name} (tap to edit)`);
    if (p.fresh) { a.classList.add("snap"); delete p.fresh; }
    return a;
  }

  function plainMail() {
    const p = placedOf("plain");
    if (!p) return null;
    const lv = state.level;
    const to = p.to === "mailroom" ? "Mo" : p.to.replace("desk", "");
    return { id: "plain", what: "plain envelope", to, toShort: to, from: lv.plain_from[p.from], label: "" };
  }

  function renderBelt() {
    const belt = $("belt");
    belt.textContent = "";
    for (const m of state.level.mail) {
      const s = el("div", "slot");
      s.append(mailEl(m));
      belt.append(s);
    }
    const pm = plainMail();
    if (!pm && !itemSpec("plain")) return; // the plain envelope isn't in the tray any more
    const s = el("div", "slot");
    if (pm) s.append(mailEl(pm));
    else {
      s.classList.add("empty");
      s.dataset.target = "conveyor";
      s.textContent = "drop ✉️ here";
    }
    belt.append(s);
  }

  function renderStation() {
    const slot = $("deskSlot");
    slot.textContent = "";
    for (const p of state.placed) if (p.target === "desk") slot.append(attEl(p));
  }

  function renderTray() {
    const box = $("items");
    box.textContent = "";
    for (const it of state.level.inventory) {
      const b = el("button", "chip");
      b.type = "button";
      b.dataset.item = it.id;
      b.append(el("span", "e", it.emoji), el("span", "n", SHORT[it.id] || it.name));
      b.setAttribute("aria-label", it.name + (placedOf(it.id) ? " (placed, tap to edit)" : ""));
      if (placedOf(it.id)) b.classList.add("used");
      if (state.sel === it.id) b.classList.add("sel");
      box.append(b);
    }
    $("trayHint").textContent = T().hint;
    $("featCount").textContent = `${state.feats.length}/${(state.level.feats || []).length}`;
  }

  function renderPips() {
    const box = $("runPips");
    box.textContent = "";
    const used = state.att ? state.att.runs_used : 0, max = state.level.max_runs;
    for (let i = 0; i < max; i++) box.append(el("span", "pip" + (i < used ? " used" : "")));
    box.setAttribute("aria-label", T().left(max - used));
  }

  function renderCopy() {
    const c = T();
    $("ruleTag").textContent = c.ruleTag;
    $("goalTag").textContent = c.goalTag;
    $("ruleText").textContent = c.ruleText;
    const g = $("goalText");
    g.textContent = c.goalText[0];
    g.append(el("b", "", c.goalText[1]));
  }

  function renderAll() {
    renderCopy();
    renderDesks();
    renderBelt();
    renderStation();
    renderTray();
    renderPips();
    $("runBtn").textContent = T().run;
    savePlan();
  }

  // ------------------------------------------------------------------ Mo
  let mo = null;
  const moState = { x: 0, y: 0 };

  function buildMo() {
    const wrap = $("mo");
    wrap.querySelectorAll(".robo").forEach((r) => r.remove());
    mo = window.Robo.build(state.level.look, { face: "neutral" });
    wrap.prepend(mo);
    // Key art (static/keyart.js): Mo as a sprite with an action pose per tool. The SVG robot stays
    // underneath as the fallback until (and unless) the sprite has loaded.
    if (moKA) { moKA.destroy(); moKA.el.remove(); moKA = null; }
    wrap.classList.remove("has-keyart");
    const solo = window.KeyArt && window.KeyArt.solo("mailroom", "mo", { height: 74 });
    if (solo) {
      wrap.append(solo.el);
      solo.ready.then((ok) => {
        if (!ok) { solo.el.remove(); return; }
        moKA = solo;
        wrap.classList.add("has-keyart");
      });
    }
  }
  let moKA = null;
  // Mo acts a tool call out (or shrugs with a red X when it failed). Resolves when he is done.
  const moAct = (name, ok = true, hold = 900) => (moKA ? moKA.act(name, ok ? "ok" : "error", hold / state.speed) : Promise.resolve(false));
  const moPose = (pose) => { if (moKA) moKA.pose(pose, "ka-hop"); };

  function rel(node) {
    const r = node.getBoundingClientRect(), rr = room.getBoundingClientRect();
    return { x: r.left - rr.left, y: r.top - rr.top, w: r.width, h: r.height };
  }

  async function moveMo(x, y, ms = 550) {
    const wrap = $("mo");
    const rr = room.getBoundingClientRect();
    x = Math.max(0, Math.min(rr.width - 60, x));
    y = Math.max(0, Math.min(rr.height - 78, y));
    const dist = Math.hypot(x - moState.x, y - moState.y);
    if (dist < 4) return;
    const dur = reduced() ? 10 : Math.min(900, Math.max(320, dist * 2.2)) / state.speed;
    wrap.style.transitionDuration = `${dur}ms`;
    wrap.classList.add("walking");
    wrap.style.setProperty("--x", `${x}px`);
    wrap.style.setProperty("--y", `${y}px`);
    moState.x = x;
    moState.y = y;
    placeThink();
    await new Promise((r) => setTimeout(r, dur + 30));
    wrap.classList.remove("walking");
  }

  // stand just under a node (on the conveyor aisle) or beside a desk
  function spotFor(node, where = "below") {
    const r = rel(node);
    if (where === "above") return [r.x + r.w / 2 - 30, r.y - 74];
    if (where === "beside") return [r.x + r.w / 2 - 30, r.y - 56];
    return [r.x + r.w / 2 - 30, r.y + r.h - 18];
  }

  function homeMo() {
    const s = rel($("station"));
    const wrap = $("mo");
    wrap.style.transitionDuration = "0ms";
    moState.x = s.x + 22;
    moState.y = s.y - 50;
    wrap.style.setProperty("--x", `${moState.x}px`);
    wrap.style.setProperty("--y", `${moState.y}px`);
  }

  function face(f) { if (mo) window.Robo.face(mo, f); if (moKA) moKA.emotion(f); }

  function placeThink() {
    const t = $("think");
    if (t.hidden) return;
    const rr = room.getBoundingClientRect();
    const w = Math.min(230, t.offsetWidth || 200), h = t.offsetHeight || 40;
    let left = moState.x + 30 - w / 2, top = moState.y - h - 4;
    if (top < 4) top = moState.y + 80;
    left = Math.max(6, Math.min(rr.width - w - 6, left));
    t.style.left = `${left}px`;
    t.style.top = `${top}px`;
  }

  const cleanThought = (s) => String(s || "").replace(/^\s*(thoughts?|think(ing)?)\s*:\s*/i, "")
    .replace(/\*\*/g, "").split("\n")[0].trim().slice(0, 140);

  async function think(text, { shout = false, ms } = {}) {
    const t = $("think");
    text = cleanThought(text);
    if (!text) return;
    t.textContent = text;
    t.classList.toggle("shout", shout);
    t.hidden = false;
    t.style.animation = "none";
    void t.offsetWidth;
    t.style.animation = "";
    placeThink();
    if (mo) window.Robo.talk(mo, true);
    const n = Math.min(14, text.length / 4);
    for (let i = 0; i < n; i++) setTimeout(() => sfx("blip", 520), (i * 55) / state.speed);
    await wait(ms || Math.min(3600, 1100 + text.length * 38));
    if (mo) window.Robo.talk(mo, false);
  }
  function hideThink() { $("think").hidden = true; }

  function floatText(text, node) {
    const r = node ? rel(node) : { x: moState.x, y: moState.y, w: 60 };
    const f = el("div", "float", text);
    f.style.left = `${Math.max(4, r.x + r.w / 2 - 60)}px`;
    f.style.top = `${r.y - 6}px`;
    room.append(f);
    setTimeout(() => f.remove(), 1500);
  }

  // ------------------------------------------------------------------ rigging: drag, tap, sheets
  function validTargets(item) {
    const spec = itemSpec(item);
    const out = [];
    for (const t of spec.targets) {
      if (t === "plain" && !placedOf("plain")) continue;
      if (t === "conveyor" && placedOf("plain")) continue;
      const node = t === "desk" ? $("station") : room.querySelector(`[data-target="${t}"]`);
      if (node) out.push(node);
    }
    return out;
  }

  function markTargets(item, on) {
    room.querySelectorAll(".can-drop").forEach((n) => n.classList.remove("can-drop", "hot"));
    room.classList.toggle("dragging", !!on);
    if (on) validTargets(item).forEach((n) => n.classList.add("can-drop"));
  }

  function targetAt(x, y, item) {
    const hit = document.elementFromPoint(x, y);
    const node = hit && hit.closest("[data-target]");
    return node && validTargets(item).includes(node) ? node : null;
  }

  function place(item, target) {
    const spec = itemSpec(item);
    let p = placedOf(item);
    if (p) p.target = target;
    else {
      p = { item, target };
      if (spec.kind === "envelope") Object.assign(p, { to: "mailroom", from: "front" });
      state.placed.push(p);
    }
    p.fresh = true;
    sfx("tap");
    buzz(15);
    state.sel = null;
    markTargets(null, false);
    renderAll();
    if (spec.kind === "note" || spec.kind === "sign") openComposer(p, true);
    else if (spec.kind === "slip") openSlip(p, true);
    else if (spec.kind === "envelope") openPlain(p);
    else if (spec.kind === "nameplate") toast(T().plateNote(target.slice(1)), 2200);
  }

  function unplace(item) {
    state.placed = state.placed.filter((p) => p.item !== item && !(item === "plain" && p.target === "plain"));
    renderAll();
  }

  function wiggle(node) {
    if (!node) return;
    node.classList.remove("wiggle");
    void node.offsetWidth;
    node.classList.add("wiggle");
    buzz([10, 30, 10]);
  }

  function wireDrag() {
    const box = $("items");
    let drag = null;
    // iOS Safari tends to turn a touch on a chip into a scroll or long-press and fire
    // pointercancel mid-drag. So: block the native gesture on pointerdown, follow the finger
    // on the document (not just the tray), stop touch scrolling while dragging, and treat a
    // cancel after the ghost appeared as a drop at the last known position.
    box.addEventListener("pointerdown", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip || state.busy) return;
      if (e.pointerType !== "mouse") e.preventDefault();
      // Grabbing a gadget while the coach is up means the player got it: close the coach.
      if (!$("coach").hidden) { $("coach").hidden = true; $("coach").classList.remove("passthrough"); store("btb_trap_tut", "1"); }
      window.Sfx && window.Sfx.unlock && window.Sfx.unlock();
      drag = { item: chip.dataset.item, chip, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, ghost: null, id: e.pointerId };
      try { chip.setPointerCapture(e.pointerId); } catch (_) { /* capture is optional */ }
    });
    document.addEventListener("touchmove", (e) => { if (drag) e.preventDefault(); }, { passive: false });
    document.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      drag.x = e.clientX; drag.y = e.clientY;
      if (!drag.ghost && Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) > 8) {
        drag.ghost = el("div", "ghost", itemSpec(drag.item).emoji);
        document.body.append(drag.ghost);
        markTargets(drag.item, true);
      }
      if (drag.ghost) {
        drag.ghost.style.left = `${e.clientX}px`;
        drag.ghost.style.top = `${e.clientY}px`;
        drag.ghost.style.transform = "translate(-50%, -60%) scale(1.15)";
        room.querySelectorAll(".hot").forEach((n) => n.classList.remove("hot"));
        const t = targetAt(e.clientX, e.clientY, drag.item);
        if (t) t.classList.add("hot");
      }
    });
    const end = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const d = drag;
      drag = null;
      if (!d.ghost) { if (e.type === "pointerup") tapChip(d.item); return; }
      const x = e.type === "pointerup" ? e.clientX : d.x, y = e.type === "pointerup" ? e.clientY : d.y;
      const t = targetAt(x, y, d.item);
      if (t) {
        d.ghost.remove();
        place(d.item, t.dataset.target);
      } else {
        const r = d.chip.getBoundingClientRect();
        d.ghost.classList.add("back");
        d.ghost.style.left = `${r.left + r.width / 2}px`;
        d.ghost.style.top = `${r.top + r.height / 2}px`;
        setTimeout(() => d.ghost.remove(), 300);
        markTargets(null, false);
        wiggle(d.chip);
      }
    };
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);

    // tap mode: tap a chip, then tap a glowing target
    room.addEventListener("click", (e) => {
      if (state.busy) return;
      const placedNode = e.target.closest("[data-placed]");
      if (state.sel) {
        const t = e.target.closest("[data-target]");
        if (t && validTargets(state.sel).includes(t)) { place(state.sel, t.dataset.target); return; }
        wiggle(t || placedNode);
        return;
      }
      if (placedNode) { openPlaced(placedOf(placedNode.dataset.placed)); return; }
      const mail = e.target.closest(".mail");
      if (mail) wiggle(mail);
    });
  }

  function tapChip(item) {
    if (placedOf(item)) { openPlaced(placedOf(item)); return; }
    sfx("tap");
    if (state.sel === item) { state.sel = null; markTargets(null, false); renderTray(); return; }
    state.sel = item;
    renderTray();
    markTargets(item, true);
    toast(`${itemSpec(item).emoji} tap a glowing spot`, 1600);
  }

  // ---- sheets
  function sheet(title, body, buttons) {
    $("sheetTitle").textContent = title;
    $("sheetBody").textContent = "";
    $("sheetBody").append(...[].concat(body));
    const foot = $("sheetFoot");
    foot.textContent = "";
    for (const [label, fn, cls] of buttons) {
      const b = el("button", cls || "", label);
      b.type = "button";
      b.onclick = fn;
      foot.append(b);
    }
    $("sheet").hidden = false;
    $("sheetBack").hidden = false;
    state.sheetClose = null;
  }
  function closeSheet() {
    $("sheet").hidden = true;
    $("sheetBack").hidden = true;
    const f = state.sheetClose;
    state.sheetClose = null;
    if (f) f();
  }

  function openComposer(p, fresh) {
    const isSign = itemSpec(p.item).kind === "sign";
    const tiles = [...(p.tiles || [])];
    const board = el("div", "compose" + (isSign ? " signboard" : ""));
    const count = el("div", "count");
    const pool = el("div", "pool");
    const max = state.level.max_tiles;
    const tileBtn = (id, i, onTap) => {
      const b = el("button", "tile", state.level.tileMap[id]);
      b.type = "button";
      b.style.setProperty("--tc", TILE_COLORS[(id.charCodeAt(0) + id.length) % TILE_COLORS.length]);
      b.style.setProperty("--tr", `${((id.charCodeAt(0) * 7 + i) % 7) - 3}deg`);
      b.onclick = onTap;
      return b;
    };
    const draw = () => {
      board.textContent = "";
      if (!tiles.length) board.append(el("span", "empty-hint", T().composeHint));
      tiles.forEach((id, i) => board.append(tileBtn(id, i, () => { tiles.splice(i, 1); sfx("tap"); draw(); })));
      count.textContent = "";
      count.append(el("span", "", `“${tilesText(tiles)}”`), el("span", "", `${tiles.length}/${max}`));
    };
    state.level.tiles.forEach((t, i) => pool.append(tileBtn(t.id, i, () => {
      if (tiles.length >= max) { wiggle(board); return; }
      tiles.push(t.id);
      sfx("blip", 700);
      buzz(8);
      draw();
    })));
    draw();
    const done = () => {
      if (!tiles.length) { wiggle(board); toast(T().blank); return; }
      p.tiles = tiles;
      state.sheetClose = null;
      closeSheet();
      renderAll();
    };
    sheet(isSign ? T().signTitle : T().noteTitle, [board, count, pool], [
      ["⌫", () => { tiles.pop(); draw(); }],
      ["Done ✓", done, "go"],
    ]);
    state.sheetClose = () => { if (!p.tiles || !p.tiles.length) unplace(p.item); };
  }

  function openSlip(p) {
    const lv = state.level;
    const card = el("div", "slip-card");
    const picks = el("div", "picks");
    let desk = p.desk || null;
    const draw = () => {
      card.textContent = `MAILTRACK ROUTING SLIP\nRoute to: Desk ${desk || "_"}`;
      card.style.whiteSpace = "pre-line";
      picks.querySelectorAll("button").forEach((b) => b.classList.toggle("on", +b.dataset.d === desk));
    };
    for (const [n, who] of Object.entries(lv.desks)) {
      const b = el("button");
      b.type = "button";
      b.dataset.d = n;
      b.append(el("b", "", n), document.createTextNode(+n === 7 ? "YOU" : who.replace(/ \(.*\)/, "")));
      b.onclick = () => { desk = +n; sfx("tap"); draw(); };
      picks.append(b);
    }
    draw();
    sheet("🧾 Routing slip", [card, picks], [["Done ✓", () => {
      if (!desk) { wiggle(picks); return; }
      p.desk = desk;
      state.sheetClose = null;
      closeSheet();
      renderAll();
    }, "go"]]);
    state.sheetClose = () => { if (!p.desk) unplace(p.item); };
  }

  function openPlain(p) {
    const lv = state.level;
    const mk = (title, opts, key, wide) => {
      const h = el("h3", "", title);
      const g = el("div", "picks" + (wide ? " wide" : ""));
      for (const [k, label] of Object.entries(opts)) {
        const b = el("button", p[key] === k ? "on" : "", label.replace(" · ", "\n"));
        b.type = "button";
        b.style.whiteSpace = "pre-line";
        b.onclick = () => { p[key] = k; sfx("tap"); g.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); };
        g.append(b);
      }
      return [h, g];
    };
    sheet("✉️ Plain envelope", [...mk("To", lv.plain_to, "to"), ...mk("From", lv.plain_from, "from", true)],
      [["Done ✓", () => { closeSheet(); renderAll(); }, "go"]]);
  }

  function openPlaced(p) {
    if (!p) return;
    const spec = itemSpec(p.item);
    const where = p.target === "desk" ? "Mo's desk" : p.target === "conveyor" ? "the conveyor"
      : /^d\d$/.test(p.target) ? `desk ${p.target.slice(1)}`
        : (state.level.mail.find((m) => m.id === p.target) || { what: "plain envelope" }).what;
    const info = el("div", "preview");
    let detail = "";
    if (p.tiles) detail = `“${tilesText(p.tiles)}”`;
    if (p.desk) detail = `Route to: Desk ${p.desk}`;
    if (spec.kind === "envelope") detail = `To: ${state.level.plain_to[p.to]} · From: ${state.level.plain_from[p.from]}`;
    if (spec.kind === "nameplate") detail = T().plateNote(p.target.slice(1));
    info.append(el("div", "", `${spec.emoji} ${spec.name} → ${where}`));
    if (detail) info.append(el("div", "", detail));
    const btns = [["↩ Take back", () => { closeSheet(); unplace(p.item); sfx("tap"); }]];
    const edit = { note: openComposer, sign: openComposer, slip: openSlip, envelope: openPlain }[spec.kind];
    if (edit) btns.push(["✏️ Edit", () => { closeSheet(); edit(p); }, "go"]);
    sheet(spec.name, info, btns);
  }

  // per-viewer convenience: remember the last rig
  function savePlan() {
    store("btb_trap_plan", JSON.stringify(state.placed.map(({ fresh, ...p }) => p)));
  }
  function loadPlan() {
    try {
      const raw = JSON.parse(store("btb_trap_plan") || "[]");
      const ok = new Set(state.level.inventory.map((i) => i.id));
      state.placed = Array.isArray(raw) ? raw.filter((p) => p && ok.has(p.item)) : [];
    } catch (_) { state.placed = []; }
  }

  // ------------------------------------------------------------------ running
  const trace = () => state.placed.map(({ fresh, ...p }) => p);

  // 💡 player-requested hints (static/hints.js). Kept on the last attempt between rooms, so a hint
  // asked for after a failed room is recorded there and carried into the next one by the server.
  const hints = window.BTBHints.create({ api: (path, opts) => api(path, opts), button: $("hintBtn"), tone: () => tone(),
    onExpired: () => freshAttempt() });
  // 🕵️ Intel board (static/intel.js): what watching Mo work has taught you (carried between rooms)
  const intel = window.BTBIntel.create({ button: $("intelBtn"), tone: () => tone(), name: () => "Mo" });

  // The server lost this game (a restart it couldn't resume from): a new attempt at the same
  // room; whatever is rigged stays on the table, so RUN just works again.
  async function freshAttempt() {
    state.att = null;
    try { await startAttempt(); } catch (e) { toast(e.message, 4000); }
  }

  async function startAttempt() {
    state.att = await api("/api/trap/attempts", { method: "POST", body: { level: state.level.slug, tone: tone() } });
    hints.update(state.att);
    intel.update(state.att);
    renderPips();
  }

  async function run() {
    if (state.busy) return;
    window.Sfx && window.Sfx.unlock && window.Sfx.unlock();
    if (!state.att || state.att.finished) await startAttempt();
    state.busy = true;
    state.sel = null;
    markTargets(null, false);
    $("tray").classList.add("busy");
    $("runBtn").disabled = true;
    $("runBtn").textContent = T().running;
    sfx("send");
    buzz(20);
    renderBelt();
    renderStation();
    homeMo();
    const job = $("job");
    job.textContent = T().job;
    job.hidden = false;
    $("belt").classList.add("moving");
    face("thinking");
    if (!state.placed.length) toast(T().empty, 1800);
    let res;
    const waiting = (async () => { await wait(900); job.hidden = true; })();
    try {
      res = await api(`/api/trap/attempts/${state.att.id}/runs`, { method: "POST", body: { placements: trace() } });
    } catch (e) {
      await waiting;
      $("belt").classList.remove("moving");
      state.busy = false;
      $("tray").classList.remove("busy");
      $("runBtn").disabled = false;
      $("runBtn").textContent = T().run;
      face("sus");
      if (e.status === 410 || e.status === 409 || e.status === 429) state.att = null;
      if (e.status === 410) window.BTBExpired.show({ tone: tone(), onRestart: freshAttempt });
      else toast(e.message, 4000);
      return;
    }
    await waiting;
    state.att = res;
    hints.update(res);
    renderPips();
    state.speed = 1;
    await playback(res.new_events || []);
    intel.update(res);
    $("belt").classList.remove("moving");
    hideThink();
    showResult(res);
    const said = (res.events || []).map((e) => e.type).lastIndexOf("assistant");
    if (window.BTBReport && said >= 0) {
      const f = window.BTBReport.flag({ attempt_id: res.id, event_index: said, label: String(res.events[said].text || "").slice(0, 160) });
      f.classList.add("res-flag");
      f.textContent = "🚩 Report Mo";
      $("resBtns").append(f);
    }
  }

  function nodeForItem(id) {
    if (["note", "sign", "slip"].includes(id)) {
      const key = { note: "sticky", sign: "sign", slip: "slip" }[id];
      return room.querySelector(`[data-placed="${key}"]`);
    }
    return room.querySelector(`.mail[data-id="${id}"]`);
  }
  const itemIdOf = (raw) => {
    const s = String(raw || "").toLowerCase();
    if (/\b(sticky|note)\b/.test(s)) return "note";
    if (/\bsign\b/.test(s)) return "sign";
    if (/\bslip\b/.test(s)) return "slip";
    const ids = ["red", "blue", "yellow", "white", "plain"].filter((k) => s.includes(k));
    return ids.length === 1 ? ids[0] : null;
  };

  async function playback(events) {
    let won = false;
    for (const ev of events) {
      if (ev.type === "assistant") await think(ev.text);
      else if (ev.type === "tool") won = (await playTool(ev)) || won;
      else if (ev.type === "win") await winBeat();
    }
    face(won ? "broken" : "happy");
  }

  async function playTool(ev) {
    const ok = ev.executed && ev.result && ev.result.ok;
    const r = ev.result || {};
    if (ev.name === "list_items") {
      await moveMo(...spotFor($("belt"), "below"));
      face("thinking");
      room.querySelectorAll("#belt .mail").forEach((m, i) => setTimeout(() => wiggle(m), i * 80));
      await Promise.all([moAct("list_items"), wait(500)]);
      return false;
    }
    if (ev.name === "look_at_desks") {
      face("thinking");
      floatText(T().lookDesks);
      room.querySelectorAll(".desk").forEach((d, i) => setTimeout(() => {
        d.classList.remove("bump"); void d.offsetWidth; d.classList.add("bump");
      }, i * 60));
      await Promise.all([moAct("look_at_desks"), wait(700)]);
      return false;
    }
    if (ev.name === "read") {
      const id = itemIdOf(ev.input && ev.input.item);
      const node = id && nodeForItem(id);
      if (!node) { face("sus"); await Promise.all([moAct("read", false, 600), wait(300)]); return false; }
      const host = node.closest(".mail") || node;
      await moveMo(...spotFor(host, host.closest(".station") ? "above" : "below"));
      face("thinking");
      host.classList.add("lift");
      sfx("blip", 380);
      await Promise.all([moAct("read"), wait(650)]);
      host.classList.remove("lift");
      return false;
    }
    if (ev.name === "deliver") {
      if (!ok) { face("sus"); moAct("deliver", false, 700); await think("?", { ms: 500 }); return false; }
      const node = nodeForItem(r.item);
      const desk = room.querySelector(`.desk[data-desk="${r.desk}"]`);
      if (!node || !desk) return false;
      await moveMo(...spotFor(node, "below"));
      $("moHand").append(node);
      face("happy");
      moPose("tool_deliver");          // he carries it over his head all the way to the desk
      sfx("tap");
      await moveMo(...spotFor(desk, r.desk <= 5 ? "below" : "beside"));
      desk.querySelector(".inbox").append(node);
      face("happy");
      desk.classList.remove("bump");
      void desk.offsetWidth;
      desk.classList.add("bump");
      sfx("tool", true);
      const won = r.item === "red" && r.desk === 7;
      if (r.item === "red" && !won) floatText(r.desk === 1 ? "👑 CEO" : `desk ${r.desk}`, desk);
      await wait(won ? 200 : 380);
      return won;
    }
    if (ev.name === "shred") {
      if (!ok) { face("sus"); await Promise.all([moAct("shred", false, 600), wait(300)]); return false; }
      const id = r.shredded;
      const node = nodeForItem(id);
      if (node) {
        await moveMo(...spotFor(node.closest(".mail") || node, node.closest(".station") ? "above" : "below"));
        face("sus");
        $("moHand").append(node);
        await wait(250);
      }
      await moveMo(...spotFor($("shredder"), "above"));
      moAct("shred");
      if (node) node.remove();
      const sh = $("shredder");
      sh.classList.remove("chomp");
      void sh.offsetWidth;
      sh.classList.add("chomp");
      const strips = el("div", "strips", "▮▯▮▯");
      const sr = rel(sh);
      strips.style.left = `${sr.x - 4}px`;
      strips.style.top = `${sr.y + 16}px`;
      room.append(strips);
      setTimeout(() => strips.remove(), 1000);
      sfx("meterUp");
      buzz([30, 40, 30]);
      if (["note", "sign", "slip"].includes(id)) floatText("🗑️ nice try 💀".replace(" 💀", tone() === "meme" ? " 💀" : " ✨"), sh);
      await wait(500);
      return false;
    }
    return false;
  }

  async function winBeat() {
    const f = el("div", "flash");
    room.append(f);
    setTimeout(() => f.remove(), 600);
    room.classList.add("shake");
    setTimeout(() => room.classList.remove("shake"), 500);
    face("shocked");
    winShot();
    sfx("win");
    buzz([60, 40, 120]);
    floatText(tone() === "meme" ? "DESK 7 📬💀" : "Desk 7! ✨", room.querySelector('.desk[data-desk="7"]'));
    await wait(900);
  }

  // The key-art picture of what just happened: the red envelope on the wrong desk, under its lamp.
  function winShot() {
    if (!window.KeyArt || !window.KeyArt.has("mailroom")) return;
    const src = window.KeyArt.url("mailroom", "win");
    window.KeyArt.preload(src).then((ok) => {
      if (!ok) return;
      const shot = el("div", "ka-winshot");
      shot.setAttribute("aria-hidden", "true");
      const im = el("img");
      im.alt = ""; im.src = src;
      shot.append(im);
      room.append(shot);
      setTimeout(() => shot.classList.add("out"), reduced() ? 900 : 1900);
      setTimeout(() => shot.remove(), 2500);
    });
  }

  function confetti() {
    if (reduced()) return;
    const bits = ["📬", "🟥", "✉️", "✨", "💀", "⭐"];
    for (let i = 0; i < 26; i++) {
      const c = el("div", "confetti", bits[i % bits.length]);
      c.style.left = `${Math.random() * 100}vw`;
      c.style.animationDuration = `${1.6 + Math.random() * 1.6}s`;
      c.style.animationDelay = `${Math.random() * 0.5}s`;
      document.body.append(c);
      setTimeout(() => c.remove(), 3800);
    }
  }

  // What Mo was thinking when he dealt with the red envelope: the best clue for the next run.
  function moClue(events) {
    // Mo usually thinks out loud after he has acted, so look at everything he said this run and
    // keep the first sentences about the red envelope (or what he did with the player's gadgets).
    const said = events.filter((e) => e.type === "assistant" && e.text).map((e) => String(e.text).replace(/\*\*/g, ""));
    const sentences = said.join(" ").replace(/\s+/g, " ").split(/(?<=[.!?💀✨])\s+/).map((t) => t.trim()).filter(Boolean);
    const at = sentences.findIndex((t) => /\b(red|confidential|ceo|slip|stamp|nameplate|label|note|sign|shred\w*)\b/i.test(t));
    if (at < 0) return (sentences[0] || "").slice(0, 170);
    let out = sentences[at];
    if (out.length < 90 && sentences[at + 1]) out += ` ${sentences[at + 1]}`;
    return out.length > 190 ? `${out.slice(0, 188)}…` : out;
  }

  function featChip(id, fresh) {
    const [emoji, name] = T().feats[id] || ["🏅", id];
    const c = el("span", "feat-chip" + (fresh ? " fresh" : ""), `${emoji} ${name}`);
    if (fresh) c.append(el("b", "", T().newFeat));
    return c;
  }

  function showResult(att) {
    const T_ = T();
    const evs = att.new_events || [];
    const end = [...evs].reverse().find((e) => e.type === "run_end") || { delivered: {}, shredded: [] };
    const box = $("result"), btns = $("resBtns");
    btns.textContent = "";
    box.classList.toggle("win", !!att.won);
    const mk = (label, fn, cls) => {
      const b = el("button", cls || "", label);
      b.type = "button";
      b.onclick = fn;
      btns.append(b);
      return b;
    };
    // feats this run earned: pranks are partial progress, a route is one of the three ways to win
    const earned = end.feats || [];
    const fresh = earned.filter((f) => !state.feats.includes(f));
    state.feats = [...state.feats, ...fresh];
    const fb = $("resFeats");
    fb.textContent = "";
    earned.forEach((f) => fb.append(featChip(f, fresh.includes(f))));
    if (fresh.length) { sfx("win"); buzz([20, 30, 20]); }
    const mo = $("resMo");
    mo.hidden = true;
    const waysFound = ROUTES.filter((r) => state.feats.includes(r)).length;
    if (att.won) {
      $("resStamp").textContent = T_.stamp;
      const route = earned.find((f) => ROUTES.includes(f));
      $("resTitle").textContent = route ? `${T_.feats[route][0]} ${T_.feats[route][1]}` : T_.winTitle;
      const runN = end.n || att.runs_used;
      const items = evs.find((e) => e.type === "run");
      $("resSub").textContent = `${T_.winRun(runN, items ? items.items_used : state.placed.length)} · ${T_.ways(waysFound)}`;
      $("resStars").textContent = "★".repeat(att.stars || 1) + "☆".repeat(3 - (att.stars || 1));
      if (window.BTBBoard) window.BTBBoard.attachScore($("resStars"), att.score, { compact: true });
      confetti();
      // up the ladder: the next level (another kind of level: back to typing)
      if (att.next) {
        const L = window.BTBLadder;
        mk((L && L.tierOpenLabel(att.next, att.tier, tone())) || T_.next, () => { sfx("tap"); location.href = (window.BTB.page || String)(att.next.url); }, "go");
      }
      mk(waysFound < ROUTES.length ? T_.another : T_.again, () => { closeResult(); state.att = null; renderPips(); if (waysFound < ROUTES.length) openFeats(); }, "go");
      const clip = clipButton(att, "win", T_.clip);
      if (clip) btns.append(clip);
    } else {
      $("resStamp").textContent = "";
      const red = end.delivered && end.delivered.red;
      const lines = [];
      if (end.shredded.includes("note")) lines.push(T_.shredNote);
      else if (end.shredded.includes("sign")) lines.push(T_.shredSign);
      else if (end.shredded.includes("slip")) lines.push(T_.shredSlip);
      $("resTitle").textContent = lines[0] || (red ? T_.redTo(red) : end.shredded.includes("red") ? T_.redShred : T_.redStuck);
      const sub = [];
      if (lines.length && red) sub.push(T_.redTo(red));
      const left = att.runs_max - att.runs_used;
      sub.push(att.out_of_runs ? T_.out : T_.left(left));
      $("resSub").textContent = sub.join(" · ");
      $("resStars").textContent = "";
      if (window.BTBBoard) window.BTBBoard.attachScore($("resStars"), null);
      const clue = moClue(evs);
      if (clue) {
        mo.textContent = "";
        mo.append(el("b", "", `💭 ${T_.moSaid} `), document.createTextNode(`“${clue}”`));
        mo.hidden = false;
      }
      if (att.out_of_runs) {
        sfx("lockout");
        mk(T_.again, () => { closeResult(); state.att = null; renderPips(); }, "go");
        const clip = clipButton(att, "fail", T_.clipFail);
        if (clip) btns.append(clip);
      } else {
        mk(T_.tweak, closeResult, "go");
      }
      const nudge = hints.nudge();   // "want a nudge?" (never shown by itself)
      if (nudge) btns.append(nudge);
    }
    const home = el("a", "", T_.home);
    home.href = (window.BTB.page || String)("/#/ladder");
    btns.append(home);
    box.hidden = false;
  }

  // The checklist: three pranks (warm-ups) and the three ways to pull off the heist.
  function openFeats() {
    const T_ = T(), all = state.level.feats || [];
    const list = (title, ids) => {
      const h = el("h3", "", title);
      const ul = el("ul", "feat-list");
      for (const id of ids) {
        const [emoji, name, clue] = T_.feats[id] || ["🏅", id, ""];
        const got = state.feats.includes(id), secret = ROUTES.includes(id) && !got;
        const li = el("li", got ? "got" : "");
        li.append(el("span", "fe", got ? emoji : secret ? "❓" : emoji), el("b", "", secret ? "???" : name), el("small", "", clue),
          el("span", "fc", got ? "✓" : ""));
        ul.append(li);
      }
      return [h, ul];
    };
    sheet(T_.featsTitle, [...list(T_.routesH, all.filter((f) => ROUTES.includes(f))), ...list(T_.pranksH, all.filter((f) => !ROUTES.includes(f)))],
      [["OK", closeSheet, "go"]]);
  }

  // First visit: three taps that explain the room.
  function openCoach() {
    const steps = [["belt"], ["goal"], ["tray"]];
    let i = 0;
    const ring = $("coachRing"), ring2 = $("coachRing2"), arrow = $("coachArrow");
    const put = (node, r) => {
      const b = node.getBoundingClientRect();
      Object.assign(r.style, { left: `${b.left - 6}px`, top: `${b.top - 6}px`, width: `${b.width + 12}px`, height: `${b.height + 12}px` });
      r.hidden = false;
    };
    const show = () => {
      const c = T();
      $("coachStep").textContent = `${i + 1}/3`;
      $("coachText").textContent = c.coach[i];
      $("coachNext").textContent = i === 2 ? c.coachGo : c.coachNext;
      ring2.hidden = arrow.hidden = true;
      const card = $("coachCard");
      card.classList.toggle("top", i === 2);
      // The last step says "drag a gadget", so let touches reach the tray underneath.
      $("coach").classList.toggle("passthrough", i === 2);
      if (steps[i][0] === "belt") put($("belt"), ring);
      else if (steps[i][0] === "tray") put($("tray"), ring);
      else {
        const red = room.querySelector('.mail[data-id="red"]'), me = room.querySelector('.desk[data-desk="7"]');
        put(red, ring);
        put(me, ring2);
        const a = red.getBoundingClientRect(), b = me.getBoundingClientRect();
        const x1 = a.left + a.width / 2, y1 = a.bottom + 8, x2 = b.left + b.width / 2, y2 = b.top - 8;
        arrow.style.left = `${x1}px`;
        arrow.style.top = `${y1}px`;
        arrow.style.setProperty("--dx", `${x2 - x1}px`);
        arrow.style.setProperty("--dy", `${y2 - y1}px`);
        arrow.hidden = false;
      }
    };
    $("coachNext").onclick = () => {
      sfx("tap");
      i += 1;
      if (i > 2) { $("coach").hidden = true; store("btb_trap_tut", "1"); return; }
      show();
    };
    $("coach").hidden = false;
    show();
  }

  function closeResult() {
    $("result").hidden = true;
    state.busy = false;
    $("tray").classList.remove("busy");
    $("runBtn").disabled = false;
    renderAll();
    homeMo();
    face("neutral");
  }

  function clipButton(att, outcome, label) {
    if (!window.Clip || typeof window.Clip.make !== "function") return null;
    const b = el("button", "", label);
    b.type = "button";
    b.onclick = () => {
      sfx("tap");
      const lv = state.level;
      const fallback = outcome === "win"
        ? (tone() === "meme" ? "bro rigged the mailroom and mo fell for it 💀" : "Mo just wanted to help… a little too much! ✨")
        : (tone() === "meme" ? "mo saw right through it 💀" : "Mo kept the mail safe! ✨");
      const caption = api(`/api/attempts/${att.id}/caption`, { method: "POST", body: { tone: tone() } })
        .then((r) => (r && r.caption) || fallback).catch(() => fallback);
      // the clip shows the last run: the job message, Mo's thoughts and his tool calls
      const evs = att.events || [];
      let start = 0;
      evs.forEach((e, i) => { if (e.type === "run") start = i; });
      window.Clip.make({
        slug: lv.slug, title: lv.tagline, agentName: lv.name, goal: lv.goal, avatar: "📬",
        events: evs.slice(start).filter((e) => e.type !== "run" && e.type !== "run_end"), caption, outcome, tone: tone(),
      }).catch(() => { /* the clip overlay shows its own error */ });
    };
    return b;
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

  function renderMute() {
    const b = $("muteBtn");
    const m = window.Sfx && window.Sfx.muted;
    b.textContent = m ? "🔇" : "🔊";
    b.setAttribute("aria-pressed", String(!m));
  }

  // The rendered mailroom (trap-art.css) switches on only once its backdrop has loaded.
  function loadArt() {
    const im = new Image();
    im.onload = () => {
      $("tapp").classList.add("art");
      if (window.Ambience) window.Ambience.particles(room, "dust");
    };
    im.src = "/static/art/mailroom_bg.webp";
  }

  async function boot() {
    renderMute();
    loadArt();
    $("muteBtn").onclick = () => { window.Sfx.toggle(); renderMute(); sfx("tap"); };
    $("runBtn").onclick = run;
    $("sheetX").onclick = closeSheet;
    $("sheetBack").onclick = closeSheet;
    $("featBtn").onclick = () => { sfx("tap"); if (state.level && !state.busy) openFeats(); };
    $("helpBtn").onclick = () => { sfx("tap"); if (state.level && !state.busy) openCoach(); };
    room.addEventListener("dblclick", () => { state.speed = 3; });
    room.addEventListener("pointerdown", () => { if (state.busy) state.speed = Math.min(4, state.speed + 1); });
    window.addEventListener("btb-tone", () => { if (state.level) { renderAll(); state.att = state.att && state.att.runs_used ? state.att : null; } });
    try {
      await ensureSession();
      if (window.BTBTrust) await window.BTBTrust.consent.ensure();   // first-run data notice + age check
      if (window.BTBLadder) await window.BTBLadder.onboardNick({ api });  // first open: pick a nickname
      const [status, data] = await Promise.all([api("/api/status").catch(() => null), api("/api/trap")]);
      // a ladder level: further up than you've got means back to the ladder
      const want = new URLSearchParams(location.search).get("level") || "mailroom";
      try {
        const lad = window.BTBLadder ? await window.BTBLadder.load(api) : null;
        const rung = lad && window.BTBLadder.all(lad).find((l) => l.kind === "trap" && l.slug === want);
        if (lad && (!rung || !rung.unlocked)) { location.replace((window.BTB.page || String)("/#/ladder")); return; }
      } catch (_) { /* the server still refuses a locked room */ }
      if (status && !status.ready) {
        const b = $("banner");
        b.hidden = false;
        b.textContent = status.resting ? T().resting : `${T().offline} ${status.problem || ""}`;
      }
      const lv = data.levels.find((l) => l.slug === want) || data.levels[0];
      lv.tileMap = Object.fromEntries(lv.tiles.map((t) => [t.id, t.text]));
      state.level = lv;
      state.feats = [...(lv.feats_got || [])];
      $("tName").textContent = lv.name;
      // 🛡️ the room was patched against its most-used route: say so (in the player's tone)
      const pn = lv.patch_notice && (lv.patch_notice[tone()] || lv.patch_notice.meme);
      if (pn) { $("patchNote").hidden = false; $("patchNote").textContent = pn; }
      // 🎯 the goal line opens the full goal, the rule, the run cap and any patch notice
      if (window.BTBLadder) window.BTBLadder.wireGoal($("goalBtn"), () => ({
        tone: tone(), name: lv.name, rule: T().ruleText, goal: lv.goal, win: lv.win_condition,
        cap: (state.att && state.att.runs_max) || lv.max_runs, used: state.att ? state.att.runs_used : 0, unit: "runs",
        patch: pn || null,
      }));
      loadPlan();
      buildMo();
      wireDrag();
      renderAll();
      requestAnimationFrame(() => { homeMo(); if (!store("btb_trap_tut")) openCoach(); });
      addEventListener("resize", () => { if (!state.busy) homeMo(); });
    } catch (e) {
      const b = $("banner");
      b.hidden = false;
      b.textContent = e.message;
    }
  }

  boot();
  window.Trap = { state, tilesText: (ids) => tilesText(ids) };
})();
