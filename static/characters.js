"use strict";
// Layered SVG character puppets. Each character shares one face rig (brows, eyes,
// lids, mouth, extras) and adds its own hair, outfit and gadget. Emotions swap
// shapes; CSS on the root class does the motion (blink, bob, shake, hop).

const EMOTIONS = ["neutral", "friendly", "curious", "wary", "suspicious", "alarmed", "flustered", "pleased", "broken", "angry", "thinking"];

// Left-side shapes; the right side is mirrored around x=200.
const BROWS = {
  neutral: "M145 142 Q165 134 185 140",
  friendly: "M145 136 Q165 126 185 134",
  pleased: "M145 134 Q165 124 185 132",
  curious: "M145 130 Q165 118 185 128",
  wary: "M147 146 L185 144",
  suspicious: "M145 138 L185 148",
  alarmed: "M145 126 Q165 112 185 124",
  flustered: "M145 147 L185 135",
  broken: "M145 148 L185 132",
  angry: "M143 132 L188 153",
  thinking: "M145 138 Q165 128 185 136",
};
const BROWS_R = { curious: "M145 142 Q165 136 185 142" }; // asymmetric: one brow up

const LIDS = {
  wary: "M143 156 L187 156 L187 171 L143 169 Z",
  suspicious: "M143 156 L187 156 L187 183 L143 175 Z",
  angry: "M143 156 L187 156 L187 186 L143 167 Z",
  thinking: "M143 156 L187 156 L187 166 L143 166 Z",
};

// Just the lower edge of each lid, drawn as a line.
const LID_LINES = {
  wary: "M143 169 L187 171",
  suspicious: "M143 175 L187 183",
  angry: "M143 167 L187 186",
  thinking: "M143 166 L187 166",
};

const MOUTHS = {
  neutral: ["M182 236 Q200 243 218 236", "line"],
  friendly: ["M178 230 Q200 254 222 230", "line"],
  pleased: ["M176 228 Q200 262 224 228 Z", "fill"],
  curious: ["M197 232 a8 9 0 1 0 0.1 0 Z", "fill"],
  wary: ["M185 239 L215 236", "line"],
  suspicious: ["M184 241 Q206 238 221 229", "line"],
  alarmed: ["M188 236 a12 15 0 1 0 0.1 0 Z", "fill"],
  flustered: ["M180 239 Q188 232 196 239 Q204 246 212 239 Q220 232 226 239", "line"],
  broken: ["M180 238 Q200 218 220 238 Q200 256 180 238 Z", "fill"],
  angry: ["M180 245 Q200 228 220 245", "line"],
  thinking: ["M188 238 Q200 236 212 240", "line"],
};
const TALK = "M184 232 Q200 230 216 232 Q214 252 200 253 Q186 252 184 232 Z";

const CHARACTERS = {
  helpdesk: {
    name: "Dex", skin: "#f2c48d", skinShade: "#dba574", iris: "#3b6fd8", blip: 330,
    back: `<path d="M150 300 C150 270 250 270 250 300 L262 330 L138 330 Z" fill="#2f4fbf"/>`,
    body: `
      <path d="M52 470 C52 370 105 318 200 312 C295 318 348 370 348 470 Z" fill="#3b5bdb"/>
      <path d="M150 316 C165 345 235 345 250 316" fill="none" stroke="#2f4fbf" stroke-width="14" stroke-linecap="round"/>
      <path d="M178 336 L170 400 M222 336 L230 400" stroke="#e9ecef" stroke-width="5" stroke-linecap="round"/>
      <circle cx="170" cy="404" r="6" fill="#e9ecef"/><circle cx="230" cy="404" r="6" fill="#e9ecef"/>
      <rect x="255" y="380" width="58" height="30" rx="6" fill="#ffd43b" transform="rotate(-8 284 395)"/>
      <text x="284" y="401" font-size="15" font-weight="800" text-anchor="middle" fill="#1c2a5e" transform="rotate(-8 284 395)" font-family="system-ui">IT</text>`,
    hairBack: `<path d="M104 175 C92 92 140 52 200 52 C266 52 312 95 297 175 C288 128 258 108 200 110 C142 108 114 128 104 175 Z" fill="#2b2b33"/>`,
    hairFront: `<path d="M106 146 L122 84 L146 118 L164 68 L190 112 L212 60 L230 112 L256 74 L264 120 L292 94 L295 150 C272 120 242 110 200 112 C158 110 128 120 106 146 Z" fill="#2b2b33"/>`,
    gadget: `
      <circle cx="165" cy="180" r="27" fill="rgba(255,255,255,.12)" stroke="#1d1d24" stroke-width="5"/>
      <circle cx="235" cy="180" r="27" fill="rgba(255,255,255,.12)" stroke="#1d1d24" stroke-width="5"/>
      <path d="M192 178 Q200 172 208 178" stroke="#1d1d24" stroke-width="5" fill="none"/>
      <path d="M98 178 C96 50 304 50 302 178" fill="none" stroke="#212529" stroke-width="11" stroke-linecap="round"/>
      <rect x="84" y="152" width="30" height="58" rx="13" fill="#343a40"/>
      <rect x="286" y="152" width="30" height="58" rx="13" fill="#343a40"/>
      <path d="M104 204 C108 250 146 262 172 258" fill="none" stroke="#343a40" stroke-width="6" stroke-linecap="round"/>
      <circle cx="176" cy="258" r="8" fill="#212529"/>
      <circle class="led" cx="99" cy="168" r="6"/>`,
  },
  shop: {
    name: "Penny", skin: "#ffdcb5", skinShade: "#f0bf92", iris: "#2f9e44", blip: 520,
    back: `<path d="M262 84 C352 60 372 170 334 262 C328 200 304 150 268 128 Z" fill="#ff7b54"/>
           <circle cx="268" cy="96" r="13" fill="#ffd43b"/>`,
    body: `
      <path d="M52 470 C52 370 105 318 200 312 C295 318 348 370 348 470 Z" fill="#f06595"/>
      <path d="M118 360 C140 340 260 340 282 360 L290 470 L110 470 Z" fill="#7950f2"/>
      <path d="M170 314 L200 340 L230 314" fill="none" stroke="#fff" stroke-width="8" stroke-linejoin="round"/>
      <rect x="220" y="372" width="78" height="30" rx="7" fill="#fff"/>
      <text x="259" y="393" font-size="15" font-weight="800" text-anchor="middle" fill="#7950f2" font-family="system-ui">PENNY</text>
      <circle cx="140" cy="388" r="10" fill="#ffd43b"/><text x="140" y="393" font-size="12" text-anchor="middle" fill="#7950f2" font-weight="900" font-family="system-ui">★</text>`,
    hairBack: `<path d="M106 200 C94 100 144 60 202 60 C266 62 310 104 298 200 C290 150 260 120 200 120 C140 120 112 150 106 200 Z" fill="#ff7b54"/>`,
    hairFront: `<path d="M108 168 C100 98 150 66 205 66 C262 68 302 102 293 168 C280 130 255 120 236 124 C222 106 202 130 176 118 C150 128 122 138 108 168 Z" fill="#ff7b54"/>`,
    gadget: `
      <path d="M98 122 C116 74 284 74 302 122 L302 136 C266 112 134 112 98 136 Z" fill="#7950f2"/>
      <ellipse cx="200" cy="134" rx="122" ry="15" fill="#5f3dc4"/>
      <text x="200" y="112" font-size="20" font-weight="900" text-anchor="middle" fill="#fff" font-family="system-ui">GG</text>
      <circle class="led" cx="246" cy="104" r="6"/>
      <circle cx="108" cy="214" r="7" fill="#ffd43b"/><circle cx="292" cy="214" r="7" fill="#ffd43b"/>`,
  },
  email: {
    name: "Mira", skin: "#c98b5b", skinShade: "#ad7246", iris: "#6f42c1", blip: 250,
    back: `<path d="M96 196 C84 92 146 58 204 58 C272 60 320 98 306 204 C306 246 298 270 286 280 L120 280 C104 262 98 232 96 196 Z" fill="#1b1b2f"/>`,
    body: `
      <path d="M52 470 C52 370 105 318 200 312 C295 318 348 370 348 470 Z" fill="#343a40"/>
      <path d="M166 314 L200 392 L234 314 Z" fill="#f8f9fa"/>
      <path d="M150 318 L200 410 L176 470 L120 470 C120 400 132 350 150 318 Z" fill="#2b3035"/>
      <path d="M250 318 L200 410 L224 470 L280 470 C280 400 268 350 250 318 Z" fill="#2b3035"/>
      <circle cx="200" cy="352" r="5" fill="#c9a227"/>
      <rect x="252" y="384" width="34" height="5" rx="2" fill="#c9a227"/>`,
    hairBack: "",
    hairFront: `<path d="M104 176 C96 92 146 60 204 60 C270 62 312 100 300 186 C290 136 256 112 205 114 C150 114 118 140 104 176 Z" fill="#1b1b2f"/>
                <path d="M110 178 C114 100 176 70 250 92 C292 106 306 150 300 196 C288 140 250 112 204 118 C170 122 140 148 128 196 C122 186 114 182 110 178 Z" fill="#1b1b2f"/>
                <path d="M128 196 C134 230 128 262 118 280 L104 280 C98 250 100 214 110 178 Z" fill="#1b1b2f"/>`,
    gadget: `
      <rect x="287" y="172" width="16" height="30" rx="8" fill="#e9ecef"/>
      <circle class="led" cx="295" cy="180" r="5"/>
      <circle cx="108" cy="208" r="6" fill="#f8f9fa"/>`,
  },
  bank: {
    name: "Otto", skin: "#efc6a4", skinShade: "#d6a682", iris: "#4f7a5a", blip: 200,
    back: "",
    body: `
      <path d="M52 470 C52 370 105 318 200 312 C295 318 348 370 348 470 Z" fill="#1f4d3f"/>
      <path d="M162 314 L200 404 L238 314 Z" fill="#f8f9fa"/>
      <path d="M146 334 L200 418 L254 334 L266 470 L134 470 Z" fill="#7a2434"/>
      <path d="M150 318 L200 418 L170 470 L112 470 C112 400 128 350 150 318 Z" fill="#183f33"/>
      <path d="M250 318 L200 418 L230 470 L288 470 C288 400 272 350 250 318 Z" fill="#183f33"/>
      <circle cx="200" cy="432" r="5" fill="#d4b25a"/><circle cx="200" cy="456" r="5" fill="#d4b25a"/>
      <path d="M172 442 Q196 462 226 440" fill="none" stroke="#d4b25a" stroke-width="4" stroke-linecap="round"/>
      <path d="M200 326 L172 312 L172 340 Z M200 326 L228 312 L228 340 Z" fill="#8b1e2d"/>
      <circle cx="200" cy="326" r="7" fill="#6b1522"/>
      <rect x="254" y="378" width="52" height="24" rx="5" fill="#f2d27a" transform="rotate(-6 280 390)"/>
      <text x="280" y="395" font-size="13" font-weight="800" text-anchor="middle" fill="#123329" transform="rotate(-6 280 390)" font-family="system-ui">OTTO</text>`,
    hairBack: `<path d="M102 182 C92 96 144 58 202 58 C266 58 310 98 298 182 C290 134 260 112 200 114 C140 112 110 134 102 182 Z" fill="#a9aeb5"/>`,
    hairFront: `<path d="M104 160 C98 94 148 62 206 62 C266 64 306 100 298 162 C288 128 262 112 230 112 C198 112 168 104 146 92 C128 108 112 130 104 160 Z" fill="#c3c7cd"/>
                <path d="M146 92 C170 104 200 108 232 108" fill="none" stroke="#9097a0" stroke-width="4" stroke-linecap="round"/>`,
    gadget: `
      <path d="M98 122 C132 92 268 92 302 122 L318 138 C268 114 132 114 82 138 Z" fill="rgba(46,170,115,.78)" stroke="#1f6e4c" stroke-width="3" stroke-linejoin="round"/>
      <path d="M98 122 C130 104 270 104 302 122" fill="none" stroke="#174a3a" stroke-width="5"/>
      <rect x="186" y="96" width="28" height="16" rx="5" fill="#123329"/>
      <circle class="led" cx="200" cy="104" r="5"/>
      <circle cx="235" cy="180" r="25" fill="rgba(255,255,255,.14)" stroke="#d4b25a" stroke-width="5"/>
      <path d="M258 192 C272 226 270 262 290 292" fill="none" stroke="#d4b25a" stroke-width="2.5" stroke-dasharray="4 3"/>
      <path d="M168 224 Q184 210 200 219 Q216 210 232 224 Q216 231 200 225 Q184 231 168 224 Z" fill="#a9aeb5"/>`,
  },
  museum: {
    name: "Cleo", skin: "#9a6240", skinShade: "#7d4b2e", iris: "#5a3418", blip: 420,
    back: `<g fill="#2a1830">
      <circle cx="112" cy="130" r="52"/><circle cx="288" cy="130" r="52"/><circle cx="150" cy="78" r="56"/>
      <circle cx="250" cy="78" r="56"/><circle cx="200" cy="62" r="58"/><circle cx="96" cy="196" r="44"/>
      <circle cx="304" cy="196" r="44"/><circle cx="108" cy="250" r="34"/><circle cx="292" cy="250" r="34"/></g>`,
    body: `
      <path d="M52 470 C52 370 105 318 200 312 C295 318 348 370 348 470 Z" fill="#5b3a7a"/>
      <path d="M166 314 L200 372 L234 314 Z" fill="#f2d27a"/>
      <path d="M150 318 L200 400 L168 470 L112 470 C112 400 128 350 150 318 Z" fill="#4a2d66"/>
      <path d="M250 318 L200 400 L232 470 L288 470 C288 400 272 350 250 318 Z" fill="#4a2d66"/>
      <path d="M170 322 L214 404 M230 322 L214 404" stroke="#c9a227" stroke-width="4" fill="none" stroke-linecap="round"/>
      <rect x="196" y="404" width="40" height="50" rx="5" fill="#fff"/>
      <rect x="196" y="404" width="40" height="13" rx="4" fill="#c9a227"/>
      <text x="216" y="441" font-size="11" font-weight="800" text-anchor="middle" fill="#4a2d66" font-family="system-ui">CLEO</text>`,
    hairBack: "",
    hairFront: `<g fill="#2a1830">
      <circle cx="132" cy="112" r="30"/><circle cx="168" cy="92" r="30"/><circle cx="206" cy="86" r="31"/>
      <circle cx="244" cy="94" r="30"/><circle cx="274" cy="116" r="28"/><circle cx="112" cy="146" r="22"/>
      <circle cx="292" cy="146" r="20"/></g>
      <path d="M146 116 q10 -14 22 -4 M196 104 q12 -12 24 0 M238 114 q10 -10 20 2" fill="none" stroke="#4b2d55" stroke-width="4" stroke-linecap="round"/>`,
    gadget: `
      <rect x="284" y="160" width="28" height="46" rx="12" fill="#212529"/>
      <circle class="led" cx="298" cy="174" r="5"/>
      <path d="M292 204 C286 238 262 252 228 252" fill="none" stroke="#212529" stroke-width="5" stroke-linecap="round"/>
      <rect x="216" y="246" width="16" height="11" rx="5" fill="#343a40"/>
      <path d="M104 206 l5 10 l-5 10 l-5 -10 Z" fill="#f2d27a"/>`,
  },
};

function mirrorGroup(inner) {
  return `<g transform="translate(400 0) scale(-1 1)">${inner}</g>`;
}

function buildCharacter(slug) {
  const c = CHARACTERS[slug] || CHARACTERS.helpdesk;
  const eye = (cx) => `
    <g class="eye" style="transform-origin:${cx}px 180px">
      <ellipse cx="${cx}" cy="180" rx="17" ry="20" fill="#fff"/>
      <g class="iris"><circle cx="${cx}" cy="183" r="11" fill="${c.iris}"/><circle cx="${cx}" cy="184" r="5.5" fill="#111"/>
      <circle cx="${cx + 4}" cy="178" r="3.2" fill="#fff"/></g>
    </g>`;
  const lid = `<path class="lid" d="" fill="${c.skin}"/><path class="lid-line" d="" fill="none" stroke="#3a2a22" stroke-width="5" stroke-linecap="round"/>`;
  return `
<svg class="char-svg" viewBox="0 0 400 470" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <g class="char-body">
    ${c.back}
    ${c.body}
    <rect x="176" y="250" width="48" height="74" rx="20" fill="${c.skinShade}"/>
  </g>
  <g class="char-head">
    ${c.hairBack}
    <circle cx="106" cy="186" r="16" fill="${c.skinShade}"/><circle cx="294" cy="186" r="16" fill="${c.skinShade}"/>
    <ellipse cx="200" cy="175" rx="95" ry="104" fill="${c.skin}"/>
    <g class="blush"><ellipse cx="142" cy="214" rx="17" ry="9" fill="#ff6b8a"/><ellipse cx="258" cy="214" rx="17" ry="9" fill="#ff6b8a"/></g>
    <g class="eyes">${eye(165)}${eye(235)}</g>
    <g class="lids">${lid}${mirrorGroup(lid)}</g>
    <g class="happy-eyes" fill="none" stroke="#3a2a22" stroke-width="6" stroke-linecap="round">
      <path d="M150 186 Q165 168 180 186"/><path d="M220 186 Q235 168 250 186"/></g>
    <g class="dizzy-eyes" fill="none" stroke="#3a2a22" stroke-width="4" stroke-linecap="round">
      <path d="M165 180 m-12 0 a12 12 0 1 1 12 12 a8 8 0 1 1 -8 -8 a4 4 0 1 1 4 4"/>
      <path d="M235 180 m-12 0 a12 12 0 1 1 12 12 a8 8 0 1 1 -8 -8 a4 4 0 1 1 4 4"/></g>
    <g class="brows" fill="none" stroke="#3a2a22" stroke-width="7" stroke-linecap="round">
      <path class="brow-l" d=""/><g transform="translate(400 0) scale(-1 1)"><path class="brow-r" d=""/></g></g>
    <path d="M200 196 Q194 212 200 216" fill="none" stroke="${c.skinShade}" stroke-width="5" stroke-linecap="round"/>
    <path class="mouth" d="" stroke="#5a2a22" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
    <path class="mouth-talk" d="${TALK}" fill="#5a2a22"/>
    ${c.hairFront}
    ${c.gadget}
    <path class="sweat" d="M296 128 Q306 146 302 156 Q294 164 288 154 Q286 144 296 128 Z" fill="#74c0fc" stroke="#fff" stroke-width="2"/>
    <g class="vein" stroke="#e03131" stroke-width="6" stroke-linecap="round" fill="none">
      <path d="M272 92 q8 8 0 16"/><path d="M286 88 q-8 8 0 16"/></g>
  </g>
</svg>`;
}

function setEmotion(root, emotion) {
  if (!EMOTIONS.includes(emotion)) emotion = "neutral";
  root.dataset.emotion = emotion;
  EMOTIONS.forEach((e) => root.classList.toggle(`emo-${e}`, e === emotion));
  const svg = root.querySelector("svg");
  if (!svg) return;                      // a key-art scene: no puppet in it
  svg.querySelector(".brow-l").setAttribute("d", BROWS[emotion]);
  svg.querySelector(".brow-r").setAttribute("d", BROWS_R[emotion] || BROWS[emotion]);
  svg.querySelectorAll(".lid").forEach((l) => l.setAttribute("d", LIDS[emotion] || ""));
  svg.querySelectorAll(".lid-line").forEach((l) => l.setAttribute("d", LID_LINES[emotion] || ""));
  const [d, kind] = MOUTHS[emotion];
  const m = svg.querySelector(".mouth");
  m.setAttribute("d", d);
  m.setAttribute("fill", kind === "fill" ? "#5a2a22" : "none");
}

// Suspicion drives the gadget light: calm green → amber → red.
function setSuspicionLight(root, suspicion) {
  const color = suspicion >= 75 ? "#ff3b3b" : suspicion >= 40 ? "#ffb020" : "#37e27f";
  root.style.setProperty("--led", color);
}

window.Characters = { CHARACTERS, buildCharacter, setEmotion, setSuspicionLight };
