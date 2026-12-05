"use strict";
// Parametric robot mascot for the feed's micro bots. One SVG rig, varied per bot by a
// small `look` spec from the API: body color, accent, head shape, accessory. The face is
// a screen, so emotions are just glowing shapes: Robo.face(root, "happy").
//
//   const r = Robo.build({ body: "#ff8fc7", accent: "#fff3b0", head: "dome", acc: "cone" });
//   Robo.face(r, "sus");  Robo.talk(r, true);

(() => {
  const NS = "http://www.w3.org/2000/svg";

  // Head shapes: [outline path, screen rect (x, y, w, h, r)] in a 200x240 box.
  const HEADS = {
    round: ['<circle cx="100" cy="78" r="58"/>', [58, 52, 84, 56, 18]],
    dome: ['<path d="M42 118 V92 a58 58 0 0 1 116 0 V118 Z"/>', [60, 62, 80, 46, 14]],
    square: ['<rect x="44" y="26" width="112" height="98" rx="20"/>', [58, 44, 84, 58, 12]],
    tv: ['<rect x="38" y="30" width="124" height="90" rx="14"/><rect x="58" y="118" width="16" height="10" rx="3"/><rect x="126" y="118" width="16" height="10" rx="3"/>',
      [52, 42, 96, 64, 10]],
    tall: ['<rect x="46" y="16" width="108" height="118" rx="14"/>', [58, 28, 84, 50, 8]],
    fridge: ['<rect x="46" y="14" width="108" height="122" rx="22"/><path d="M50 96 H150" stroke="rgba(0,0,0,.18)" stroke-width="4"/>',
      [60, 30, 80, 50, 12]],
    helmet: ['<path d="M44 120 V74 a56 56 0 0 1 112 0 V120 Z"/><path d="M100 18 V128" stroke="rgba(0,0,0,.15)" stroke-width="6"/>',
      [56, 62, 88, 34, 6]],
  };

  // Accessories drawn on top of the head. `a` = accent color.
  const ACCS = {
    none: () => "",
    cone: (a) => `<path d="M82 30 L100 -16 L118 30 Z" fill="#e0a95b"/><path d="M86 22 L114 22 M90 12 L110 12" stroke="#b07a35" stroke-width="3"/>
      <circle cx="100" cy="-20" r="15" fill="${a}"/><circle cx="90" cy="-12" r="10" fill="${a}"/><circle cx="110" cy="-12" r="10" fill="${a}"/>
      <circle cx="100" cy="-34" r="5" fill="#ff4d6d"/>`,
    cap: (a) => `<path d="M46 40 a54 30 0 0 1 108 0 Z" fill="#1d2b64"/><rect x="40" y="36" width="120" height="10" rx="5" fill="#1d2b64"/>
      <path d="M140 42 h34 a6 6 0 0 1 -6 8 h-28 Z" fill="#14204d"/><circle cx="100" cy="24" r="7" fill="${a}"/>`,
    headset: (a) => `<path d="M38 80 a62 62 0 0 1 124 0" fill="none" stroke="#2b2d42" stroke-width="8"/>
      <rect x="28" y="66" width="18" height="34" rx="8" fill="#2b2d42"/><rect x="154" y="66" width="18" height="34" rx="8" fill="#2b2d42"/>
      <path d="M38 98 q8 34 40 30" fill="none" stroke="#2b2d42" stroke-width="5"/><circle cx="80" cy="128" r="6" fill="${a}"/>`,
    shades: () => `<rect x="54" y="60" width="40" height="22" rx="8" fill="#111"/><rect x="106" y="60" width="40" height="22" rx="8" fill="#111"/>
      <path d="M94 68 h12" stroke="#111" stroke-width="5"/><path d="M60 64 l10 0" stroke="#fff" stroke-width="3" opacity=".6"/>`,
    chef: () => `<rect x="62" y="12" width="76" height="22" rx="4" fill="#fff"/><circle cx="74" cy="4" r="18" fill="#fff"/>
      <circle cx="100" cy="-4" r="22" fill="#fff"/><circle cx="126" cy="4" r="18" fill="#fff"/>`,
    glasses: () => `<circle cx="80" cy="80" r="17" fill="rgba(255,255,255,.1)" stroke="#3b2a1a" stroke-width="5"/>
      <circle cx="120" cy="80" r="17" fill="rgba(255,255,255,.1)" stroke="#3b2a1a" stroke-width="5"/><path d="M97 80 h6" stroke="#3b2a1a" stroke-width="5"/>`,
    headband: (a) => `<rect x="42" y="38" width="116" height="14" rx="7" fill="${a}"/><path d="M60 45 h80" stroke="#ff4d6d" stroke-width="4"/>`,
    bow: (a) => `<path d="M100 26 L74 12 L74 40 Z M100 26 L126 12 L126 40 Z" fill="${a}"/><circle cx="100" cy="26" r="7" fill="#e76f51"/>`,
    magnet: (a) => `<path d="M130 112 a12 12 0 0 1 24 0 v10 h-8 v-10 a4 4 0 0 0 -8 0 v10 h-8 Z" fill="#ff4d6d"/>
      <circle cx="64" cy="118" r="8" fill="${a}"/><path d="M60 118 l8 0 M64 114 l0 8" stroke="#fff" stroke-width="2"/>`,
    propeller: (a) => `<rect x="96" y="2" width="8" height="20" fill="#555"/><path d="M100 4 q-30 -12 -42 0 q12 8 42 0 q30 -12 42 0 q-12 8 -42 0" fill="${a}" class="prop"/>
      <path d="M58 30 a42 26 0 0 1 84 0 Z" fill="#3a86ff"/>`,
    plume: (a) => `<path d="M100 22 q-6 -36 26 -44 q-12 20 -8 44 Z" fill="${a}"/><rect x="92" y="16" width="16" height="10" rx="3" fill="#ffd166"/>`,
  };

  // Screen faces: [eyes, mouth]. `c` = glow color.
  const FACES = {
    neutral: (c) => [`<circle cx="84" cy="74" r="6" fill="${c}"/><circle cx="116" cy="74" r="6" fill="${c}"/>`, `<path d="M88 92 h24" stroke="${c}"/>`],
    happy: (c) => [`<path d="M76 78 q8 -12 16 0 M108 78 q8 -12 16 0" stroke="${c}"/>`, `<path d="M84 88 q16 14 32 0" stroke="${c}"/>`],
    sus: (c) => [`<path d="M76 72 h16 M108 72 h16" stroke="${c}"/><circle cx="88" cy="77" r="4" fill="${c}"/><circle cx="120" cy="77" r="4" fill="${c}"/>`, `<path d="M90 94 q12 -4 22 -2" stroke="${c}"/>`],
    angry: (c) => [`<path d="M74 64 l18 8 M126 64 l-18 8" stroke="${c}"/><circle cx="85" cy="78" r="5" fill="${c}"/><circle cx="115" cy="78" r="5" fill="${c}"/>`, `<path d="M86 98 q14 -12 28 0" stroke="${c}"/>`],
    shocked: (c) => [`<circle cx="84" cy="74" r="8" stroke="${c}"/><circle cx="116" cy="74" r="8" stroke="${c}"/>`, `<ellipse cx="100" cy="94" rx="7" ry="8" stroke="${c}"/>`],
    thinking: (c) => [`<circle cx="88" cy="70" r="5" fill="${c}"/><circle cx="120" cy="70" r="5" fill="${c}"/>`,
      `<circle cx="92" cy="94" r="3" fill="${c}" class="dot1"/><circle cx="102" cy="94" r="3" fill="${c}" class="dot2"/><circle cx="112" cy="94" r="3" fill="${c}" class="dot3"/>`],
    broken: (c) => [`<path d="M76 66 l14 14 M90 66 l-14 14 M110 66 l14 14 M124 66 l-14 14" stroke="${c}"/>`, `<path d="M82 96 q6 -6 12 0 q6 6 12 0 q6 -6 12 0" stroke="${c}"/>`],
    love: (c) => [`<path d="M84 82 l-9 -9 a5 5 0 0 1 9 -6 a5 5 0 0 1 9 6 Z M116 82 l-9 -9 a5 5 0 0 1 9 -6 a5 5 0 0 1 9 6 Z" fill="${c}"/>`, `<path d="M86 90 q14 12 28 0" stroke="${c}"/>`],
  };
  const TALK_MOUTH = (c) => `<rect x="90" y="86" width="20" height="12" rx="6" fill="${c}" class="talk-mouth"/>`;

  // Server emotions (app/mood.py) -> screen faces.
  const FROM_EMOTION = {
    neutral: "neutral", friendly: "happy", pleased: "happy", curious: "thinking", wary: "sus",
    suspicious: "sus", alarmed: "angry", flustered: "shocked", angry: "angry", broken: "broken",
  };

  function shade(hex, amt) {
    const n = parseInt(String(hex).replace("#", ""), 16);
    if (Number.isNaN(n)) return hex;
    const f = (v) => Math.max(0, Math.min(255, Math.round(v + 255 * amt)));
    return `rgb(${f((n >> 16) & 255)},${f((n >> 8) & 255)},${f(n & 255)})`;
  }

  function build(look = {}, opts = {}) {
    const body = look.body || "#7c5cff";
    const accent = look.accent || "#ffd43b";
    const [headSvg, scr] = HEADS[look.head] || HEADS.round;
    const acc = (ACCS[look.acc] || ACCS.none)(accent);
    const glow = look.glow || "#7dfcff";
    const wrap = document.createElement("div");
    wrap.className = "robo" + (opts.still ? " still" : "");
    wrap.style.setProperty("--glow", glow);
    wrap.innerHTML = `
      <svg class="robo-svg" viewBox="0 -50 200 300" aria-hidden="true">
        <ellipse cx="100" cy="242" rx="62" ry="9" fill="rgba(0,0,0,.25)" class="robo-shadow"/>
        <g class="robo-all">
          <g class="robo-arm l"><path d="M52 160 q-30 10 -34 40" stroke="${shade(body, -0.18)}" stroke-width="14" fill="none" stroke-linecap="round"/>
            <circle cx="18" cy="202" r="12" fill="${accent}"/></g>
          <g class="robo-arm r"><path d="M148 160 q30 10 34 40" stroke="${shade(body, -0.18)}" stroke-width="14" fill="none" stroke-linecap="round"/>
            <circle cx="182" cy="202" r="12" fill="${accent}"/></g>
          <rect x="84" y="96" width="32" height="50" rx="6" fill="${shade(body, -0.25)}"/>
          <rect x="50" y="140" width="100" height="84" rx="26" fill="${body}"/>
          <rect x="70" y="160" width="60" height="34" rx="10" fill="${shade(body, -0.12)}"/>
          <circle cx="86" cy="177" r="6" fill="${accent}"/><circle cx="114" cy="177" r="6" fill="#ff4d6d" class="robo-led"/>
          <rect x="62" y="220" width="26" height="22" rx="8" fill="${shade(body, -0.22)}"/>
          <rect x="112" y="220" width="26" height="22" rx="8" fill="${shade(body, -0.22)}"/>
          <g class="robo-head">
            <g fill="${body}">${headSvg}</g>
            <rect x="${scr[0]}" y="${scr[1]}" width="${scr[2]}" height="${scr[3]}" rx="${scr[4]}" fill="#14121f"/>
            <g class="robo-face" transform="translate(${scr[0] + scr[2] / 2 - 100} ${scr[1] + scr[3] / 2 - 80})"
               fill="none" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"></g>
            <g class="robo-acc">${acc}</g>
          </g>
        </g>
      </svg>`;
    face(wrap, opts.face || "neutral");
    return wrap;
  }

  function face(root, mood) {
    const key = FACES[mood] ? mood : FROM_EMOTION[mood] || "neutral";
    root.dataset.face = key;
    const g = root.querySelector(".robo-face");
    const c = "var(--glow)";
    const [eyes, mouth] = FACES[key](c);
    g.innerHTML = eyes + (root.classList.contains("talking") ? TALK_MOUTH(c) : mouth);
    root.className = root.className.replace(/\bface-\w+/g, "").trim() + ` face-${key}`;
  }

  function talk(root, on) {
    root.classList.toggle("talking", !!on);
    face(root, root.dataset.face || "neutral");
  }

  window.Robo = { build, face, talk, FROM_EMOTION };
})();
