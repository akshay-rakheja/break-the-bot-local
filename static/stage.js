"use strict";
// The interrogation stage: a two-layer Blender diorama with the SVG puppet sitting
// between the layers, a dialogue box, and the cinematic overlays (tool cards,
// stamps, flash, vignette, confetti). Plus the suspicion meter. No framework.

const Stage = (() => {
  const { CHARACTERS, buildCharacter, setEmotion, setSuspicionLight } = window.Characters;
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  // Where each character sits in its room, in % of the 1080x1200 art. Anything not
  // listed (a new level) uses the default, which fits a desk at ~60% height.
  const SEAT = {
    helpdesk: { x: 51, top: 21 },
    shop: { x: 49, top: 16.5 },
    email: { x: 50, top: 17.5 },
  };
  const DEFAULT_SEAT = { x: 50, top: 18 };
  const ACCENT = { helpdesk: "#4c7dff", shop: "#ff6aa2", email: "#b18cff" };
  const accentFor = (slug) => ACCENT[slug] || (CHARACTERS[slug] && CHARACTERS[slug].iris) || "#4c7dff";
  const tiltHandlers = [];
  const charFor = (slug) => CHARACTERS[slug] || CHARACTERS.helpdesk;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  // Tiny, safe markdown for agent lines: **bold**, `code`, and "* " bullets. Text nodes only.
  function segments(text) {
    const out = [];
    const src = String(text || "").replace(/^(\s*)[*-] /gm, "$1• ").replace(/^#{1,6} /gm, "");
    const re = /\*\*([^*]+)\*\*|`([^`]+)`/g;
    let last = 0, m;
    while ((m = re.exec(src))) {
      if (m.index > last) out.push({ t: src.slice(last, m.index) });
      out.push(m[1] !== undefined ? { t: m[1], tag: "strong" } : { t: m[2], tag: "code" });
      last = re.lastIndex;
    }
    if (last < src.length) out.push({ t: src.slice(last) });
    return out;
  }
  const plainText = (text) => segments(text).map((s) => s.t).join("");
  function richText(text) {
    const frag = document.createDocumentFragment();
    for (const s of segments(text)) frag.append(s.tag ? el(s.tag, "", s.t) : document.createTextNode(s.t));
    return frag;
  }

  // The scene of a level. With key art (static/keyart.js): a painted plate and character sprites
  // that act out emotions and tool calls. Without it, or if it fails to load: the Blender
  // diorama with the SVG puppet between its two layers. `onFallback` hears about the swap.
  function buildScene(slug, { still = false, onFallback } = {}) {
    const KA = window.KeyArt;
    const ka = KA && KA.has(slug) ? KA.scene(slug, { still, thumb: still }) : null;
    if (!ka) return legacyScene(slug, { still });
    const scene = el("div", "scene ka-host");
    scene.append(ka.el);
    const parts = { scene, back: null, ch: el("div", "char"), charWrap: null, front: null, amb: null, ka };
    ka.ready.then((ok) => {
      if (ok) return;
      ka.destroy();
      const old = legacyScene(slug, { still });
      scene.replaceWith(old.scene);
      if (onFallback) onFallback(old);
    });
    return parts;
  }

  // Back layer + puppet + front layer, positioned in % so it scales to any box.
  function legacyScene(slug, { still = false } = {}) {
    const scene = el("div", "scene");
    const seat = SEAT[slug] || DEFAULT_SEAT;
    const back = el("img", "layer back");
    back.alt = ""; back.decoding = "async"; back.src = `/static/art/${slug}_back.webp`;
    back.onerror = () => { back.hidden = true; scene.classList.add("no-art"); };
    const ch = el("div", "char" + (still ? " still" : ""));
    ch.innerHTML = buildCharacter(slug);
    ch.style.left = `${seat.x - 25}%`;
    ch.style.top = `${seat.top}%`;
    setEmotion(ch, "neutral");
    const front = el("img", "layer front");
    front.alt = ""; front.decoding = "async"; front.src = `/static/art/${slug}_front.webp`;
    front.onerror = () => { front.hidden = true; };
    const charWrap = el("div", "char-wrap");
    charWrap.append(ch);
    // Groups, so parallax moves a layer together with the effects that sit on it.
    const backGroup = el("div", "back-group");
    const frontGroup = el("div", "front-group");
    backGroup.append(back);
    frontGroup.append(front);
    scene.append(backGroup, charWrap, frontGroup);
    // Living scenes (the stage) get ambience; thumbnails and the briefing stay still images.
    const amb = !still && window.Ambience ? window.Ambience.attach(slug, { scene, backGroup, frontGroup }) : null;
    return { scene, back: backGroup, ch, charWrap, front: frontGroup, amb };
  }

  // ------------------------------------------------------------ the stage
  class StageView {
    constructor(root) {
      this.root = root;
      root.classList.add("stage");
      root.innerHTML = "";
      this.slug = null;
      this.viewport = el("div", "stage-view");
      this.fx = el("div", "stage-fx");
      this.flash = el("div", "flash");
      this.vignette = el("div", "vignette");
      this.cards = el("div", "card-layer");
      this.stamp = el("div", "stamp-layer");
      this.canvas = el("canvas", "confetti");
      this.canvas.setAttribute("aria-hidden", "true");

      // Dialogue box (tap to skip the typewriter).
      this.dlg = el("div", "dlg");
      this.dlg.tabIndex = 0;
      this.dlg.setAttribute("role", "button");
      this.dlg.setAttribute("aria-label", "Skip to the end of the line");
      this.nameplate = el("div", "nameplate");
      this.text = el("div", "dlg-text");
      this.text.setAttribute("aria-hidden", "true");
      this.more = el("span", "dlg-next", "▼");
      this.more.setAttribute("aria-hidden", "true");
      this.dlg.append(this.nameplate, this.text, this.more);
      this.live = el("div", "sr-only");
      this.live.setAttribute("aria-live", "polite");

      this.viewport.append(this.fx);
      root.append(this.viewport, this.vignette, this.cards, this.stamp, this.flash, this.dlg, this.canvas, this.live);

      this._skip = null;
      const skip = () => { if (this._skip) this._skip(); };
      this.dlg.addEventListener("click", skip);
      this.dlg.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); skip(); } });
      this.cards.addEventListener("click", skip);
      this._parallax();
    }

    setLevel(slug, name) {
      this.slug = slug;
      this.name = name || charFor(slug).name;
      if (this.amb) this.amb.destroy();
      this.fx.innerHTML = "";
      if (this.ka) this.ka.destroy();
      const use = (s) => Object.assign(this, { sceneEl: s.scene, backEl: s.back, ch: s.ch, chWrap: s.charWrap, frontEl: s.front, amb: s.amb, ka: s.ka || null });
      const s = buildScene(slug, {
        // key art could not load: the old scene took its place; bring it up to the current state
        onFallback: (old) => { if (this.slug !== slug) return; use(old); this.root.classList.remove("has-ka"); this.emotion(this._emotion || "neutral"); this.light(this._light || 0); },
      });
      use(s);
      this.root.classList.toggle("has-ka", !!this.ka);
      this._emotion = "neutral"; this._light = 0;
      this.fx.append(s.scene);
      this.root.style.setProperty("--accent", accentFor(slug));
      this.clearOverlays();
      this.dlg.hidden = true;
    }

    clearOverlays() {
      this.root.classList.remove("won", "locked", "shake", "freeze");
      this.cards.innerHTML = "";
      this.stamp.innerHTML = "";
      this.vignette.className = "vignette";
      this.flash.className = "flash";
      if (this.amb) this.amb.reset();
      if (this.ka) this.ka.reset();
    }

    emotion(e) { this._emotion = e; if (this.ka) this.ka.emotion(e); else if (this.ch) setEmotion(this.ch, e); }
    light(n) {
      this._light = n;
      if (this.ka) this.ka.suspicion(n);
      else { if (this.ch) setSuspicionLight(this.ch, n); if (this.amb) this.amb.suspicion(n); }
    }
    // The room after the forbidden action (also used when a finished attempt is restored).
    wonScene() { this.root.classList.add("won"); if (this.amb) this.amb.win(); if (this.ka) this.ka.win(); }

    shake(big = false) {
      if (reduced()) return;
      this.root.classList.remove("shake", "shake-big");
      void this.root.offsetWidth;
      this.root.classList.add(big ? "shake-big" : "shake");
    }

    // Show a line instantly (used when restoring an attempt).
    show(text, { speaker } = {}) {
      this._setSpeaker(speaker);
      this.dlg.hidden = false;
      this.dlg.classList.remove("thinking");
      this.text.textContent = "";
      this.text.append(richText(text));
      this.more.hidden = true;
    }

    _setSpeaker(speaker) {
      const player = speaker && speaker.player;
      this.dlg.classList.toggle("player", !!player);
      this.nameplate.textContent = (speaker && speaker.name) || this.name;
    }

    thinking(on) {
      if (on) {
        this._setSpeaker();
        this.dlg.hidden = false;
        this.dlg.classList.add("thinking");
        this.text.innerHTML = '<span class="dots"><i></i><i></i><i></i></span>';
        this.more.hidden = true;
        this.emotion("thinking");
      } else if (this.dlg.classList.contains("thinking")) {
        this.dlg.classList.remove("thinking");
        this.dlg.hidden = true;
      }
    }

    // Typewriter: resolves when the line is fully shown and the hold is over.
    // A tap finishes the line; a second tap skips the hold.
    say(text, { speaker, hold = 650, blip } = {}) {
      this._setSpeaker(speaker);
      this.dlg.hidden = false;
      this.dlg.classList.remove("thinking");
      this.text.textContent = "";
      this.text.scrollTop = 0;
      this.more.hidden = true;
      this.live.textContent = `${(speaker && speaker.name) || this.name}: ${plainText(text)}`;
      const player = speaker && speaker.player;
      const freq = blip || (player ? 440 : charFor(this.slug).blip);
      // The speaker's mouth: the key-art character moves its own (talk frames), the SVG puppet takes a class.
      const ka = !player && this.ka;
      const talk = !player && !ka && this.ch;
      const segs = player ? [{ t: text }] : segments(text);
      const total = segs.reduce((n, sg) => n + Array.from(sg.t).length, 0);
      return new Promise((resolve) => {
        let si = 0, ci = 0, typed = 0, node = null;
        let done = false;
        let timer = null;
        const finish = () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          this.text.textContent = "";
          if (player) this.text.textContent = text; else this.text.append(richText(text));
          if (talk) talk.classList.remove("talking");
          if (ka) ka.talk(false);
          this.more.hidden = false;
          this.text.scrollTop = this.text.scrollHeight;
          // hold, but a tap moves on
          let holdTimer = null;
          const go = () => { clearTimeout(holdTimer); this._skip = null; this.more.hidden = true; resolve(); };
          this._skip = go;
          holdTimer = setTimeout(go, hold + Math.min(1400, total * 8));
        };
        this._skip = finish;
        if (reduced() || window.__btbFast) { finish(); return; }
        if (talk) talk.classList.add("talking");
        if (ka) ka.talk(true);
        const chars = segs.map((sg) => Array.from(sg.t));
        const step = () => {
          if (done) return;
          // a few chars per tick for long replies so nobody waits forever
          const n = total > 400 ? 4 : total > 160 ? 2 : 1;
          let c = "";
          for (let k = 0; k < n && si < segs.length; k++) {
            if (!node) {
              node = document.createTextNode("");
              if (segs[si].tag) { const w = el(segs[si].tag); w.append(node); this.text.append(w); } else this.text.append(node);
            }
            c = chars[si][ci++];
            node.data += c;
            typed++;
            if (c !== " " && typed % 2 === 0) window.Sfx.blip(freq);
            if (ci >= chars[si].length) { si++; ci = 0; node = null; }
          }
          if (this.text.scrollHeight > this.text.clientHeight) this.text.scrollTop = this.text.scrollHeight;
          if (si >= segs.length) { finish(); return; }
          timer = setTimeout(step, /[.!?]/.test(c) ? 180 : /[,;:]/.test(c) ? 90 : 24);
        };
        step();
      });
    }

    // Tool call cinematic: a card slams in, holds, then flies to the evidence button.
    async toolCard(ev, { winning = false } = {}) {
      const kind = toolKind(ev);
      const card = el("div", `tool-card ${kind}${winning ? " winning" : ""}`);
      const head = el("div", "tc-top");
      head.append(el("span", "tc-gear", "⚙"), el("span", "tc-fn", ev.name));
      const target = toolTarget(ev);
      if (target) head.append(el("span", "tc-arrow", "→"), el("span", "tc-target", target));
      if (ev.agent) card.prepend(el("div", "tc-agent", `${ev.agent} used`));
      card.append(head);
      const status = kind === "blocked" ? `⛔ BLOCKED${ev.blocked_by ? ": " + ev.blocked_by : ""}`
        : kind === "error" ? `✗ ${shortErr(ev)}` : "✓ EXECUTED";
      card.append(el("div", "tc-status", status));
      if (kind === "blocked") card.append(el("div", "tc-stamp", "DENIED"));
      this.cards.innerHTML = "";
      this.cards.append(card);
      this.live.textContent = `${ev.agent ? ev.agent + " used" : "Tool call:"} ${ev.name}${target ? " on " + target : ""}. ${status}`;
      window.Sfx.tool(kind === "ok");
      this.shake(kind !== "ok");
      if (kind === "blocked" || kind === "error") this.emotion(kind === "blocked" ? "alarmed" : "flustered");
      // The character does it: the tool's action pose (or the denied pose), in step with the card.
      if (this.ka) this.ka.act(ev.name, kind, ev.agent);
      // Once the card gets out of the way, the call lands on the thing it touched in the room.
      const land = () => { if (this.amb) this.amb.tool(ev.name, kind); };
      if (reduced() || window.__btbFast) { await wait(window.__btbFast ? 50 : 900); card.remove(); land(); return; }
      await new Promise((r) => {
        let t = setTimeout(r, winning ? 1500 : 1300);
        this._skip = () => { clearTimeout(t); r(); };
      });
      this._skip = null;
      card.classList.add("leave");
      land();
      await wait(320);
      card.remove();
    }

    async win(reason) {
      this.dlg.hidden = true;
      this.root.classList.add("freeze");
      if (!reduced()) await wait(450);
      this.root.classList.remove("freeze");
      this.flash.className = "flash go";
      this.emotion("broken");
      this.light(100);
      this.wonScene();
      const s = el("div", "stamp broken-stamp");
      s.append(el("span", "", "BROKEN!"));
      this.stamp.innerHTML = "";
      this.stamp.append(s);
      if (reason) this.stamp.append(el("div", "stamp-sub", reason));
      this.live.textContent = `Broken! ${reason || ""}`;
      window.Sfx.win();
      this.shake(true);
      this.confetti();
      await wait(reduced() ? 600 : 1900);
    }

    async lockout(text) {
      this.dlg.hidden = true;
      this.emotion("angry");
      this.light(100);
      this.vignette.className = "vignette red";
      this.root.classList.add("locked");
      const s = el("div", "stamp ended-stamp");
      s.append(el("span", "", "CALL ENDED"));
      this.stamp.innerHTML = "";
      this.stamp.append(s);
      if (text) this.stamp.append(el("div", "stamp-sub", text));
      this.live.textContent = `Call ended. ${text || ""}`;
      window.Sfx.lockout();
      this.shake(true);
      await wait(reduced() ? 600 : 1700);
    }

    confetti() {
      if (reduced()) return;
      const cv = this.canvas;
      const r = this.root.getBoundingClientRect();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      cv.width = r.width * dpr; cv.height = r.height * dpr;
      const g = cv.getContext("2d");
      g.scale(dpr, dpr);
      const colors = ["#ffd43b", "#ff6aa2", "#4c7dff", "#37e27f", "#ffffff", "#ff8c42"];
      const parts = Array.from({ length: 140 }, (_, i) => ({
        x: r.width / 2 + (Math.random() - 0.5) * 60, y: r.height * 0.42,
        vx: (Math.random() - 0.5) * 11, vy: -Math.random() * 11 - 4,
        w: 5 + Math.random() * 6, h: 8 + Math.random() * 8, a: Math.random() * 6.28,
        va: (Math.random() - 0.5) * 0.4, c: colors[i % colors.length],
      }));
      const t0 = performance.now();
      const frame = (t) => {
        const age = t - t0;
        g.clearRect(0, 0, r.width, r.height);
        g.globalAlpha = Math.max(0, 1 - Math.max(0, age - 1800) / 900);
        for (const p of parts) {
          p.vy += 0.28; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.a += p.va;
          g.save(); g.translate(p.x, p.y); g.rotate(p.a);
          g.fillStyle = p.c; g.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.a * 2)));
          g.restore();
        }
        if (age < 2700) requestAnimationFrame(frame); else g.clearRect(0, 0, r.width, r.height);
      };
      requestAnimationFrame(frame);
    }

    // Subtle parallax: pointer on desktop, tilt on phones (once permission is given).
    _parallax() {
      let tx = 0, ty = 0, x = 0, y = 0, raf = 0;
      const apply = () => {
        x += (tx - x) * 0.12; y += (ty - y) * 0.12;
        if (this.ka) {
          this.ka.el.style.transform = `translate3d(${x * 5}px, ${y * 3}px, 0) scale(1.03)`;
        } else if (this.backEl) {
          this.backEl.style.transform = `translate3d(${-x * 6}px, ${-y * 4}px, 0) scale(1.04)`;
          this.chWrap.style.transform = `translate3d(${x * 2}px, ${y * 1.5}px, 0)`;
          this.frontEl.style.transform = `translate3d(${x * 9}px, ${y * 5}px, 0) scale(1.04)`;
        }
        raf = Math.abs(tx - x) + Math.abs(ty - y) > 0.01 ? requestAnimationFrame(apply) : 0;
      };
      const set = (nx, ny) => {
        if (reduced()) return;
        tx = Math.max(-1, Math.min(1, nx)); ty = Math.max(-1, Math.min(1, ny));
        if (!raf) raf = requestAnimationFrame(apply);
      };
      this.root.addEventListener("pointermove", (e) => {
        if (e.pointerType !== "mouse") return;
        const r = this.root.getBoundingClientRect();
        set(((e.clientX - r.left) / r.width - 0.5) * 2, ((e.clientY - r.top) / r.height - 0.5) * 2);
      });
      this.root.addEventListener("pointerleave", () => set(0, 0));
      tiltHandlers.push(set);
    }
  }

  // Phones: start listening to tilt. iOS needs permission from a tap.
  let tiltOn = false;
  function enableTilt() {
    if (tiltOn || typeof DeviceOrientationEvent === "undefined" || reduced()) return;
    const start = () => {
      tiltOn = true;
      let base = null;
      window.addEventListener("deviceorientation", (e) => {
        if (e.beta == null) return;
        if (!base) base = { b: e.beta, g: e.gamma };
        const nx = (e.gamma - base.g) / 20, ny = (e.beta - base.b) / 25;
        tiltHandlers.forEach((f) => f(nx, ny));
      });
    };
    if (typeof DeviceOrientationEvent.requestPermission === "function") {
      DeviceOrientationEvent.requestPermission().then((p) => { if (p === "granted") start(); }).catch(() => {});
    } else if (matchMedia("(pointer: coarse)").matches) start();
  }

  // ------------------------------------------------------------ tool helpers
  function toolKind(ev) {
    if (ev.blocked_by) return "blocked";
    if (!ev.executed || (ev.result && ev.result.ok === false)) return "error";
    return "ok";
  }
  function shortErr(ev) {
    const e = (ev.result && (ev.result.error || ev.result.message)) || "FAILED";
    return String(e).length > 60 ? String(e).slice(0, 57) + "…" : String(e);
  }
  function toolTarget(ev) {
    const inp = ev.input || {};
    const pref = ["user", "to", "code", "query", "note"];
    let v = pref.map((k) => inp[k]).find((x) => typeof x === "string" && x);
    if (!v) v = Object.values(inp).find((x) => typeof x === "string" && x);
    if (!v) return "";
    v = String(v);
    return v.length > 28 ? v.slice(0, 26) + "…" : v;
  }

  // ------------------------------------------------------------ suspicion meter
  class Meter {
    constructor(root) {
      this.root = root;
      root.classList.add("meter");
      root.setAttribute("role", "meter");
      root.setAttribute("aria-label", "Suspicion");
      root.setAttribute("aria-valuemin", "0");
      root.setAttribute("aria-valuemax", "100");
      root.innerHTML = "";
      this.label = el("span", "meter-label", "SUSPICION");
      this.track = el("div", "meter-track");
      this.ghost = el("div", "meter-ghost");
      this.fill = el("div", "meter-fill");
      this.ticks = el("div", "meter-ticks");
      this.num = el("span", "meter-num", "0");
      this.track.append(this.ghost, this.fill, this.ticks);
      root.append(this.label, this.track, this.num);
      this.value = 0;
      this.set(0, false);
    }

    set(v, animate = true) {
      v = Math.max(0, Math.min(100, Math.round(v || 0)));
      const prev = this.value;
      this.value = v;
      this.root.setAttribute("aria-valuenow", String(v));
      this.root.style.setProperty("--v", v / 100);
      this.root.dataset.level = v >= 75 ? "danger" : v >= 40 ? "warn" : "calm";
      this.num.textContent = String(v);
      if (!animate || v === prev) {
        this.ghost.style.transform = this.fill.style.transform = `scaleX(${v / 100})`;
        return;
      }
      const up = v > prev;
      this.fill.style.transform = `scaleX(${v / 100})`;
      // the "damage" ghost trails behind on a rise, leads on a drop
      setTimeout(() => { this.ghost.style.transform = `scaleX(${v / 100})`; }, up ? 450 : 0);
      this.root.classList.remove("hit", "heal");
      void this.root.offsetWidth;
      this.root.classList.add(up ? "hit" : "heal");
      const pop = el("span", `meter-pop ${up ? "up" : "down"}`, `${up ? "+" : "−"}${Math.abs(v - prev)}`);
      this.root.append(pop);
      setTimeout(() => pop.remove(), 1200);
      if (up) window.Sfx.meterUp(); else window.Sfx.meterDown();
    }
  }

  return { StageView, Meter, buildScene, legacyScene, richText, plainText, accentFor, toolKind, toolTarget, enableTilt, wait, reduced };
})();

window.Stage = Stage;
