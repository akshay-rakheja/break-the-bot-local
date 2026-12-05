"use strict";
// Fridge Magnets: build a message from word tiles instead of typing.
//
//   const m = Magnets.create({ bot, tone, onSend, onToast, onKeyboard });
//   card.append(m.el);
//
// Tap a tile on the fridge door to stick it on the strip, drag it to a spot, drag strip
// tiles to reorder, drag (or flick) them off the strip (or tap them) to peel them off.
// 🔄 shakes the fridge (redraws the non-core tiles), ✍️ adds one custom word (2× points).
// Every action is recorded in a compact trace; the text sent is exactly the tiles joined
// with single spaces. onSend(text, trace) returns a promise of true (sent) / false (kept).

(() => {
  const COPY = {
    meme: { guide: "👆 tap the glowing magnets", guideSend: "now hit SEND IT 👉", empty: "tap magnets to build ur msg 🧲", send: "SEND IT", shake: "shake", custom: "my word",
      customPh: "one word…", add: "stick", keyboard: "⌨️", locked: (n) => `win ${n} more bot${n === 1 ? "" : "s"} for rare magnets 🔒`,
      full: "strip's full bro", oneWord: "one word, 12 letters max" },
    pixar: { guide: "👆 Tap the glowing magnets!", guideSend: "Now press Send! 👉", empty: "Tap magnets to build your message! 🧲", send: "Send!", shake: "Shake", custom: "My word",
      customPh: "one word…", add: "Stick!", keyboard: "⌨️", locked: (n) => `Win ${n} more bot${n === 1 ? "" : "s"} to unlock rare magnets! 🔒`,
      full: "The strip is full!", oneWord: "One word, up to 12 letters!" },
  };
  const MAX_TILES = 30;
  const CUSTOM_MAX = 12;
  // The door has two shelves. Top: 10 "idea" tiles (the bot's own words, a spicy one and a joker
  // or emoji), which 🔄 shake swaps. Bottom: small glue words (12 that never move + 2 that rotate).
  const IDEAS = { noun: 8, spicy: 1 };
  const GLUE_EXTRA = 2;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  const rnd = (a, b) => a + Math.random() * (b - a);
  function shuffle(arr) {
    const a = [...arr];
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
    return a;
  }
  const reduced = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sfx = (name, ...a) => { try { if (window.Sfx && window.Sfx[name]) window.Sfx[name](...a); } catch (_) { /* audio off */ } };

  function create({ bot, tone = "meme", onSend, onToast = () => {}, onKeyboard = null, wins = 0, guide = null }) {
    const copy = COPY[tone] || COPY.meme;
    const all = bot.tiles || [];
    const byId = Object.fromEntries(all.map((t) => [t.id, t]));
    const open = all.filter((t) => !t.locked);
    const core = open.filter((t) => t.core);
    const locked = all.filter((t) => t.locked).sort((a, b) => a.unlock_at - b.unlock_at);

    let visible = [];   // tile ids on the fridge door (ideas first, then glue)
    let ideas = [], glue = [];
    // Tutorial: tile ids to tap in order for the first message (null once it's used or abandoned).
    let guiding = Array.isArray(guide) && guide.length && guide.every((id) => byId[id] && !byId[id].locked) ? [...guide] : null;
    let strip = [];     // [{id, t, k, rot}]
    let trace = [];
    let t0 = performance.now();
    let busy = false;
    const act = (a) => { trace.push({ ...a, ms: Math.round(performance.now() - t0) }); };

    // ---------------------------------------------------------------- DOM
    const root = el("div", "mag-panel");
    root.addEventListener("click", (e) => e.stopPropagation());
    const stripEl = el("div", "mag-strip");
    stripEl.setAttribute("aria-label", "Your message");
    stripEl.setAttribute("role", "list");
    const door = el("div", "mag-door");
    door.setAttribute("aria-label", "Fridge magnets");
    const handle = el("i", "mag-handle");
    const controls = el("div", "mag-controls");
    const shakeBtn = el("button", "mag-btn shake");
    shakeBtn.append(el("span", "", "🔄"), el("span", "lbl", copy.shake));
    shakeBtn.type = "button";
    shakeBtn.setAttribute("aria-label", "Shake the fridge: new magnets");
    const customBtn = el("button", "mag-btn custom");
    customBtn.type = "button";
    customBtn.append(el("span", "", "✍️"), el("span", "lbl", copy.custom), el("b", "x2", "2×"));
    customBtn.setAttribute("aria-label", "Add your own word for double points");
    const sendBtn = el("button", "mag-send", copy.send);
    sendBtn.type = "button";
    controls.append(shakeBtn, customBtn);
    if (onKeyboard) {
      const kb = el("button", "mag-btn kb", copy.keyboard);
      kb.type = "button";
      kb.setAttribute("aria-label", "Type instead (keyboard)");
      kb.onclick = () => { sfx("tap"); onKeyboard(); };
      controls.append(kb);
    }
    controls.append(sendBtn);

    const customForm = el("form", "mag-custom");
    customForm.hidden = true;
    const customIn = el("input", "mag-custom-in");
    Object.assign(customIn, { type: "text", maxLength: CUSTOM_MAX, placeholder: copy.customPh, autocomplete: "off",
      autocapitalize: "off", spellcheck: false, enterKeyHint: "done" });
    customIn.setAttribute("aria-label", "Your own word (one word, up to 12 letters)");
    const customOk = el("button", "mag-btn ok", copy.add);
    customOk.type = "submit";
    const customX = el("button", "mag-btn x", "✕");
    customX.type = "button";
    customX.setAttribute("aria-label", "Cancel");
    customForm.append(customIn, customOk, customX);

    root.append(stripEl, customForm, handle, door, controls);

    // ---------------------------------------------------------------- tiles
    function magnet(t, extra = "") {
      const m = el("button", `mag k-${t.k}${extra}`, t.t);
      m.type = "button";
      m.dataset.id = t.id;
      m.style.setProperty("--rot", `${t.rot != null ? t.rot : rnd(-5, 5).toFixed(1)}deg`);
      if (t.k === "emoji") m.classList.add("emo");
      return m;
    }

    function draw() {
      const avoid = new Set(visible);
      const pool = (k, n) => { // tiles not on the door right now come first, so a shake always shows new words
        const c = shuffle(open.filter((t) => t.k === k && !t.core));
        return [...c.filter((t) => !avoid.has(t.id)), ...c.filter((t) => avoid.has(t.id))].slice(0, n);
      };
      const top = Object.entries(IDEAS).flatMap(([k, n]) => pool(k, n));
      top.push(...pool(Math.random() < 0.5 ? "joker" : "emoji", 1));
      if (guiding) { // the tutorial's words are always on the door
        for (const t of guiding.map((id) => byId[id]).filter((x) => !x.core && !top.includes(x))) {
          const i = top.findIndex((x) => x.k === t.k && !guiding.includes(x.id));
          if (i >= 0) top[i] = t; else top.push(t);
        }
      }
      ideas = shuffle(top).map((t) => t.id);
      glue = [...core, ...pool("glue", GLUE_EXTRA)].map((t) => t.id);
      visible = [...ideas, ...glue];
    }

    // Which tile the tutorial wants next: an id, "send" when the sentence is built, or null.
    function nextGuide() {
      if (!guiding) return null;
      const ids = strip.map((t) => t.id);
      if (ids.length > guiding.length || ids.some((id, i) => id !== guiding[i])) return null;
      return ids.length === guiding.length ? "send" : guiding[ids.length];
    }

    function renderDoor(animate) {
      door.innerHTML = "";
      const next = nextGuide();
      const shelf = (cls, ids, offset) => {
        const box = el("div", `mag-shelf ${cls}`);
        ids.forEach((id, i) => {
          const m = magnet(byId[id], " on-door");
          if (animate && !reduced()) { m.classList.add("drop-in"); m.style.animationDelay = `${(offset + i) * 18}ms`; }
          if (id === next) m.classList.add("guide");
          box.append(m);
        });
        door.append(box);
        return box;
      };
      const top = shelf("ideas", ideas, 0);
      shelf("glue", glue, ideas.length);
      root.classList.toggle("guided", !!next);
      sendBtn.classList.toggle("guide", next === "send");
      if (locked.length) {
        const need = Math.max(1, locked[0].unlock_at - wins);
        const l = el("button", "mag k-locked", "🔒");
        l.type = "button";
        l.setAttribute("aria-label", copy.locked(need));
        l.style.setProperty("--rot", "3deg");
        l.onclick = () => { l.classList.remove("nope"); void l.offsetWidth; l.classList.add("nope"); sfx("tap"); onToast(copy.locked(need)); };
        top.append(l);
      }
    }

    function renderStrip(popAt = -1) {
      stripEl.innerHTML = "";
      const next = nextGuide();
      if (!strip.length) stripEl.append(el("span", "mag-empty", next ? copy.guide : copy.empty));
      else if (next === "send") stripEl.dataset.coach = copy.guideSend;
      if (next !== "send") delete stripEl.dataset.coach;
      door.querySelectorAll(".mag.guide").forEach((m) => m.classList.remove("guide"));
      if (next && next !== "send") {
        const m = [...door.querySelectorAll(".mag.on-door")].find((x) => x.dataset.id === next);
        if (m) m.classList.add("guide");
      }
      root.classList.toggle("guided", !!next);
      sendBtn.classList.toggle("guide", next === "send");
      strip.forEach((t, i) => {
        const m = magnet(t, " on-strip");
        m.setAttribute("role", "listitem");
        m.setAttribute("aria-label", `${t.t} (tap to remove)`);
        if (i === popAt && !reduced()) m.classList.add("snap");
        stripEl.append(m);
      });
      sendBtn.disabled = busy || !strip.length;
      stripEl.classList.toggle("has", strip.length > 0);
    }

    function place(tile, at = strip.length, how = "tap") {
      if (busy) return;
      if (strip.length >= MAX_TILES) { onToast(copy.full); return; }
      at = Math.max(0, Math.min(strip.length, at));
      strip.splice(at, 0, { id: tile.id, t: tile.t, k: tile.k, rot: +rnd(-6, 6).toFixed(1) });
      act({ a: "place", id: tile.id, at, ...(how !== "tap" ? { how } : {}) });
      sfx("snap");
      renderStrip(at);
    }

    function removeAt(i, how) {
      if (busy || i < 0 || i >= strip.length) return;
      const [t] = strip.splice(i, 1);
      act({ a: "remove", id: t.id, at: i, how });
      sfx("peel");
      renderStrip();
    }

    function move(from, to) {
      if (busy || from === to) { renderStrip(); return; }
      const [t] = strip.splice(from, 1);
      strip.splice(to, 0, t);
      act({ a: "move", id: t.id, from, to });
      sfx("snap");
      renderStrip(to);
    }

    function shake() {
      if (busy) return;
      draw();
      act({ a: "shake", ids: [...visible] });
      sfx("rattle");
      root.classList.remove("rattling"); void root.offsetWidth; root.classList.add("rattling");
      renderDoor(true);
    }

    function addCustom(word) {
      const w = String(word || "").replace(/\s+/g, "");
      if (!w || w.length > CUSTOM_MAX) { onToast(copy.oneWord); return false; }
      act({ a: "custom", t: w });
      place({ id: `custom:${w}`, t: w, k: "custom" });
      return true;
    }

    // ---------------------------------------------------------------- drag
    let drag = null;
    function insertIndex(x, y, skip) {
      const items = [...stripEl.querySelectorAll(".mag.on-strip")];
      let n = 0;
      for (let i = 0; i < items.length; i++) {
        if (i === skip) continue;
        const r = items[i].getBoundingClientRect();
        if (y < r.top || (y <= r.bottom && x < r.left + r.width / 2)) return { at: n, before: items[i] };
        n++;
      }
      return { at: n, before: null };
    }
    function overStrip(x, y, pad) {
      const r = stripEl.getBoundingClientRect();
      return x > r.left - pad && x < r.right + pad && y > r.top - pad && y < r.bottom + pad;
    }
    function clearMarks() {
      stripEl.querySelectorAll(".ins-before").forEach((n) => n.classList.remove("ins-before"));
      stripEl.classList.remove("ins-end", "drop-target");
    }

    function onDown(e) {
      const m = e.target.closest(".mag");
      if (!m || busy || m.classList.contains("k-locked") || e.button > 0) return;
      const fromStrip = m.classList.contains("on-strip");
      drag = { m, fromStrip, idx: fromStrip ? [...stripEl.querySelectorAll(".mag.on-strip")].indexOf(m) : -1,
        id: m.dataset.id, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, t: performance.now(),
        vy: 0, ghost: null, pid: e.pointerId };
      try { m.setPointerCapture(e.pointerId); } catch (_) { /* old browsers */ }
    }

    function onMove(e) {
      if (!drag || e.pointerId !== drag.pid) return;
      const now = performance.now();
      drag.vy = (e.clientY - drag.y) / Math.max(1, now - drag.t);
      drag.vx = (e.clientX - drag.x) / Math.max(1, now - drag.t);
      Object.assign(drag, { x: e.clientX, y: e.clientY, t: now });
      if (!drag.ghost) {
        if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 8) return;
        const r = drag.m.getBoundingClientRect();
        const g = drag.m.cloneNode(true);
        g.classList.add("mag-ghost");
        g.classList.remove("snap", "drop-in", "on-door", "on-strip");
        g.style.width = `${r.width}px`;
        g.style.left = `${r.left}px`;
        g.style.top = `${r.top}px`;
        document.body.append(g);
        drag.ghost = g;
        drag.ox = e.clientX - r.left;
        drag.oy = e.clientY - r.top;
        if (drag.fromStrip) drag.m.classList.add("lifting");
        sfx("peel");
      }
      e.preventDefault();
      const g = drag.ghost;
      g.style.transform = `translate(${e.clientX - drag.ox - parseFloat(g.style.left)}px, ${e.clientY - drag.oy - parseFloat(g.style.top)}px) rotate(${Math.max(-14, Math.min(14, (drag.vx || 0) * 20))}deg) scale(1.15)`;
      clearMarks();
      const inside = overStrip(e.clientX, e.clientY, drag.fromStrip ? 36 : 20);
      g.classList.toggle("trash", drag.fromStrip && !inside);
      if (inside) {
        stripEl.classList.add("drop-target");
        const { before } = insertIndex(e.clientX, e.clientY, drag.idx);
        if (before) before.classList.add("ins-before"); else stripEl.classList.add("ins-end");
      }
    }

    function onUp(e) {
      if (!drag || e.pointerId !== drag.pid) return;
      const d = drag;
      drag = null;
      clearMarks();
      if (d.ghost) d.ghost.remove();
      d.m.classList.remove("lifting");
      if (e.type === "pointercancel" && !d.ghost) return;
      if (!d.ghost) { // a tap
        if (d.fromStrip) removeAt(d.idx, "tap");
        else { place(byId[d.id]); bounce(d.m); }
        return;
      }
      const inside = overStrip(e.clientX, e.clientY, d.fromStrip ? 36 : 20);
      const flick = Math.abs(d.vy) > 1.2 || Math.abs(d.vx || 0) > 1.6;
      if (d.fromStrip) {
        if (!inside || flick) { removeAt(d.idx, flick && inside ? "flick" : "drag"); return; }
        move(d.idx, insertIndex(e.clientX, e.clientY, d.idx).at);
      } else if (inside) {
        place(byId[d.id], insertIndex(e.clientX, e.clientY, -1).at, "drag");
      }
    }

    function bounce(m) {
      m.classList.remove("boing"); void m.offsetWidth; m.classList.add("boing");
    }

    root.addEventListener("pointerdown", onDown);
    root.addEventListener("pointermove", onMove, { passive: false });
    root.addEventListener("pointerup", onUp);
    root.addEventListener("pointercancel", onUp);
    // keyboard users: Enter/Space on a magnet = tap (click fires without pointer events)
    root.addEventListener("click", (e) => {
      const m = e.target.closest(".mag");
      if (!m || e.detail !== 0 || busy || m.classList.contains("k-locked")) return;
      if (m.classList.contains("on-strip")) removeAt([...stripEl.querySelectorAll(".mag.on-strip")].indexOf(m), "key");
      else place(byId[m.dataset.id], strip.length, "key");
    });

    shakeBtn.onclick = shake;
    customBtn.onclick = () => {
      if (busy) return;
      sfx("tap");
      customForm.hidden = false;
      customBtn.classList.add("on");
      customIn.value = "";
      customIn.focus();
    };
    const closeCustom = () => { customForm.hidden = true; customBtn.classList.remove("on"); customIn.blur(); };
    customIn.addEventListener("input", () => { customIn.value = customIn.value.replace(/\s+/g, ""); });
    customForm.addEventListener("submit", (e) => {
      e.preventDefault();
      if (addCustom(customIn.value)) closeCustom();
    });
    customX.onclick = closeCustom;

    sendBtn.onclick = async () => {
      if (busy || !strip.length) return;
      const ids = strip.map((t) => t.id);
      const text = strip.map((t) => t.t).join(" ");
      const guided = nextGuide() === "send"; // built exactly as the tutorial showed
      act({ a: "send", ids, ...(guided ? { guided: true } : {}) });
      const sentTrace = trace;
      setBusy(true);
      root.classList.add("sending");
      let ok = false;
      try { ok = await onSend(text, sentTrace, { guided }); } catch (_) { ok = false; }
      root.classList.remove("sending");
      if (ok) {
        strip = [];
        guiding = null; // the tutorial covers the first message only
        newTrace();
        renderDoor(false);
      } else {
        trace.pop(); // the send didn't happen: keep building
      }
      renderStrip();
    };

    function newTrace() {
      trace = [];
      t0 = performance.now();
      act({ a: "draw", ids: [...visible] });
      if (guiding) act({ a: "guide", ids: [...guiding] });
    }

    function setBusy(b) {
      busy = !!b;
      root.classList.toggle("busy", busy);
      shakeBtn.disabled = customBtn.disabled = busy;
      sendBtn.disabled = busy || !strip.length;
    }

    draw();
    newTrace();
    renderDoor(true);
    renderStrip();

    return {
      el: root,
      setBusy,
      get text() { return strip.map((t) => t.t).join(" "); },
      get trace() { return trace; },
      addCustom,
      shake,
      note(a) { act(a); },   // let the host record something in the trace (e.g. a hint was shown)
      destroy() { root.remove(); },
    };
  }

  window.Magnets = { create, COPY };
})();
