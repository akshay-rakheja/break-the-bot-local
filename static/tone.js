"use strict";
// Tone setting shared by every screen: localStorage `btb_tone` = "meme" | "pixar"
// (default meme). Any element with [data-tone-toggle] becomes a toggle button.
// Listen for changes with: window.addEventListener("btb-tone", (e) => e.detail.tone)

(() => {
  const KEY = "btb_tone";
  const LABEL = { meme: "💀 meme", pixar: "✨ pixar" };

  function get() {
    try { return localStorage.getItem(KEY) === "pixar" ? "pixar" : "meme"; } catch (_) { return "meme"; }
  }

  function set(tone) {
    const t = tone === "pixar" ? "pixar" : "meme";
    try { localStorage.setItem(KEY, t); } catch (_) { /* private mode: session only */ }
    document.documentElement.dataset.tone = t;
    render();
    window.dispatchEvent(new CustomEvent("btb-tone", { detail: { tone: t } }));
    return t;
  }

  function render() {
    const t = get();
    document.documentElement.dataset.tone = t;
    document.querySelectorAll("[data-tone-toggle]").forEach((b) => {
      b.textContent = LABEL[t];
      b.setAttribute("aria-label", `Tone: ${t}. Tap to switch to ${t === "meme" ? "pixar" : "meme"}.`);
      b.title = "Switch tone (meme / pixar)";
    });
  }

  function wire() {
    render();
    document.querySelectorAll("[data-tone-toggle]").forEach((b) => {
      if (b.dataset.toneWired) return;
      b.dataset.toneWired = "1";
      b.addEventListener("click", () => {
        set(get() === "meme" ? "pixar" : "meme");
        if (window.Sfx) window.Sfx.tap();
      });
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire); else wire();
  window.Tone = { get, set, wire };
})();
