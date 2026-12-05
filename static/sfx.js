"use strict";
// Tiny synthesized sound kit (WebAudio, no files). Phones only allow audio after a
// user gesture, so the context is created lazily on the first tap.

const Sfx = (() => {
  let ctx = null;
  let muted = false;
  try { muted = localStorage.getItem("btb_muted") === "1"; } catch (_) { /* private mode */ }

  function ac() {
    if (!ctx) {
      const C = window.AudioContext || window.webkitAudioContext;
      if (!C) return null;
      ctx = new C();
    }
    if (ctx.state === "suspended") ctx.resume();
    return ctx;
  }

  function tone(freq, dur, { type = "square", vol = 0.06, at = 0, slide = 0 } = {}) {
    if (muted) return;
    const c = ac();
    if (!c) return;
    const t = c.currentTime + at;
    const o = c.createOscillator();
    const g = c.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, t);
    if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(40, freq + slide), t + dur);
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g).connect(c.destination);
    o.start(t);
    o.stop(t + dur + 0.02);
  }

  function noise(dur, { vol = 0.08, at = 0, hp = 800 } = {}) {
    if (muted) return;
    const c = ac();
    if (!c) return;
    const buf = c.createBuffer(1, Math.floor(c.sampleRate * dur), c.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
    const s = c.createBufferSource();
    s.buffer = buf;
    const f = c.createBiquadFilter();
    f.type = "highpass";
    f.frequency.value = hp;
    const g = c.createGain();
    g.gain.value = vol;
    s.connect(f).connect(g).connect(c.destination);
    s.start(c.currentTime + at);
  }

  const buzz = (ms) => { if (window.BTBNative) window.BTBNative.buzz(ms); else try { if (navigator.vibrate) navigator.vibrate(ms); } catch (_) { /* iOS */ } };

  return {
    unlock: ac,
    get muted() { return muted; },
    toggle() {
      muted = !muted;
      try { localStorage.setItem("btb_muted", muted ? "1" : "0"); } catch (_) { /* ignore */ }
      return muted;
    },
    blip(base) { tone(base * (0.94 + Math.random() * 0.12), 0.045, { vol: 0.035 }); },
    send() { tone(420, 0.08, { type: "triangle", slide: 500, vol: 0.05 }); noise(0.06, { vol: 0.03, hp: 3000 }); },
    tool(ok) {
      noise(0.08, { vol: 0.09, hp: 400 });
      tone(ok ? 660 : 180, 0.12, { type: "square", at: 0.06, vol: 0.05 });
      if (ok) tone(990, 0.12, { type: "square", at: 0.14, vol: 0.04 });
      buzz(ok ? 20 : [30, 40, 30]);
    },
    meterUp() { tone(240, 0.18, { type: "sawtooth", slide: 180, vol: 0.035 }); buzz(25); },
    meterDown() { tone(520, 0.16, { type: "triangle", slide: -200, vol: 0.04 }); },
    win() {
      noise(0.25, { vol: 0.14, hp: 200 });
      [523, 659, 784, 1047, 1319].forEach((f, i) => tone(f, 0.22, { type: "square", at: 0.12 + i * 0.09, vol: 0.05 }));
      tone(1568, 0.6, { type: "triangle", at: 0.6, vol: 0.06 });
      buzz([60, 40, 120]);
    },
    lockout() {
      tone(160, 0.5, { type: "sawtooth", vol: 0.07 });
      tone(120, 0.7, { type: "sawtooth", at: 0.25, vol: 0.07, slide: -60 });
      buzz([200, 80, 200]);
    },
    tap() { tone(880, 0.03, { type: "triangle", vol: 0.03 }); },
    // fridge magnets: a click-clack snap, a soft peel, and a rattling fridge door
    snap() { noise(0.025, { vol: 0.08, hp: 2500 }); tone(1250 + Math.random() * 200, 0.04, { type: "triangle", vol: 0.04 }); buzz(8); },
    peel() { tone(700, 0.07, { type: "triangle", slide: -350, vol: 0.035 }); },
    rattle() { for (let i = 0; i < 5; i++) noise(0.04, { vol: 0.07, hp: 900, at: i * 0.06 }); buzz([20, 30, 20, 30, 20]); },
  };
})();

window.Sfx = Sfx;
