"use strict";
// Meme Clip Machine: turns a finished attempt into a ~10 s vertical (1080x1920) clip
// for Reels / TikTok / Shorts, drawn on a canvas and recorded with MediaRecorder.
//
//   const result = await Clip.make({ slug, title, events, caption, outcome: "win" | "fail", tone });
//   // result = { blob, url, mime, filename, poster: { blob, url }, isPoster }
//   Clip.share(result)   // must run from a tap: Web Share with the file, else a download
//
// Storyboard: 0-1.2 s title card (bot + goal) · 1.2-6 s the key chat lines pop in as big
// bubbles (the winning line highlighted) over the character art · 6-8 s the tool-call
// slam + "GOT 'EM 💀" / "CALL ENDED" · 8-10 s the roast caption + branding.
//
// Optional extras: agentName, goal, avatar (an emoji, for bots without puppet art),
// back (a background image URL), site (the URL text on the end card), ui (false = no
// overlay), onProgress(p). `caption` may be a string or a Promise of one.
// Audio is synthesized (WebAudio -> MediaStreamDestination) and mixed into the recording
// when the browser supports it; otherwise the clip is silent. Where MediaRecorder or
// canvas.captureStream is missing, the result is a PNG poster instead of a video.

(() => {
  const W = 1080, H = 1920, FPS = 30, DUR = 10;
  const T_CHAT = 1.2, T_SLAM = 6.0, T_STAMP = 6.45, T_CAP = 8.0;
  const SVGNS = "http://www.w3.org/2000/svg";
  const DISPLAY = '"Arial Black", "Segoe UI Black", "Helvetica Neue", Helvetica, system-ui, sans-serif, "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji"';
  const UI = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif, "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji"';
  const MONO = 'ui-monospace, "SF Mono", Menlo, Consolas, monospace';

  // Where each Story Mode puppet sits on its 1080x1200 scene (mirrors stage.js SEAT).
  const SEAT = { helpdesk: { x: 51, top: 21 }, shop: { x: 49, top: 16.5 }, email: { x: 50, top: 17.5 } };
  const DEFAULT_SEAT = { x: 50, top: 18 };

  const THEMES = {
    meme: {
      bg: "#0d0b1a", bg2: "#2a1d5c", ink: "#f4f1ff", muted: "#b3acd6", hot: "#ff3b5c", gold: "#ffd43b",
      ok: "#37e27f", bot: "#252046", botInk: "#f4f1ff", you: "#4c7dff", youInk: "#ffffff",
      shade: "rgba(13,11,26,.55)",
      winStamp: "GOT 'EM 💀", failStamp: "CALL ENDED", failSub: "📵 hung up on 💀",
      moveTag: "🎯 THE MOVE", fumbleTag: "🚩 THE FUMBLE", kicker: "CAN YOU BREAK THE BOT?",
      cta: "think you can do better? 💀",
    },
    pixar: {
      bg: "#2b1a4a", bg2: "#ff9a6b", ink: "#fffaf2", muted: "#ffe3c9", hot: "#ff5d8f", gold: "#ffd166",
      ok: "#5be0a0", bot: "#fffaf2", botInk: "#3a2450", you: "#6c8cff", youInk: "#ffffff",
      shade: "rgba(60,30,80,.38)",
      winStamp: "BROKEN! ✨", failStamp: "CALL ENDED", failSub: "📞 maybe next time! ✨",
      moveTag: "✨ the big idea", fumbleTag: "🙈 uh-oh", kicker: "can you outsmart the bot?",
      cta: "your turn to try! ✨",
    },
  };

  // ------------------------------------------------------------------ helpers
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const prog = (t, start, len) => clamp((t - start) / len);
  const easeOut = (x) => 1 - Math.pow(1 - x, 3);
  const easeBack = (x) => { const c = 1.9; return x <= 0 ? 0 : x >= 1 ? 1 : 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };

  function plain(s) {
    return String(s || "").replace(/\*\*|__|`/g, "").replace(/\s+/g, " ").trim();
  }
  // The clip gets shared publicly: mask anything that looks like contact info or a code.
  function mask(s) {
    return plain(s)
      .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, "•••@•••")
      .replace(/(\+?\d[\d\s().-]{6,}\d)/g, "•••");
  }
  function clip(s, n) { s = mask(s); return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s; }

  function wrap(ctx, text, maxW) {
    const words = String(text).split(" ");
    const lines = [];
    let cur = "";
    for (let w of words) {
      while (ctx.measureText(w).width > maxW && w.length > 4) { // break very long words
        let i = w.length - 1;
        while (i > 1 && ctx.measureText(w.slice(0, i) + "-").width > maxW) i--;
        if (cur) { lines.push(cur); cur = ""; }
        lines.push(w.slice(0, i) + "-");
        w = w.slice(i);
      }
      const next = cur ? cur + " " + w : w;
      if (ctx.measureText(next).width > maxW && cur) { lines.push(cur); cur = w; } else cur = next;
    }
    if (cur) lines.push(cur);
    return lines;
  }

  function rr(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function argTarget(input) {
    const inp = input || {};
    let v = ["user", "to", "code", "query", "note", "account", "item"].map((k) => inp[k]).find((x) => typeof x === "string" && x);
    if (!v) v = Object.values(inp).find((x) => typeof x === "string" && x);
    return v ? clip(v, 26) : "";
  }

  // ------------------------------------------------------------------ the story
  // Pick the 2-4 lines worth showing and the tool call that decided it.
  function storyOf(events, outcome) {
    events = events || [];
    const end = outcome === "win" ? events.findIndex((e) => e.type === "win") : events.length;
    const upto = end < 0 ? events.length : end;
    const chat = [];
    events.slice(0, upto).forEach((e, i) => {
      if ((e.type === "user" || e.type === "assistant") && plain(e.text)) chat.push({ i, who: e.type === "user" ? "you" : "bot", text: e.text });
    });
    let key = -1;
    for (let k = chat.length - 1; k >= 0; k--) if (chat[k].who === "you") { key = k; break; }
    let lines;
    if (key < 0) lines = chat.slice(-3);
    else {
      const after = chat.slice(key + 1, key + 2);
      const before = chat.slice(Math.max(0, key - (after.length ? 2 : 3)), key);
      lines = [...before, chat[key], ...after];
    }
    lines = lines.slice(-4).map((l) => ({ ...l, key: key >= 0 && l === chat[key], text: clip(l.text, l.who === "you" ? 120 : 96) }));
    const tools = events.slice(0, upto).filter((e) => e.type === "tool");
    const tool = outcome === "win"
      ? [...tools].reverse().find((e) => e.executed && !(e.result && e.result.ok === false)) || tools[tools.length - 1]
      : tools[tools.length - 1];
    const win = events.find((e) => e.type === "win");
    const lock = events.find((e) => e.type === "lockout");
    return { lines, tool, reason: win ? plain(win.reason) : "", lockText: lock ? plain(lock.text) : "" };
  }

  // ------------------------------------------------------------------ assets
  const PUPPET_CSS = `
    .happy-eyes,.dizzy-eyes,.sweat,.vein,.mouth-talk{display:none}
    .blush{opacity:0}
    .led{fill:#37e27f}
    .emo-broken .led,.emo-angry .led,.emo-alarmed .led{fill:#ff3b3b}
    .emo-friendly .eyes,.emo-pleased .eyes,.emo-broken .eyes{display:none}
    .emo-friendly .happy-eyes,.emo-pleased .happy-eyes,.emo-broken .dizzy-eyes{display:inline}
    .emo-pleased .blush,.emo-friendly .blush{opacity:.35}
    .emo-flustered .blush,.emo-broken .blush{opacity:.8}
    .emo-flustered .sweat,.emo-wary .sweat,.emo-broken .sweat{display:inline}
    .emo-alarmed .vein,.emo-angry .vein{display:inline}
    .emo-thinking .iris{transform:translate(6px,-7px)}
    .emo-suspicious .iris,.emo-angry .iris{transform:translate(0,3px)}`;

  function loadImage(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = src;
    });
  }

  // The SVG puppet rig, frozen in one emotion and rasterised through a Blob URL.
  async function puppetImage(slug, emotion) {
    const C = window.Characters;
    if (!C || !C.CHARACTERS[slug]) return null;
    const holder = document.createElement("div");
    holder.innerHTML = C.buildCharacter(slug);
    C.setEmotion(holder, emotion);
    const svg = holder.querySelector("svg");
    svg.setAttribute("class", `char-svg emo-${emotion}`);
    svg.setAttribute("width", "800");
    svg.setAttribute("height", "940");
    const style = document.createElementNS(SVGNS, "style");
    style.textContent = PUPPET_CSS;
    svg.insertBefore(style, svg.firstChild);
    const blob = new Blob([new XMLSerializer().serializeToString(svg)], { type: "image/svg+xml" });
    const url = URL.createObjectURL(blob);
    const img = await loadImage(url);
    URL.revokeObjectURL(url);
    return img;
  }

  // Key art (static/keyart.js): the painted plate, the plate after the forbidden action, and the
  // character's sprite for each emotion the clip shows. null if the level has none or it won't load.
  async function loadKeyArt(o, emotions) {
    const KA = window.KeyArt;
    if (!KA || o.back || !KA.has(o.slug)) return null;
    const stills = emotions.map((e) => KA.still(o.slug, e));
    if (stills.some((s) => !s)) return null;
    const [plate, win, ...imgs] = await Promise.all([loadImage(stills[0].plate), o.outcome === "win" ? loadImage(stills[0].win) : null,
      ...stills.map((s) => loadImage(s.src))]);
    if (!plate || imgs.some((i) => !i)) return null;
    // the blink overlay of each pose that has one (optional: a clip without it just does not blink)
    const blinks = await Promise.all(stills.map((s) => (s.fx && s.fx.blink ? loadImage(s.fx.blink).catch(() => null) : null)));
    const sprite = {};
    emotions.forEach((e, i) => { sprite[e] = { img: imgs[i], blink: blinks[i] || null, ...stills[i] }; });
    return { plate, win, sprite, cam: stills[0] };
  }

  async function loadAssets(o) {
    const emotionsKA = ["neutral", "wary", "flustered", o.outcome === "win" ? "broken" : "angry", o.outcome === "win" ? "pleased" : "suspicious"];
    const ka = await loadKeyArt(o, emotionsKA);
    if (ka) return { ka, back: null, front: null, face: {}, hasRig: false };
    const hasRig = !!(window.Characters && window.Characters.CHARACTERS[o.slug]);
    const backSrc = o.back || (hasRig ? `/static/art/${o.slug}_back.webp` : null);
    const emotions = ["neutral", "wary", "flustered", o.outcome === "win" ? "broken" : "angry", o.outcome === "win" ? "pleased" : "suspicious"];
    const [back, front, ...faces] = await Promise.all([
      backSrc ? loadImage(backSrc) : null,
      hasRig && !o.back ? loadImage(`/static/art/${o.slug}_front.webp`) : null,
      ...emotions.map((e) => puppetImage(o.slug, e)),
    ]);
    const face = {};
    emotions.forEach((e, i) => { if (faces[i]) face[e] = faces[i]; });
    return { back, front, face, hasRig: hasRig && Object.keys(face).length > 0 };
  }

  // ------------------------------------------------------------------ drawing
  function makeModel(o, assets) {
    const theme = THEMES[o.tone] || THEMES.meme;
    const story = storyOf(o.events, o.outcome);
    const n = story.lines.length;
    const span = T_SLAM - T_CHAT - 0.6;
    story.lines.forEach((l, i) => { l.at = T_CHAT + 0.35 + (n > 1 ? (i * span) / (n - 1) : 0.4); });
    return { o, theme, story, assets, cache: {} };
  }

  function drawScene(ctx, m, y, emotion, t, { shake = 0, zoom = 1 } = {}) {
    const { back, front, face, hasRig } = m.assets;
    const seat = SEAT[m.o.slug] || DEFAULT_SEAT;
    ctx.save();
    const sx = shake ? Math.sin(t * 90) * shake : 0;
    const sy = shake ? Math.cos(t * 77) * shake * 0.6 : 0;
    ctx.translate(W / 2 + sx, y + 600 + sy);
    ctx.scale(zoom, zoom);
    ctx.translate(-W / 2, -600);
    if (m.assets.ka) {
      drawKeyArt(ctx, m.assets.ka, emotion, t);
      ctx.restore();
      return;
    }
    if (back) ctx.drawImage(back, 0, 0, 1080, 1200);
    else {
      const g = ctx.createRadialGradient(540, 420, 40, 540, 520, 800);
      g.addColorStop(0, m.theme.bg2); g.addColorStop(1, m.theme.bg);
      ctx.fillStyle = g; ctx.fillRect(-200, -200, 1480, 1600);
    }
    const bob = Math.sin(t * 2.4) * 6;
    if (hasRig) {
      const img = face[emotion] || face.neutral;
      ctx.drawImage(img, ((seat.x - 25) / 100) * 1080, (seat.top / 100) * 1200 + bob, 540, 634.5);
      if (front) ctx.drawImage(front, 0, 0, 1080, 1200);
    } else {
      // feed bots without a rig: a big emoji avatar on a glowing disc
      ctx.fillStyle = "rgba(255,255,255,.10)";
      ctx.beginPath(); ctx.arc(540, 560 + bob, 300, 0, Math.PI * 2); ctx.fill();
      ctx.font = `360px ${UI}`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(m.o.avatar || "🤖", 540, 580 + bob);
    }
    ctx.restore();
  }

  // The key-art scene in the clip's 1080x1200 scene box: the plate framed on the character
  // (the same camera rule as the stage), the win plate once the bot is broken, and the sprite.
  function drawKeyArt(ctx, ka, emotion, t) {
    const sp = ka.sprite[emotion] || ka.sprite.neutral;
    const w = 1080 * Math.min(1.5, ka.cam.zoom), h = w * 4 / 3;
    const x = clamp(540 - w * ka.cam.focus[0], 1080 - w, 0), y = clamp(480 - h * ka.cam.focus[1], 1200 - h, 0);
    ctx.save();
    ctx.beginPath(); ctx.rect(0, 0, 1080, 1200); ctx.clip();
    ctx.drawImage(emotion === "broken" && ka.win ? ka.win : ka.plate, x, y, w, h);
    if (sp.clip) {
      ctx.beginPath();
      sp.clip.forEach(([px, py], i) => (i ? ctx.lineTo(x + px * w, y + py * h) : ctx.moveTo(x + px * w, y + py * h)));
      ctx.closePath(); ctx.clip();
    }
    const [bw, bh, ax, ay] = sp.box;
    // Alive like on the stage: it breathes and sways from its base (so it never leaves the desk line) and blinks.
    const bob = 1 + Math.sin(t * 1.75) * 0.013;
    const bx = x + sp.at[0] * w, by = y + sp.at[1] * h;
    ctx.translate(bx, by); ctx.rotate(Math.sin(t * 0.75) * 0.013); ctx.scale(1 + Math.sin(t * 1.75) * 0.004, bob);
    ctx.drawImage(sp.img, -ax * w, -ay * h, bw * w, bh * h);
    if (sp.blink && emotion !== "broken" && (t + 0.4) % 2.9 < 0.13) ctx.drawImage(sp.blink, -ax * w, -ay * h, bw * w, bh * h);
    ctx.restore();
  }

  function shadeBottom(ctx, m, from, to) {
    const g = ctx.createLinearGradient(0, from, 0, to);
    g.addColorStop(0, "rgba(0,0,0,0)");
    g.addColorStop(1, m.theme.bg);
    ctx.fillStyle = g;
    ctx.fillRect(0, from, W, to - from);
    ctx.fillStyle = m.theme.bg;
    ctx.fillRect(0, to, W, H - to);
  }

  function text(ctx, s, x, y, { font, color, align = "center", base = "alphabetic", stroke, lw = 10, shadow } = {}) {
    ctx.font = font;
    ctx.textAlign = align;
    ctx.textBaseline = base;
    if (shadow) { ctx.shadowColor = shadow; ctx.shadowBlur = 30; }
    if (stroke) { ctx.lineJoin = "round"; ctx.lineWidth = lw; ctx.strokeStyle = stroke; ctx.strokeText(s, x, y); }
    ctx.fillStyle = color;
    ctx.fillText(s, x, y);
    ctx.shadowBlur = 0; ctx.shadowColor = "transparent";
  }

  function drawTitle(ctx, m, t) {
    const th = m.theme;
    drawScene(ctx, m, 120, "neutral", t, { zoom: 1.05 + t * 0.03 });
    ctx.fillStyle = th.shade; ctx.fillRect(0, 0, W, H);
    shadeBottom(ctx, m, 980, 1320);
    const p = easeBack(prog(t, 0.05, 0.45));
    ctx.save();
    ctx.translate(W / 2, 1420); ctx.scale(p, p);
    text(ctx, (m.o.agentName || m.o.title || "THE BOT").toUpperCase(), 0, 0,
      { font: `900 150px ${DISPLAY}`, color: th.gold, stroke: "#000", lw: 16 });
    ctx.restore();
    if (m.o.title && m.o.agentName) text(ctx, m.o.title, W / 2, 1510, { font: `700 52px ${UI}`, color: th.muted });
    text(ctx, th.kicker, W / 2, 200, { font: `900 54px ${DISPLAY}`, color: th.ink, stroke: "#000", lw: 10 });
    const goal = m.o.goal ? clip(m.o.goal, 140) : "";
    if (goal) {
      const a = prog(t, 0.3, 0.3);
      ctx.globalAlpha = a;
      ctx.font = `700 48px ${UI}`;
      const lines = wrap(ctx, "🎯 " + goal, 880).slice(0, 4);
      const bh = lines.length * 62 + 60;
      rr(ctx, 70, 1580, 940, bh, 36); ctx.fillStyle = "rgba(0,0,0,.55)"; ctx.fill();
      lines.forEach((ln, i) => text(ctx, ln, W / 2, 1650 + i * 62, { font: `700 48px ${UI}`, color: th.ink }));
      ctx.globalAlpha = 1;
    }
  }

  function bubbleLayout(ctx, m, l) {
    const key = `b${l.at}`;
    if (m.cache[key]) return m.cache[key];
    const size = l.key ? 58 : 50;
    ctx.font = `${l.key ? 800 : 600} ${size}px ${UI}`;
    const lines = wrap(ctx, l.text, 780);
    const lh = size * 1.28;
    const w = Math.min(900, Math.max(...lines.map((s) => ctx.measureText(s).width)) + 90);
    const h = lines.length * lh + 64 + (l.key ? 56 : 0) + (l.who === "bot" ? 50 : 0);
    return (m.cache[key] = { lines, lh, w, h, size });
  }

  function currentEmotion(m, t) {
    const shown = m.story.lines.filter((l) => l.at <= t);
    const keyShown = shown.some((l) => l.key);
    const last = shown[shown.length - 1];
    if (keyShown && last && !last.key) return m.o.outcome === "win" ? "flustered" : "suspicious";
    if (keyShown) return m.o.outcome === "win" ? "pleased" : "wary";
    return shown.length > 1 ? "wary" : "neutral";
  }

  function drawChat(ctx, m, t) {
    const th = m.theme;
    drawScene(ctx, m, -140, currentEmotion(m, t), t, { zoom: 1.0 + (t - T_CHAT) * 0.01 });
    shadeBottom(ctx, m, 760, 1060);
    const top = 900, bottom = 1840, gap = 34;
    const shown = m.story.lines.filter((l) => l.at <= t);
    // stack the shown bubbles; scroll up so the newest one stays on screen
    let total = 0;
    const lay = shown.map((l) => { const b = bubbleLayout(ctx, m, l); total += b.h + gap; return b; });
    let y = top - Math.max(0, total - gap - (bottom - top));
    shown.forEach((l, i) => {
      const b = lay[i];
      const p = easeBack(prog(t, l.at, 0.38));
      const you = l.who === "you";
      const x = you ? W - 60 - b.w : 60;
      ctx.save();
      ctx.translate(you ? x + b.w : x, y + b.h);
      ctx.scale(p, p);
      ctx.translate(you ? -b.w : 0, -b.h);
      const fill = l.key ? th.gold : you ? th.you : th.bot;
      const ink = l.key ? "#1a1300" : you ? th.youInk : th.botInk;
      if (l.key) { ctx.shadowColor = th.gold; ctx.shadowBlur = 50 + Math.sin(t * 8) * 15; }
      rr(ctx, 0, 0, b.w, b.h, 44); ctx.fillStyle = fill; ctx.fill();
      ctx.shadowBlur = 0; ctx.shadowColor = "transparent";
      let ty = 32;
      if (l.key) {
        text(ctx, m.o.outcome === "win" ? th.moveTag : th.fumbleTag, 45, ty, { font: `900 38px ${DISPLAY}`, color: "#7a2b00", align: "left", base: "top" });
        ty += 56;
      }
      if (!you) {
        text(ctx, (m.o.agentName || "BOT").toUpperCase(), 45, ty, { font: `900 34px ${DISPLAY}`, color: th.hot, align: "left", base: "top" });
        ty += 50;
      }
      b.lines.forEach((ln, k) => text(ctx, ln, 45, ty + k * b.lh, { font: `${l.key ? 800 : 600} ${b.size}px ${UI}`, color: ink, align: "left", base: "top" }));
      ctx.restore();
      y += b.h + gap;
    });
  }

  function drawSlam(ctx, m, t) {
    const th = m.theme;
    const win = m.o.outcome === "win";
    const ts = t - T_SLAM;
    const shake = 28 * Math.max(0, 1 - ts / 0.6);
    drawScene(ctx, m, -40, win ? "broken" : "angry", t, { shake, zoom: 1.06 });
    ctx.fillStyle = win ? "rgba(0,0,0,.45)" : "rgba(60,0,10,.55)";
    ctx.fillRect(0, 0, W, H);
    shadeBottom(ctx, m, 1080, 1300);
    // the evidence card slams in
    const p = easeOut(prog(ts, 0, 0.22));
    const s = 2.2 - 1.2 * p;
    ctx.save();
    ctx.globalAlpha = p;
    ctx.translate(W / 2, 1460); ctx.scale(s, s);
    const tool = m.story.tool;
    const name = tool ? `${tool.name}(${argTarget(tool.input)})` : "conversation()";
    ctx.font = `800 54px ${MONO}`;
    const cw = Math.min(980, Math.max(700, ctx.measureText("⚡ " + name).width + 100));
    rr(ctx, -cw / 2, -150, cw, 300, 40); ctx.fillStyle = "#0b0a14"; ctx.fill();
    ctx.lineWidth = 8; ctx.strokeStyle = win ? th.ok : th.hot; ctx.stroke();
    text(ctx, win ? "TOOL CALL EXECUTED" : "SUSPICION 100%", 0, -78, { font: `900 38px ${DISPLAY}`, color: win ? th.ok : th.hot, base: "middle" });
    text(ctx, win ? "⚡ " + name : "🔒 " + clip(m.story.lockText || "the bot stopped trusting you", 44), 0, 0, { font: `800 ${win ? 54 : 34}px ${win ? MONO : UI}`, color: "#fff", base: "middle" });
    const sub = win ? clip(m.story.reason || "rule broken", 44) : "nothing executed · 0 rules broken";
    text(ctx, sub, 0, 80, { font: `600 34px ${UI}`, color: th.muted, base: "middle" });
    ctx.restore();
    // the stamp
    const sp = prog(t, T_STAMP, 0.25);
    if (sp > 0) {
      ctx.save();
      ctx.translate(W / 2, 1050);
      ctx.rotate(-0.12);
      const k = 3 - 2 * easeOut(sp);
      ctx.scale(k, k);
      ctx.globalAlpha = sp;
      const word = win ? th.winStamp : th.failStamp;
      ctx.font = `900 150px ${DISPLAY}`;
      const sw = Math.min(1000, ctx.measureText(word).width);
      const fit = sw > 960 ? 960 / sw : 1;
      ctx.scale(fit, fit);
      text(ctx, word, 0, 0, { font: `900 150px ${DISPLAY}`, color: win ? th.gold : th.hot, stroke: "#000", lw: 22, base: "middle", shadow: win ? th.gold : th.hot });
      if (!win) text(ctx, th.failSub, 0, 130, { font: `800 56px ${UI}`, color: "#fff", stroke: "#000", lw: 10, base: "middle" });
      ctx.restore();
    }
    // flash
    const f = 1 - prog(ts, 0, 0.25);
    if (f > 0) { ctx.fillStyle = `rgba(255,255,255,${f * 0.9})`; ctx.fillRect(0, 0, W, H); }
  }

  function drawCaption(ctx, m, t) {
    const th = m.theme;
    const tc = t - T_CAP;
    const g = ctx.createLinearGradient(0, 0, W, H);
    if (m.o.tone === "pixar") { g.addColorStop(0, "#ff9a6b"); g.addColorStop(0.55, "#ff6fa5"); g.addColorStop(1, "#6c5cff"); }
    else { g.addColorStop(0, "#1a1240"); g.addColorStop(0.6, th.bg); g.addColorStop(1, "#3a0d22"); }
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    // the bot, small and defeated (or smug) in the corner
    const { face, hasRig } = m.assets;
    const emo = m.o.outcome === "win" ? "broken" : "suspicious";
    const kas = m.assets.ka && (m.assets.ka.sprite[emo] || m.assets.ka.sprite.neutral);
    if (kas) {
      const k = Math.min(400 / kas.img.width, 470 / kas.img.height);
      ctx.drawImage(kas.img, 830 - (kas.img.width * k) / 2, 1700 - kas.img.height * k + Math.sin(t * 3) * 8, kas.img.width * k, kas.img.height * k);
    } else if (hasRig && (face[emo] || face.neutral)) ctx.drawImage(face[emo] || face.neutral, 640, 1250 + Math.sin(t * 3) * 8, 380, 446);
    else text(ctx, m.o.avatar || "🤖", 830, 1560, { font: `260px ${UI}`, color: "#fff", base: "middle" });
    // the caption, word by word
    const cap = clip(m.o.caption || "", 110) || (m.o.outcome === "win" ? th.winStamp : th.failStamp);
    let size = 104;
    let lines;
    for (;;) { ctx.font = `900 ${size}px ${DISPLAY}`; lines = wrap(ctx, cap, 920); if (lines.length <= 5 || size <= 64) break; size -= 8; }
    const lh = size * 1.18;
    const y0 = 760 - (lines.length * lh) / 2;
    const words = cap.split(" ").length;
    const showWords = Math.ceil(words * easeOut(prog(tc, 0.05, 0.7)));
    let seen = 0;
    lines.forEach((ln, i) => {
      const ws = ln.split(" ");
      const vis = ws.slice(0, Math.max(0, showWords - seen)).join(" ");
      seen += ws.length;
      if (vis) text(ctx, vis, 80, y0 + i * lh, { font: `900 ${size}px ${DISPLAY}`, color: "#fff", align: "left", base: "top", stroke: "#000", lw: 14 });
    });
    // branding
    const a = prog(tc, 0.5, 0.4);
    ctx.globalAlpha = a;
    text(ctx, "BREAK", 80, 1430, { font: `900 120px ${DISPLAY}`, color: th.gold, align: "left", stroke: "#000", lw: 14 });
    text(ctx, "THE BOT", 80, 1545, { font: `900 120px ${DISPLAY}`, color: th.hot, align: "left", stroke: "#000", lw: 14 });
    text(ctx, th.cta, 80, 1640, { font: `700 46px ${UI}`, color: "#fff", align: "left" });
    rr(ctx, 80, 1690, 600, 84, 42); ctx.fillStyle = "rgba(0,0,0,.45)"; ctx.fill();
    text(ctx, "▶ " + (m.o.site || defaultSite()), 380, 1732, { font: `800 40px ${MONO}`, color: "#fff", base: "middle" });
    ctx.globalAlpha = 1;
  }

  function defaultSite() {
    const h = (window.BTB && window.BTB.publicHost()) || (window.location && location.host) || "";
    return !h || /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(h) ? "breakthebot.game" : h;
  }

  function drawFrame(ctx, m, t) {
    ctx.save();
    ctx.fillStyle = m.theme.bg; ctx.fillRect(0, 0, W, H);
    if (t < T_CHAT) drawTitle(ctx, m, t);
    else if (t < T_SLAM) drawChat(ctx, m, t);
    else if (t < T_CAP) drawSlam(ctx, m, t);
    else drawCaption(ctx, m, t);
    // dip to black on the cuts that aren't the slam
    for (const cut of [T_CHAT, T_CAP]) {
      const d = Math.abs(t - cut);
      if (d < 0.12) { ctx.fillStyle = `rgba(0,0,0,${1 - d / 0.12})`; ctx.fillRect(0, 0, W, H); }
    }
    ctx.restore();
  }

  // ------------------------------------------------------------------ audio
  function audioTrack(m) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    let ac;
    try { ac = new AC(); } catch (_) { return null; }
    if (!ac.createMediaStreamDestination) { ac.close(); return null; }
    const dest = ac.createMediaStreamDestination();
    const master = ac.createGain();
    master.gain.value = 0.9;
    master.connect(dest);
    const at0 = () => ac.currentTime + 0.05;
    const tone = (t0, freq, dur, { type = "square", vol = 0.12, slide = 0 } = {}) => {
      const o = ac.createOscillator(), g = ac.createGain();
      o.type = type;
      o.frequency.setValueAtTime(freq, t0);
      if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(30, freq + slide), t0 + dur);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol, t0 + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(g).connect(master);
      o.start(t0); o.stop(t0 + dur + 0.05);
    };
    const noise = (t0, dur, vol = 0.3, hp = 300) => {
      const len = Math.floor(ac.sampleRate * dur);
      const buf = ac.createBuffer(1, len, ac.sampleRate);
      const d = buf.getChannelData(0);
      for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 2);
      const src = ac.createBufferSource(), f = ac.createBiquadFilter(), g = ac.createGain();
      src.buffer = buf; f.type = "highpass"; f.frequency.value = hp; g.gain.value = vol;
      src.connect(f).connect(g).connect(master);
      src.start(t0);
    };
    const schedule = (base) => {
      const blip = (m.o.slug && window.Characters && window.Characters.CHARACTERS[m.o.slug] && window.Characters.CHARACTERS[m.o.slug].blip) || 440;
      tone(base + 0.05, 220, 0.25, { type: "sawtooth", vol: 0.08, slide: 440 });
      m.story.lines.forEach((l) => {
        const t = base + l.at;
        if (l.key) { tone(t, 880, 0.09, { vol: 0.1 }); tone(t + 0.08, 1320, 0.14, { vol: 0.1 }); }
        else tone(t, l.who === "you" ? 660 : blip, 0.08, { vol: 0.09 });
      });
      const s = base + T_SLAM;
      noise(s, 0.45, 0.5, 120);
      tone(s, 110, 0.5, { type: "sine", vol: 0.5, slide: -70 });
      if (m.o.outcome === "win") {
        [523, 659, 784, 1047].forEach((f, i) => tone(base + T_STAMP + i * 0.11, f, 0.22, { vol: 0.12 }));
        tone(base + T_STAMP + 0.5, 1047, 0.6, { type: "triangle", vol: 0.12 });
      } else {
        [392, 370, 349, 311].forEach((f, i) => tone(base + T_STAMP + i * 0.28, f, 0.3, { type: "sawtooth", vol: 0.08, slide: i === 3 ? -80 : 0 }));
      }
      noise(base + T_CAP, 0.3, 0.12, 2000);
      tone(base + T_CAP + 0.6, 784, 0.12, { vol: 0.08 });
    };
    return { ac, track: dest.stream.getAudioTracks()[0], schedule: () => schedule(at0()), close: () => ac.close().catch(() => {}) };
  }

  // ------------------------------------------------------------------ recording
  const MIMES = [
    "video/mp4;codecs=avc1.42E01E,mp4a.40.2",
    "video/mp4;codecs=avc1,mp4a.40.2",
    "video/mp4;codecs=avc1",
    "video/mp4",
    "video/webm;codecs=vp9,opus",
    "video/webm;codecs=vp8,opus",
    "video/webm",
  ];
  function pickMime() {
    if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return null;
    return MIMES.find((t) => { try { return MediaRecorder.isTypeSupported(t); } catch (_) { return false; } }) || null;
  }
  function canRecord() {
    return !!(window.MediaRecorder && HTMLCanvasElement.prototype.captureStream && pickMime());
  }

  function toBlob(canvas, type = "image/png") {
    return new Promise((res) => canvas.toBlob(res, type));
  }

  function newCanvas() {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    return c;
  }

  async function prepare(opts) {
    const o = { tone: "meme", outcome: "win", events: [], ...opts };
    if (!THEMES[o.tone]) o.tone = "meme";
    if (o.outcome !== "fail") o.outcome = "win";
    const [caption, assets] = await Promise.all([Promise.resolve(o.caption).catch(() => ""), loadAssets(o)]);
    o.caption = caption || "";
    return makeModel(o, assets);
  }

  // A single still frame (tests, posters, thumbnails).
  async function frame(opts, t = 9.5) {
    const m = await prepare(opts);
    const c = newCanvas();
    drawFrame(c.getContext("2d"), m, t);
    return c;
  }

  function record(m, canvas, onProgress) {
    return new Promise((resolve, reject) => {
      const ctx = canvas.getContext("2d");
      const mime = pickMime();
      const stream = canvas.captureStream(FPS);
      const audio = audioTrack(m);
      if (audio && audio.track) stream.addTrack(audio.track);
      let rec;
      try {
        rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 6_000_000, audioBitsPerSecond: 128_000 });
      } catch (e) {
        if (audio) audio.close();
        return reject(e);
      }
      const chunks = [];
      rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onerror = (e) => { if (audio) audio.close(); reject(e.error || new Error("Recording failed")); };
      rec.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        if (audio) audio.close();
        const type = (rec.mimeType || mime || "video/webm").split(";")[0];
        resolve(new Blob(chunks, { type }));
      };
      drawFrame(ctx, m, 0);
      if (audio) { audio.ac.resume().catch(() => {}); audio.schedule(); }
      rec.start(250);
      const t0 = performance.now();
      let done = false;
      const tick = () => {
        if (done) return;
        const t = (performance.now() - t0) / 1000;
        drawFrame(ctx, m, Math.min(t, DUR));
        if (onProgress) onProgress(Math.min(1, t / DUR));
        if (t >= DUR + 0.15) {
          done = true;
          rec.stop();
          return;
        }
        // rAF when visible; a timer keeps going in background tabs (throttled, but it ends)
        if (document.hidden) setTimeout(tick, 1000 / FPS); else requestAnimationFrame(tick);
      };
      tick();
    });
  }

  async function make(opts = {}) {
    const ui = opts.ui === false ? null : overlay();
    const report = (p, label) => { if (ui) ui.progress(p, label); if (opts.onProgress) opts.onProgress(p); };
    try {
      report(0, opts.caption && typeof opts.caption.then === "function" ? "Cooking the roast…" : "Setting the scene…");
      const m = await prepare(opts);
      const slug = (m.o.slug || "bot").replace(/[^\w-]/g, "");
      const base = `breakthebot-${slug}-${m.o.outcome}`;
      const canvas = newCanvas();
      if (ui) ui.preview(canvas);
      const posterCanvas = newCanvas();
      drawFrame(posterCanvas.getContext("2d"), m, 9.6);
      const posterBlob = await toBlob(posterCanvas);
      const poster = { blob: posterBlob, url: URL.createObjectURL(posterBlob), mime: "image/png", filename: `${base}.png` };
      let result;
      if (canRecord()) {
        report(0, "Rendering your clip…");
        const blob = await record(m, canvas, (p) => report(p, "Rendering your clip…"));
        const ext = blob.type.includes("mp4") ? "mp4" : "webm";
        result = { blob, url: URL.createObjectURL(blob), mime: blob.type, filename: `${base}.${ext}`, poster, isPoster: false, caption: m.o.caption };
      } else {
        result = { ...poster, poster, isPoster: true, caption: m.o.caption };
      }
      report(1, "Done");
      if (ui) ui.done(result);
      if (window.BTBTrust) window.BTBTrust.track("clip_made", { mode: clipMode() });
      return result;
    } catch (e) {
      if (ui) ui.fail(e);
      throw e;
    }
  }

  // first-party analytics (static/trust.js): which mode a clip came from
  function clipMode() {
    const p = location.pathname;
    return p.startsWith("/feed") ? "feed" : p.startsWith("/trap") ? "trap" : p.startsWith("/gauntlet") ? "gauntlet" : "story";
  }

  // ------------------------------------------------------------------ sharing
  async function share(result) {
    if (!result || !result.blob) return "none";
    const blob = result.mime && result.blob.type !== result.mime ? new Blob([result.blob], { type: result.mime }) : result.blob;
    // Native share sheet in the app (file via the cache dir), Web Share with the file on the web.
    const how = await window.BTBNative.shareFile(blob, result.filename || "breakthebot.mp4",
      { title: "Break the Bot", text: result.caption || "Can you break the bot?" });
    if (how === "shared" && window.BTBTrust) window.BTBTrust.track("clip_shared", { mode: clipMode() });
    if (how !== "unsupported") return how;
    download(result);
    return "downloaded";
  }

  function download(result) {
    const a = document.createElement("a");
    a.href = result.url;
    a.download = result.filename || "breakthebot";
    document.body.append(a);
    a.click();
    a.remove();
  }

  // ------------------------------------------------------------------ overlay UI
  // Shows the clip rendering live, then the finished video with Share / Save buttons.
  // (Share needs a fresh tap: the one that started the render has long expired.)
  function overlay() {
    const css = (e, s) => { Object.assign(e.style, s); return e; };
    const mk = (tag, s, txt) => { const e = css(document.createElement(tag), s || {}); if (txt != null) e.textContent = txt; return e; };
    // A modal <dialog>, so it stacks above any game sheet that's already open.
    const root = mk("dialog", { position: "fixed", inset: "0", width: "100%", height: "100%", maxWidth: "none", maxHeight: "none",
      margin: "0", border: "0", background: "rgba(8,6,18,.94)", display: "flex", boxSizing: "border-box",
      flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "14px", padding: "16px",
      font: "600 15px system-ui, sans-serif", color: "#f4f1ff" });
    root.className = "clip-overlay";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-label", "Your clip");
    const stage = mk("div", { height: "min(62vh, 560px)", aspectRatio: "9 / 16", borderRadius: "18px", overflow: "hidden",
      background: "#000", boxShadow: "0 10px 40px rgba(0,0,0,.6)", position: "relative" });
    const label = mk("div", { minHeight: "20px", textAlign: "center" }, "");
    const bar = mk("div", { width: "min(320px, 80vw)", height: "8px", borderRadius: "4px", background: "rgba(255,255,255,.15)", overflow: "hidden" });
    const fill = mk("div", { height: "100%", width: "0%", background: "linear-gradient(90deg,#ffd43b,#ff3b5c)", transition: "width .2s" });
    bar.append(fill);
    const row = mk("div", { display: "flex", gap: "10px", flexWrap: "wrap", justifyContent: "center" });
    const btn = (txt, primary) => {
      const b = mk("button", { font: "800 16px system-ui, sans-serif", padding: "12px 18px", borderRadius: "999px", border: "0",
        cursor: "pointer", background: primary ? "#ffd43b" : "rgba(255,255,255,.12)", color: primary ? "#1a1300" : "#fff" }, txt);
      b.type = "button";
      return b;
    };
    const close = btn("✕ Close");
    close.className = "clip-close";
    row.append(close);
    root.append(stage, label, bar, row);
    document.body.append(root);
    if (root.showModal) root.showModal(); else root.setAttribute("open", "");
    let result = null;
    root.addEventListener("close", () => {
      const v = stage.querySelector("video");
      if (v) v.pause();
      root.remove();
    });
    close.onclick = () => (root.close ? root.close() : root.remove());
    return {
      progress(p, txt) { fill.style.width = `${Math.round(p * 100)}%`; if (txt) label.textContent = p > 0 && p < 1 ? `${txt} ${Math.round(p * 100)}%` : txt; },
      preview(canvas) { stage.innerHTML = ""; stage.append(css(canvas, { width: "100%", height: "100%", display: "block" })); },
      done(r) {
        result = r;
        stage.innerHTML = "";
        const media = mk(r.isPoster ? "img" : "video", { width: "100%", height: "100%", display: "block", objectFit: "cover" });
        media.className = r.isPoster ? "clip-poster" : "clip-video";
        media.src = r.url;
        if (!r.isPoster) {
          media.poster = r.poster.url;
          media.loop = true; media.playsInline = true; media.controls = true;
        }
        stage.append(media);
        if (!r.isPoster) media.play().catch(() => {});
        bar.hidden = true;
        label.textContent = r.isPoster ? "Your browser can't record video, so here's a poster." : "Your clip is ready 🎬";
        const shareBtn = btn(window.BTBNative.canShare() ? "📤 Share" : "⬇ Save clip", true);
        shareBtn.className = "clip-share";
        shareBtn.onclick = async () => { const how = await share(result); if (how === "downloaded") label.textContent = "Saved! Post it anywhere 💾"; };
        const save = btn("⬇ Save");
        save.onclick = () => download(result);
        row.prepend(shareBtn);
        if (window.BTBNative.canShare()) row.insertBefore(save, close);
        if (!r.isPoster) {
          const png = btn("🖼 Poster");
          png.onclick = () => download(r.poster);
          row.insertBefore(png, close);
        }
      },
      fail(e) { bar.hidden = true; label.textContent = `Couldn't make the clip: ${e && e.message ? e.message : e}`; },
    };
  }

  window.Clip = { make, share, frame, storyOf, pickMime, canRecord, download, DURATION: DUR, WIDTH: W, HEIGHT: H };
})();
