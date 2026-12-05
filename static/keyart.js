"use strict";
// Key-art scenes: a painted plate with the characters removed, and the characters put back
// as sprites that act. One sprite per emotion, one per tool ("Dex slams the reset key"),
// one for "denied", and a second plate for the moment after the forbidden action happened.
//
// The manifest (static/art/keyart/manifest.js, written by art/keyart/build.py) says where each
// character stands in the plate and how big each pose is, all in fractions of the plate:
//   BTB_KEYART.levels[slug] = { focus: [x, y], zoom, particles, chars: [{ id, agent, at: [x, y],
//       clip: [[x, y], ...] | null, poses: { neutral: [w, h, ax, ay], tool_reset_password: [...] } }] }
// A character can also have animation frames (art/keyart/anim.py): `fx: { neutral: ["blink", "talk"],
// friendly: ["talk"], ... }` are overlays the size of that pose (transparent except the eyes or the
// mouth) that sit on top of the sprite, and the poses `idle1` / `idle2` are small gestures. With them
// a character blinks, moves its mouth while its line types out, and fidgets when nothing happens.
// Nothing here is loaded until a level is opened; a level whose plate or neutral sprite fails
// to load reports it (scene.ready resolves false) so the caller can keep the old art.

const KeyArt = (() => {
  const M = () => window.BTB_KEYART || { levels: {} };
  const base = () => M().base || "/static/art/keyart/";
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fast = () => !!window.__btbFast;
  const ASPECT = 3 / 4;

  // Emotions arrive from three vocabularies (the mood judge, the feed's robot faces, the trap).
  const ALIAS = { happy: "pleased", sus: "suspicious", wary: "suspicious", shocked: "alarmed", sad: "flustered" };
  const FALLBACK = {
    friendly: ["pleased"], pleased: ["friendly"], curious: ["thinking"], thinking: ["curious"],
    suspicious: ["angry"], alarmed: ["flustered"], flustered: ["alarmed"], angry: ["suspicious", "alarmed"],
    broken: ["alarmed"], denied: ["suspicious", "alarmed"], talk: ["friendly"],
  };

  function el(tag, cls) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    return e;
  }
  const has = (slug) => !!M().levels[slug];
  const url = (slug, file) => `${base()}${slug}/${file}.webp${M().v ? `?v=${M().v}` : ""}`;
  const toolPose = (name) => `tool_${name}`;
  const FX = ["blink", "talk"];
  const fxUrl = (slug, id, kind, pose) => url(slug, `${id}_fx_${kind}_${pose}`);
  // Moods a character relaxes out of after a moment (back to neutral, where it blinks and fidgets).
  const PASSING = new Set(["friendly", "pleased", "curious"]);
  // How a mood arrives: a hop for pleased, a shiver for alarmed, a slump for broken.
  const ARRIVE = { pleased: "ka-joy", alarmed: "ka-shiver", broken: "ka-slump" };
  const KICKS = ["ka-pop", "ka-act", "ka-deny", "ka-in", "ka-hop", "ka-joy", "ka-shiver", "ka-slump", "ka-shift"];
  const rand = (a, b) => a + Math.random() * (b - a);

  // The pose a character has for an emotion (or the nearest one it has).
  function resolvePose(spec, name) {
    name = ALIAS[name] || name;
    const p = spec.poses;
    if (p[name]) return name;
    for (const alt of FALLBACK[name] || []) if (p[alt]) return alt;
    return p.neutral ? "neutral" : null;
  }

  // For things that draw a still themselves (the clip canvas): the main character's sprite for an
  // emotion with its box in the plate, plus the level's camera. null without key art.
  function still(slug, emotion) {
    const lv = M().levels[slug];
    if (!lv) return null;
    const c = lv.chars[0];
    const pose = resolvePose(c, emotion);
    if (!pose) return null;
    const fx = {};
    for (const kind of (c.fx && c.fx[pose]) || []) fx[kind] = fxUrl(slug, c.id, kind, pose);
    return { src: url(slug, `${c.id}_${pose}`), box: c.poses[pose], at: c.at, clip: c.clip, focus: lv.focus, zoom: lv.zoom || 1,
      plate: url(slug, "plate"), win: url(slug, "win"), fx };
  }

  const cache = new Map();          // url -> Promise<boolean>
  function preload(src) {
    if (!cache.has(src)) {
      cache.set(src, new Promise((resolve) => {
        const im = new Image();
        im.decoding = "async";
        im.onload = () => resolve(true);
        im.onerror = () => { cache.delete(src); resolve(false); };
        im.src = src;
      }));
    }
    return cache.get(src);
  }

  // ------------------------------------------------------------------ one character
  // `el` is the box that is placed and moved; inside it the sprite image and, on top of it, the
  // blink and talk overlays of the pose on screen. `lay(el, metrics)` positions the box: inside a
  // plate (percentages) or on its own (pixels).
  class Actor {
    constructor(slug, spec, lay, { live = true } = {}) {
      this.slug = slug; this.spec = spec; this.lay = lay; this.live = live;
      this.id = spec.id; this.agent = spec.agent;
      this.el = el("div", "ka-sprite");
      this.img = el("img", "ka-img");
      this.img.alt = ""; this.img.decoding = "async"; this.img.draggable = false;
      this.el.append(this.img);
      this.over = {};
      for (const kind of FX) {
        const o = el("img", `ka-fx ka-fx-${kind}`);
        o.alt = ""; o.draggable = false;
        this.over[kind] = o;
        this.el.append(o);
      }
      this.current = null;          // pose on screen
      this.mood = "neutral";        // emotion to return to after an action
      this.settled = false;         // a passing mood has relaxed back to neutral
      this.acting = 0;
      this.talking = false;
      this.token = 0;
      this._busyTimer = 0; this._blinkTimer = 0; this._talkTimer = 0; this._last = null;
    }

    resolve(name) { return resolvePose(this.spec, name); }

    hasPose(name) { return !!this.spec.poses[name]; }

    // The pose the character rests in right now.
    base() { return this.resolve(this.settled ? "neutral" : this.mood); }

    // Show a pose once its image is decoded. `fx` is the CSS animation class for the swap.
    async pose(name, fx = "ka-pop") {
      const pose = this.resolve(name);
      if (!pose) return false;
      const my = ++this.token;
      if (pose === this.current) { this.kick(fx); return true; }
      const src = url(this.slug, `${this.id}_${pose}`);
      const ok = await preload(src);
      if (my !== this.token) return ok;       // a newer pose was asked for meanwhile
      if (!ok) return false;                   // keep what is on screen
      this.current = pose;
      this.img.src = src;
      this.el.dataset.pose = pose;
      this.lay(this.el, this.spec.poses[pose]);
      this._overlays(pose);
      this.kick(fx);
      return true;
    }

    // The overlays belong to one pose: hide them, then load the new pose's (a few KB each).
    _overlays(pose) {
      const have = (this.spec.fx && this.spec.fx[pose]) || [];
      for (const kind of FX) {
        const o = this.over[kind];
        o.classList.remove("on");
        o._pose = null;
        if (!this.live || reduced() || !have.includes(kind)) continue;
        const src = fxUrl(this.slug, this.id, kind, pose);
        preload(src).then((ok) => {
          if (!ok || this.current !== pose) return;
          if (o._src !== src) { o.src = src; o._src = src; if (o.decode) o.decode().catch(() => {}); }
          o._pose = pose;
        });
      }
    }

    _show(kind, on) {
      const o = this.over[kind];
      const can = on && o._pose === this.current;
      o.classList.toggle("on", can);
      return can;
    }

    kick(fx) {
      const box = this.el;
      box.classList.remove(...KICKS);
      if (!fx || reduced()) return;
      void box.offsetWidth;
      box.classList.add(fx);
    }

    emotion(e) {
      this.mood = ALIAS[e] || e || "neutral";
      this.settled = false;
      this.el.classList.toggle("ka-thinking", this.mood === "thinking");
      this.el.classList.toggle("ka-wobble", this.mood === "broken");
      clearTimeout(this._busyTimer);
      if (this.acting) return Promise.resolve(true);    // the action in progress returns to it
      const p = this.pose(this.mood, ARRIVE[this.mood] || "ka-pop");
      this.start();
      return p;
    }

    // Start (or restart) the idle life: blinks, and whatever the mood does when nothing happens.
    start() {
      if (!this.live || reduced()) return;
      if (!this._blinkTimer) this._blinkSoon();
      this._schedule();
    }

    _awake() { return this.el.isConnected && !document.hidden; }

    // A blink every 2 to 6 seconds, now and then a double one. Only poses with a blink overlay blink.
    _blinkSoon(delay = rand(2000, 6000)) {
      clearTimeout(this._blinkTimer);
      this._blinkTimer = setTimeout(() => {
        const twice = Math.random() < 0.18;
        if (this._awake() && !this.acting && this.blink() && twice) setTimeout(() => this.blink(), 260);
        this._blinkSoon();
      }, delay);
    }

    blink(ms = 130) {
      if (!this._show("blink", true)) return false;
      setTimeout(() => this._show("blink", false), ms);
      return true;
    }

    // The mouth moves while a line types out: the talk overlay flickers on and off, unevenly, like
    // syllables. Poses without one still bob (CSS).
    talk(on) {
      on = !!on && this.live && !reduced();
      if (on === this.talking) return;
      this.talking = on;
      this.el.classList.toggle("talking", on);
      clearTimeout(this._talkTimer);
      if (!on) { this._show("talk", false); this._schedule(); return; }
      clearTimeout(this._busyTimer);
      if (!this.acting && this.current !== this.base()) this.pose(this.base(), "ka-shift");   // drop the gesture, speak
      const beat = () => {
        if (!this.talking) return;
        const open = !this.over.talk.classList.contains("on") && !this.acting;
        this._show("talk", open);
        this._talkTimer = setTimeout(beat, open ? rand(80, 170) : rand(50, 120));
      };
      beat();
    }

    // What the character does when nothing is happening:
    //  - thinking: it flips between thinking and its busy poses, so it looks occupied;
    //  - a passing mood (friendly, pleased, curious): after a few seconds it relaxes to neutral;
    //  - neutral: every 6 to 12 seconds a small gesture (idle1 / idle2 / a busy pose), then back.
    _schedule() {
      clearTimeout(this._busyTimer);
      if (!this.live || reduced() || this.talking) return;
      const thinking = this.mood === "thinking";
      const passing = PASSING.has(this.mood) && !this.settled && this.resolve(this.mood) !== "neutral";
      const resting = this.base() === "neutral";
      if (!thinking && !passing && !resting) return;
      const pool = ["busy1", "busy2"].concat(thinking ? [] : ["idle1", "idle2"]).filter((b) => this.hasPose(b));
      if (!passing && !pool.length) return;
      const delay = thinking ? 1500 : passing ? rand(5000, 7000) : rand(6000, 12000);
      this._busyTimer = setTimeout(async () => {
        const mood = this.mood;
        if (this.acting || this.talking || !this._awake() || this.current !== this.base()) { this._schedule(); return; }
        if (passing) {
          this.settled = true;
          await this.pose("neutral", "ka-shift");
          this._schedule();
          return;
        }
        const options = pool.length > 1 ? pool.filter((b) => b !== this._last) : pool;
        const gesture = options[Math.floor(Math.random() * options.length)];
        this._last = gesture;
        await this.pose(gesture, thinking ? "ka-hop" : "ka-shift");
        this._busyTimer = setTimeout(() => {
          if (this.mood !== mood || this.acting || this.talking) return;
          if (this.current === gesture) this.pose(this.base(), thinking ? "ka-hop" : "ka-shift");
          this._schedule();
        }, thinking ? 1300 : rand(1700, 2600));
      }, delay);
    }

    // Play a tool's action pose (or the denied pose), hold, then go back to the current emotion.
    async act(tool, kind = "ok", hold = 1150) {
      const ok = kind === "ok";
      const want = ok ? toolPose(tool) : "denied";
      if (ok && !this.hasPose(want)) return false;
      clearTimeout(this._busyTimer);
      const my = ++this.acting;
      this.el.classList.remove("ka-thinking");
      await this.pose(want, ok ? "ka-act" : "ka-deny");
      await new Promise((r) => setTimeout(r, fast() ? 60 : reduced() ? 700 : hold));
      if (my !== this.acting) return true;      // another action took over
      this.acting = 0;
      await this.emotion(this.mood);
      return true;
    }

    // The rest of the character's files, in idle time: the poses first, the overlays of the other
    // poses after them (the neutral pose's own overlays load with it).
    preloadAll() {
      const idle = window.requestIdleCallback || ((f) => setTimeout(f, 600));
      const files = Object.keys(this.spec.poses).map((n) => url(this.slug, `${this.id}_${n}`));
      if (!reduced()) for (const [pose, kinds] of Object.entries(this.spec.fx || {})) for (const k of kinds) files.push(fxUrl(this.slug, this.id, k, pose));
      let i = 0;
      const next = () => {
        if (i >= files.length || !this.el.isConnected) return;
        preload(files[i++]).then(() => idle(next));
      };
      idle(next);
    }

    destroy() {
      clearTimeout(this._busyTimer); clearTimeout(this._blinkTimer); clearTimeout(this._talkTimer);
      this._blinkTimer = 0; this.talking = false; this.live = false;
      this.token++; this.acting = 0;
    }
  }

  // ------------------------------------------------------------------ parallax
  // The plate and the characters shift a little against each other with the pointer (desktop) or
  // the tilt of the phone, so the character stands in front of the room instead of on it. One
  // listener for every scene on the page; the values go in as CSS variables (keyart.css moves the
  // layers with transforms only). Tilt arrives once the page has permission for it (stage.js asks).
  const scenes = new Set();
  let listening = false;
  function lean(x, y) {
    x = Math.max(-1, Math.min(1, x)); y = Math.max(-1, Math.min(1, y));
    for (const root of scenes) {
      if (!root.isConnected) continue;
      root.style.setProperty("--px", x.toFixed(3));
      root.style.setProperty("--py", y.toFixed(3));
    }
  }
  function listen() {
    if (listening || reduced()) return;
    listening = true;
    window.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse") return;
      lean((e.clientX / window.innerWidth - 0.5) * 2, (e.clientY / window.innerHeight - 0.5) * 2);
    }, { passive: true });
    let zero = null;
    window.addEventListener("deviceorientation", (e) => {
      if (e.beta == null || e.gamma == null) return;
      if (!zero) zero = { b: e.beta, g: e.gamma };
      lean((e.gamma - zero.g) / 18, (e.beta - zero.b) / 22);
    }, { passive: true });
  }

  // ------------------------------------------------------------------ a whole scene
  // opts.still: a thumbnail (no sprites preloaded, no motion). opts.thumb: use the small plate.
  function scene(slug, { still = false, thumb = false } = {}) {
    const lv = M().levels[slug];
    if (!lv) return null;
    const root = el("div", "ka-scene" + (still ? " ka-still" : ""));
    root.dataset.slug = slug;
    root.setAttribute("aria-hidden", "true");
    root.style.setProperty("--fx", lv.focus[0]);
    root.style.setProperty("--fy", lv.focus[1]);
    root.style.setProperty("--zoom", lv.zoom || 1);
    const plates = el("div", "ka-plates");
    const plate = el("img", "ka-plate");
    plate.alt = ""; plate.decoding = "async"; plate.draggable = false;
    const win = el("img", "ka-plate ka-win");
    win.alt = ""; win.decoding = "async"; win.draggable = false;
    plates.append(plate, win);
    const chars = el("div", "ka-chars");
    const tint = el("div", "ka-tint");
    root.append(plates, chars, tint);

    let resolveReady;
    const ready = new Promise((r) => { resolveReady = r; });

    if (thumb) {
      // The home screen and the briefing show one small picture: the chosen key art itself.
      plate.onload = () => { root.classList.add("ka-on"); resolveReady(true); };
      plate.onerror = () => resolveReady(false);
      plate.src = url(slug, "thumb");
      return { el: root, ready, actors: [], emotion() {}, talk() {}, act: async () => false, win() {}, reset() {}, suspicion() {}, destroy() {} };
    }

    const lay = (box, m) => {
      const [w, , ax, ay] = m;
      const at = box._at;
      box.style.width = `${w * 100}%`;
      box.style.left = `${(at[0] - ax) * 100}%`;
      box.style.top = `${(at[1] - ay) * 100}%`;
      box.style.transformOrigin = `${(ax / w) * 100}% ${(ay / m[1]) * 100}%`;
      // behind a desk: how far the sprite can lift before its cut-off lower edge shows above the desk line
      if (box._desk != null) box.style.setProperty("--ka-up", `${(Math.max(0, Math.min(0.06, (at[1] - box._desk) / m[1])) * 100).toFixed(2)}%`);
    };
    const actors = lv.chars.map((c, n) => {
      const a = new Actor(slug, c, lay, { live: !still });
      a.el._at = c.at;
      a.el._desk = c.clip ? Math.max(...c.clip.map((pt) => pt[1])) : null;
      a.el.style.setProperty("--ka-phase", `${(-n * 1.7).toFixed(1)}s`);     // two characters do not breathe in step
      const box = el("div", "ka-char");
      box.dataset.id = c.id;
      if (c.clip) box.style.clipPath = `polygon(${c.clip.map(([x, y]) => `${(x * 100).toFixed(2)}% ${(y * 100).toFixed(2)}%`).join(",")})`;
      if (c.z) box.style.zIndex = String(c.z);
      box.append(a.el);
      chars.append(box);
      return a;
    });
    const main = actors[0];
    const byAgent = (agent) => (agent && actors.find((a) => a.agent === agent)) || null;

    const plateOk = new Promise((r) => { plate.onload = () => r(true); plate.onerror = () => r(false); });
    plate.src = url(slug, "plate");
    Promise.all([plateOk, ...actors.map((a) => a.pose("neutral", null))]).then((oks) => {
      const ok = oks.every(Boolean);
      if (ok) {
        root.classList.add("ka-on");
        if (!still) {
          actors.forEach((a) => { a.kick("ka-in"); a.start(); a.preloadAll(); });
          scenes.add(root);
          listen();
        }
      }
      resolveReady(ok);
    });

    let dust = null;
    if (!still && lv.particles && window.Ambience) dust = window.Ambience.particles(root, lv.particles);

    const api = {
      el: root, ready, actors, main, plates, chars,
      emotion(e) { return main.emotion(e); },
      // The main character's mouth moves while its line types out.
      talk(on) { main.talk(on); },
      // A tool call: the agent that made it acts it out. Returns false if nobody has that pose.
      act(tool, kind = "ok", agent = null) {
        const who = byAgent(agent) || actors.find((a) => a.hasPose(toolPose(tool))) || main;
        root.classList.remove("ka-flash-ok", "ka-flash-bad");
        if (!reduced()) { void root.offsetWidth; root.classList.add(kind === "ok" ? "ka-flash-ok" : "ka-flash-bad"); }
        return who.act(tool, kind);
      },
      // The forbidden thing happened: the second plate fades in and everybody is beside themselves.
      win() {
        if (!win.src) win.src = url(slug, "win");
        root.classList.add("ka-won");
        root.classList.remove("ka-alarmed");
        root.style.setProperty("--alarm", "0");
        actors.forEach((a) => { a.acting = 0; a.emotion("broken"); });
      },
      lockout() { main.emotion("angry"); },
      reset() {
        root.classList.remove("ka-won", "ka-alarmed");
        root.style.setProperty("--alarm", "0");
        actors.forEach((a) => { a.acting = 0; a.emotion("neutral"); });
      },
      // 0-100: the plate warms, then a red alarm wash fades in and pulses near the end.
      suspicion(n) {
        n = Math.max(0, Math.min(100, n || 0));
        root.style.setProperty("--alarm", Math.max(0, Math.min(1, (n - 40) / 50)).toFixed(3));
        root.style.setProperty("--warm", Math.min(1, n / 55).toFixed(3));
        root.classList.toggle("ka-alarmed", n >= 75 && !root.classList.contains("ka-won"));
      },
      preloadWin() { preload(url(slug, "win")); },
      destroy() { actors.forEach((a) => a.destroy()); scenes.delete(root); if (dust) dust.destroy(); },
    };
    root._ka = api;        // for scripts and debugging: document.querySelector('.ka-scene')._ka.win()
    return api;
  }

  // ------------------------------------------------------------------ a character on its own
  // Used where the character walks around a page that is not a painted plate (Mo in the mailroom).
  // `height` is the neutral pose's height in CSS pixels; the element is a zero-size anchor at its feet.
  function solo(slug, id, { height = 80 } = {}) {
    const lv = M().levels[slug];
    const spec = lv && lv.chars.find((c) => c.id === id);
    if (!spec || !spec.poses.neutral) return null;
    const root = el("div", "ka-solo");
    root.setAttribute("aria-hidden", "true");
    const unit = height / spec.poses.neutral[1];           // px per plate-height
    const lay = (box, m) => {
      const [w, h, ax, ay] = m;
      box.style.width = `${w * unit * ASPECT}px`;
      box.style.left = `${-ax * unit * ASPECT}px`;
      box.style.top = `${-ay * unit}px`;
      box.style.transformOrigin = `${(ax / w) * 100}% ${(ay / h) * 100}%`;
    };
    const actor = new Actor(slug, spec, lay);
    root.append(actor.el);
    const ready = actor.pose("neutral", null).then((ok) => { if (ok) { root.classList.add("ka-on"); actor.start(); actor.preloadAll(); } return ok; });
    const api = { el: root, ready, actor, emotion: (e) => actor.emotion(e), talk: (on) => actor.talk(on), act: (t, k, hold) => actor.act(t, k, hold), pose: (p, fx) => actor.pose(p, fx),
      destroy: () => actor.destroy() };
    root._ka = api;        // for scripts and debugging, like a scene's
    return api;
  }

  return { has, scene, solo, still, url, preload, toolPose, lean, ALIAS };
})();

window.KeyArt = KeyArt;
