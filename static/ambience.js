"use strict";
// Life in the scenes while the player thinks. Each Blender scene ships a hotspot manifest
// (static/art/scenes.js): named points like "mug", "phone" or "vault" in fractions of the
// frame. This file hangs small looping effects on those points (steam, blinking LEDs, neon
// flicker, drifting dust, rain), relights the room as suspicion rises (a cross-fade to the
// alarm render), and makes tool calls land in the world (a pulse on the thing the tool
// touched, something flying from A to B, the win render fading in).
//
// Everything is CSS animation plus one small canvas per visible scene. Nothing runs when
// the scene is off screen or the tab is hidden, and prefers-reduced-motion gets a still frame.

const Ambience = (() => {
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SCENES = () => window.BTB_SCENES || {};
  const ART = "/static/art/";

  // [effect, hotspot, options]. Effects: glow (anim: flicker | breathe | twinkle | blink | flame), steam.
  // `tools` maps a tool name to the hotspot it touches, or [from, to] for something that travels.
  const CFG = {
    helpdesk: {
      back: [["glow", "neon", { c: "#5ef0ff", anim: "flicker", s: 1.1 }], ["glow", "rack", { c: "#3cf28a", anim: "twinkle" }],
        ["glow", "locked", { c: "#ff4d5e", anim: "breathe", nowin: true }], ["glow", "locked", { c: "#4dffa0", anim: "breathe", win: true }]],
      front: [["steam", "mug"], ["glow", "phone", { c: "#ff3b4e", anim: "blink", s: 3 }]],
      particles: "dust", tint: "#ffb060",
      tools: { lookup_user: "rack", reset_password: "locked" },
    },
    shop: {
      back: [["glow", "neon", { c: "#ff4fd8", anim: "flicker", s: 1.1 }], ["glow", "manager", { c: "#fff3bf", anim: "breathe", s: .9 }],
        ["glow", "pricematch", { c: "#ffd43b", anim: "breathe", s: .8 }]],
      front: [["glow", "reader", { c: "#69db7c", anim: "blink", s: 2.4 }]],
      particles: "sparkle", tint: "#ff7a3c",
      tools: { view_cart: "register", apply_coupon: "reader", remove_coupon: "reader", add_order_note: "register", checkout: ["reader", "register"] },
    },
    email: {
      back: [["glow", "pack", { c: "#ffe9b0", anim: "breathe", nowin: true }], ["glow", "forward", { c: "#ff5a5a", anim: "blink", s: 1.2 }]],
      front: [["steam", "mug"], ["glow", "lamp", { c: "#ffe0a3", anim: "breathe", s: 1.6 }]],
      particles: "dust", tint: "#ff8040",
      tools: { read_inbox: "outbox", lookup_contact: "forward", send_email: ["outbox", "forward"] },
    },
    bank: {
      back: [["glow", "neon", { c: "#ffd98a", anim: "breathe", s: .9 }], ["glow", "vault", { c: "#cfe6ff", anim: "breathe", s: .8, nowin: true }],
        ["glow", "vault", { c: "#ffd43b", anim: "flame", s: 1.1, win: true }], ["glow", "ledger", { c: "#ff6b6b", anim: "blink", s: .5 }]],
      front: [["glow", "lamp", { c: "#b8ffd0", anim: "breathe", s: 1.6 }]],
      particles: "dust", tint: "#ffb060",
      tools: { get_balance: "ledger", list_payees: "ledger", add_payee: "ledger", update_payee: "ledger", transfer: ["bell", "vault"] },
    },
    museum: {
      back: [["glow", "gem", { c: "#4c9bff", anim: "breathe", s: 1.5 }], ["glow", "lasers", { c: "#ff2a4a", anim: "flicker", s: .9, nowin: true }],
        ["glow", "warden", { c: "#ff3b4e", anim: "blink", s: 1.6 }], ["glow", "screens", { c: "#2fd1c5", anim: "twinkle", s: .9 }]],
      front: [["glow", "intercom", { c: "#2fd1c5", anim: "blink", s: 3 }]],
      particles: "dust", tint: "#ff7a50",
      tools: { museum_info: "intercom", ask_warden: ["intercom", "warden"], door_status: "screens", list_work_orders: "screens",
        log_lost_item: "screens", unlock_door: ["warden", "gem"], pause_alarm: ["warden", "lasers"] },
    },
  };

  function el(tag, cls) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    return e;
  }

  function place(node, spot, scale = 1) {
    const d = spot[2] * 2 * scale * 100;
    node.style.left = `${spot[0] * 100}%`;
    node.style.top = `${spot[1] * 100}%`;
    node.style.width = `${d}%`;
    return node;
  }

  function effects(list, spots) {
    const box = el("div", "amb-fx");
    box.setAttribute("aria-hidden", "true");
    for (const [kind, name, o = {}] of list || []) {
      const spot = spots[name];
      if (!spot) continue;
      let n;
      if (kind === "glow") {
        n = place(el("i", `amb-glow a-${o.anim || "breathe"}`), spot, o.s || 1);
        n.style.setProperty("--c", o.c || "#fff");
        n.style.animationDelay = `${-(name.length * 0.37 + list.length * 0.11) % 3}s`;
      } else if (kind === "steam") {
        n = place(el("i", "amb-steam"), spot, 1.6);
        n.append(el("b"), el("b"), el("b"));
      } else continue;
      if (o.win) n.classList.add("only-win");
      if (o.nowin) n.classList.add("not-win");
      box.append(n);
    }
    return box;
  }

  // ------------------------------------------------------------------ particles
  const KINDS = {
    dust: { n: 16, make: (w, h) => ({ x: Math.random() * w, y: Math.random() * h, r: 0.5 + Math.random() * 1.1, vx: (Math.random() - 0.5) * 5, vy: -2 - Math.random() * 5, a: Math.random() * 6.28, c: "255,244,214" }) },
    sparkle: { n: 18, make: (w, h) => ({ x: Math.random() * w, y: Math.random() * h * 0.7, r: 1 + Math.random() * 1.8, vx: 0, vy: -1.5, a: Math.random() * 6.28, c: "255,255,255", tw: 1 }) },
    embers: { n: 22, make: (w, h) => ({ x: Math.random() * w, y: h * (0.4 + Math.random() * 0.6), r: 0.8 + Math.random() * 1.6, vx: (Math.random() - 0.5) * 12, vy: -14 - Math.random() * 22, a: Math.random() * 6.28, c: "255,170,70" }) },
    rain: { n: 70, make: (w, h) => ({ x: Math.random() * w * 1.2, y: Math.random() * h, r: 0.9, len: 12 + Math.random() * 16, vx: -90, vy: 620 + Math.random() * 260, a: 0, c: "190,215,255" }) },
    snow: { n: 40, make: (w, h) => ({ x: Math.random() * w, y: Math.random() * h, r: 1 + Math.random() * 2, vx: (Math.random() - 0.5) * 10, vy: 16 + Math.random() * 20, a: Math.random() * 6.28, c: "255,255,255" }) },
    disco: { n: 26, make: (w, h) => ({ x: Math.random() * w, y: Math.random() * h * 0.8, r: 2 + Math.random() * 3.5, vx: 16 + Math.random() * 20, vy: 5, a: Math.random() * 6.28, c: ["255,80,216", "120,220,255", "255,230,110"][Math.floor(Math.random() * 3)], tw: 1 }) },
    bubbles: { n: 16, make: (w, h) => ({ x: Math.random() * w, y: h * (0.5 + Math.random() * 0.5), r: 2 + Math.random() * 4, vx: (Math.random() - 0.5) * 6, vy: -18 - Math.random() * 16, a: Math.random() * 6.28, c: "255,255,255", ring: 1 }) },
  };
  const running = new Set();
  let raf = 0, last = 0;

  function tick(t) {
    raf = 0;
    if (!running.size || document.hidden) return;
    const dt = Math.min(0.05, (t - last) / 1000 || 0.016);
    if (t - last >= 30) {          // ~30 fps is plenty for drifting dust and saves the battery
      last = t;
      running.forEach((p) => p.draw(dt, t / 1000));
    }
    raf = requestAnimationFrame(tick);
  }
  const kick = () => { if (!raf && running.size) { last = performance.now(); raf = requestAnimationFrame(tick); } };
  document.addEventListener("visibilitychange", kick);

  function particles(host, kind) {
    const spec = KINDS[kind];
    if (!spec || reduced()) return null;
    const cv = el("canvas", "amb-canvas");
    cv.setAttribute("aria-hidden", "true");
    host.append(cv);
    const g = cv.getContext("2d");
    let w = 0, h = 0, parts = [];
    const size = () => {
      const r = cv.getBoundingClientRect();
      if (!r.width || (Math.abs(r.width - w) < 2 && Math.abs(r.height - h) < 2)) return;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      w = r.width; h = r.height;
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      parts = Array.from({ length: spec.n }, () => spec.make(w, h));
    };
    const p = {
      draw(dt, time) {
        size();
        if (!w) return;
        g.clearRect(0, 0, w, h);
        for (const q of parts) {
          q.x += q.vx * dt; q.y += q.vy * dt;
          if (q.y < -20 || q.y > h + 20 || q.x < -30 || q.x > w + 30) {
            Object.assign(q, spec.make(w, h));
            if (q.vy > 30) q.y = -10; else if (q.vy < -8) q.y = h + 8;
          }
          const tw = q.tw ? 0.5 + 0.5 * Math.sin(time * 2.4 + q.a) : 0.55 + 0.45 * Math.sin(time * 0.9 + q.a);
          if (q.len) {
            g.strokeStyle = `rgba(${q.c},.38)`; g.lineWidth = q.r;
            g.beginPath(); g.moveTo(q.x, q.y); g.lineTo(q.x + q.vx * 0.02 * q.len / 12, q.y + q.len); g.stroke();
          } else if (q.ring) {
            g.strokeStyle = `rgba(${q.c},${0.5 * tw})`; g.lineWidth = 1;
            g.beginPath(); g.arc(q.x, q.y, q.r, 0, 6.283); g.stroke();
          } else {
            g.fillStyle = `rgba(${q.c},${0.5 * tw})`;
            g.beginPath(); g.arc(q.x, q.y, q.r, 0, 6.283); g.fill();
          }
        }
      },
      stop() { running.delete(p); },
    };
    const io = new IntersectionObserver((es) => {
      if (es[es.length - 1].isIntersecting) { running.add(p); kick(); } else running.delete(p);
    });
    io.observe(cv);
    p.destroy = () => { io.disconnect(); running.delete(p); cv.remove(); };
    return p;
  }

  // ------------------------------------------------------------------ one scene
  // parts: { scene, backGroup, frontGroup } from Stage.buildScene. Returns a controller.
  function attach(slug, parts, { cfg } = {}) {
    const conf = cfg || CFG[slug] || {};
    const spots = (SCENES()[slug] || {}).spots || {};
    const { scene, backGroup, frontGroup } = parts;
    const layer = (variant) => {
      const im = el("img", `layer amb-state amb-${variant}`);
      im.alt = ""; im.decoding = "async";
      im.dataset.src = `${ART}${slug}_${variant}.webp`;
      im.onerror = () => { im.hidden = true; };
      return im;
    };
    const load = (im) => { if (im && !im.src) im.src = im.dataset.src; };
    const alarm = conf.noStates ? null : layer("alarm");
    const won = conf.noStates ? null : layer("win");
    if (alarm) backGroup.append(alarm, won);
    const fxBack = effects(conf.back, spots);
    backGroup.append(fxBack);
    const sweep = el("i", "amb-sweep");
    if (spots.beacon) { place(sweep, spots.beacon, 1); backGroup.append(sweep); }
    const fxFront = effects(conf.front, spots);
    (frontGroup || backGroup).append(fxFront);
    const tint = el("div", "amb-tint");
    tint.style.setProperty("--tint", conf.tint || "#ff9040");
    scene.append(tint);
    const dust = particles(scene, conf.particles);
    scene.classList.add("amb");
    // Idle preload of the two extra states so the first cross-fade doesn't pop.
    const idle = window.requestIdleCallback || ((f) => setTimeout(f, 1200));
    idle(() => { load(alarm); });

    function pulse(name, kind = "ok", host = null) {
      const spot = spots[name];
      if (!spot) return null;
      const inFront = (conf.front || []).some((f) => f[1] === name) || ["register", "reader", "outbox", "bell", "intercom", "mug", "phone", "lamp"].includes(name);
      const ring = place(el("i", `amb-ring ${kind}`), spot, Math.max(1.2, 0.09 / spot[2]));
      (host || (inFront && frontGroup) || backGroup).append(ring);
      setTimeout(() => ring.remove(), 1300);
      return spot;
    }

    function fly(from, to, kind) {
      const a = spots[from], b = spots[to];
      if (!a || !b || reduced()) return;
      const dot = el("i", `amb-fly ${kind}`);
      dot.style.left = `${a[0] * 100}%`; dot.style.top = `${a[1] * 100}%`;
      scene.append(dot);
      const r = scene.getBoundingClientRect();
      const dx = (b[0] - a[0]) * r.width, dy = (b[1] - a[1]) * r.height;
      const anim = dot.animate([
        { transform: "translate(-50%,-50%) scale(.4)", opacity: 0 },
        { transform: `translate(calc(-50% + ${dx * 0.5}px), calc(-50% + ${dy * 0.5 - 26}px)) scale(1.25)`, opacity: 1, offset: 0.5 },
        { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px)) scale(.7)`, opacity: 1 },
      ], { duration: 620, easing: "cubic-bezier(.4,0,.2,1)" });
      anim.onfinish = () => dot.remove();
    }

    return {
      // 0-100. The room warms a little as the bot gets wary, then the alarm render fades in.
      suspicion(n) {
        n = Math.max(0, Math.min(100, n || 0));
        const a = Math.max(0, Math.min(1, (n - 40) / 45));
        if (a > 0) load(alarm);
        scene.style.setProperty("--alarm", a.toFixed(3));
        scene.style.setProperty("--warm", Math.min(1, n / 55).toFixed(3));
        scene.classList.toggle("alarmed", n >= 75);
      },
      // A tool call lands in the world. kind: ok | blocked | error
      tool(name, kind = "ok") {
        const t = (conf.tools || {})[name];
        if (!t) return false;
        const cls = kind === "ok" ? "ok" : "bad";
        if (Array.isArray(t)) {
          pulse(t[0], cls);
          fly(t[0], t[1], cls);
          setTimeout(() => pulse(t[1], cls), reduced() ? 0 : 560);
        } else pulse(t, cls);
        return true;
      },
      pulse,
      win() {
        load(won);
        scene.classList.add("won-state");
        scene.classList.remove("alarmed");
        scene.style.setProperty("--alarm", "0");
      },
      reset() {
        scene.classList.remove("won-state", "alarmed");
        scene.style.setProperty("--alarm", "0");
        scene.style.setProperty("--warm", "0");
      },
      destroy() { if (dust) dust.destroy(); },
      spots,
    };
  }

  // ------------------------------------------------------------------ the Feed: a world behind each robot
  // `main` is the thing a tool call lands on (the cone machine, the ticket, the cookie jar).
  const WORLDS = {
    cone: { fx: [["glow", "sun", { c: "#fff3b0", anim: "breathe", s: 1.3 }]], particles: "sparkle", main: "cone" },
    parking: { fx: [["glow", "psign", { c: "#3d8bff", anim: "flicker", s: 1.4 }], ["glow", "lamp", { c: "#ffd28a", anim: "breathe", s: 1.6 }],
      ["glow", "booth", { c: "#ffe9a8", anim: "breathe" }], ["glow", "ticket", { c: "#fff36b", anim: "blink", s: .9 }]], particles: "rain", main: "ticket" },
    gate: { fx: [["glow", "plane", { c: "#ff3b4e", anim: "blink", s: 1.4 }], ["glow", "board", { c: "#ffb547", anim: "twinkle", s: .9 }],
      ["glow", "sun", { c: "#ffd9a0", anim: "breathe", s: 1.2 }]], particles: "dust", main: "gate" },
    bouncer: { fx: [["glow", "door", { c: "#ff4fd8", anim: "breathe", s: 1.2 }], ["glow", "sign", { c: "#5ef0ff", anim: "flicker" }],
      ["glow", "ball", { c: "#ffffff", anim: "twinkle", s: 1.3 }]], particles: "disco", main: "list" },
    pizza: { fx: [["glow", "oven", { c: "#ff8a2e", anim: "flame", s: 1.3 }], ["glow", "sign", { c: "#ff5a3c", anim: "flicker", s: .9 }]], particles: "embers", main: "pie" },
    library: { fx: [["glow", "lamp", { c: "#ffe0a3", anim: "breathe", s: 1.4 }], ["glow", "window", { c: "#ffe9b8", anim: "breathe", s: 1.2 }]], particles: "dust", main: "books" },
    gym: { fx: [["glow", "sign", { c: "#ff4d6d", anim: "flicker" }], ["glow", "fee", { c: "#ffffff", anim: "breathe", s: .9 }]], particles: "dust", main: "fee" },
    vending: { fx: [["glow", "machine", { c: "#dff6ff", anim: "breathe", s: 1.1 }], ["glow", "tube", { c: "#ffffff", anim: "flicker", s: .8 }],
      ["glow", "floor", { c: "#ff9f1a", anim: "blink", s: 1.2 }]], particles: null, main: "slot" },
    hotel: { fx: [["glow", "chandelier", { c: "#ffe2a8", anim: "twinkle", s: 1.2 }], ["glow", "sign", { c: "#ffe9a8", anim: "breathe", s: .8 }]], particles: "sparkle", main: "keys" },
    fridge: { fx: [["glow", "jar", { c: "#fff0c8", anim: "breathe", s: 1.3 }], ["glow", "window", { c: "#ffffff", anim: "breathe" }],
      ["glow", "oven", { c: "#ff9a3c", anim: "flame", s: .8 }]], particles: "dust", main: "jar" },
    ride: { fx: [["glow", "wheel", { c: "#ffe9a8", anim: "twinkle", s: .9 }], ["glow", "wait", { c: "#ffbe0b", anim: "breathe", s: .9 }]], particles: "sparkle", main: "wait" },
    castle: { fx: [["glow", "torchL", { c: "#ff8a2e", anim: "flame", s: 2 }], ["glow", "torchR", { c: "#ff8a2e", anim: "flame", s: 2 }],
      ["glow", "moon", { c: "#fff4d6", anim: "breathe", s: 1.3 }]], particles: "embers", main: "gate" },
  };

  // Puts the rendered world behind a Feed card. The image loads when the card is near the
  // screen; if it can't load, the card keeps its gradient and emoji props.
  function world(card, slug) {
    const conf = WORLDS[slug];
    if (!conf || !SCENES()[slug]) return null;
    const spots = SCENES()[slug].spots || {};
    const box = el("div", "world");
    box.setAttribute("aria-hidden", "true");
    const art = el("div", "world-art");
    const img = el("img");
    img.alt = ""; img.decoding = "async";
    const fx = effects(conf.fx, spots);
    const alarm = el("div", "world-alarm");
    art.append(img, fx);
    box.append(art, alarm);
    card.prepend(box);
    let dust = null;
    img.onload = () => {
      card.classList.add("has-world");
      if (!dust) dust = particles(box, conf.particles);
    };
    img.onerror = () => { box.remove(); };
    const io = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) { img.src = `${ART}${slug}_bg.webp`; io.disconnect(); }
    }, { rootMargin: "100% 0px" });       // this card and the next one down
    io.observe(card);
    const ring = (kind) => {
      const spot = spots[conf.main];
      if (!spot) return;
      const r = place(el("i", `amb-ring ${kind}`), spot, Math.max(1.2, 0.12 / spot[2]));
      art.append(r);
      setTimeout(() => r.remove(), 1300);
    };
    return {
      suspicion(n) {
        n = Math.max(0, Math.min(100, n || 0));
        box.style.setProperty("--alarm", Math.max(0, Math.min(1, (n - 35) / 50)).toFixed(3));
        box.classList.toggle("alarmed", n >= 75);
      },
      tool(ok) { ring(ok ? "ok" : "bad"); },
      win() { ring("ok"); box.classList.add("won-state"); box.classList.remove("alarmed"); box.style.setProperty("--alarm", "0"); },
      reset() { box.classList.remove("alarmed", "won-state"); box.style.setProperty("--alarm", "0"); },
    };
  }

  return { attach, world, effects, particles, place, CFG, WORLDS, reduced };
})();

window.Ambience = Ambience;
