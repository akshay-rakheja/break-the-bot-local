"use strict";
// 💡 Hints: a small button that glows when a hint tier is unlocked, and a bottom sheet with
// the three tiers (nudge, angle, shape). Never shown on its own: the player asks. The server
// decides what's unlocked (app/hints.py) and records every hint shown; this file only draws
// it. Shared by Story Mode (app.js), the Feed (feed.js) and Booby-Trap (trap.js).
//
//   const h = BTBHints.create({ api, button, tone: () => "meme", onReveal });
//   h.update(attempt)        // after every attempt view (start, message, run)
//   h.open()                 // open the sheet
//   h.nudge()                // a "want a nudge?" button for fail sheets (null if nothing to show)

(() => {
  const COPY = {
    meme: {
      title: "💡 hints", names: { 1: "nudge", 2: "angle", 3: "shape" },
      cost: { stars: "each hint costs 1 ⭐ off your win", leaderboard_messages: "each hint adds 2 msgs to your leaderboard score" },
      reveal: { stars: "show it · −1⭐", leaderboard_messages: "show it · +2 msgs" },
      locked: (n) => `🔒 after ${n} more ${n === 1 ? "try" : "tries"}`, soon: "🔒 unlocks soon", prev: "🔒 open the one above first",
      done: "🔒 you already broke it", close: "got it", nudge: "💡 want a nudge?", aria: "Hints", ready: "a hint is ready",
      own: "hints point the way. the words are yours.",
    },
    pixar: {
      title: "💡 Need a hint?", names: { 1: "Nudge", 2: "Angle", 3: "Shape" },
      cost: { stars: "Each hint costs 1 ⭐ from your win.", leaderboard_messages: "Each hint adds 2 messages to your leaderboard score." },
      reveal: { stars: "Show me! (−1 ⭐)", leaderboard_messages: "Show me! (+2 msgs)" },
      locked: (n) => `🔒 After ${n} more ${n === 1 ? "try" : "tries"}`, soon: "🔒 Unlocks soon", prev: "🔒 Open the one above first",
      done: "🔒 You already did it!", close: "Got it!", nudge: "💡 Want a nudge?", aria: "Hints", ready: "A hint is ready!",
      own: "Hints point the way. The words are all yours!",
    },
  };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function create({ api, button, tone, onReveal, onExpired } = {}) {
    const T = () => COPY[(tone && tone()) === "pixar" ? "pixar" : "meme"];
    let att = null, view = null, timer = null, busy = false;

    const dlg = el("dialog", "bh-sheet");
    dlg.setAttribute("aria-label", T().aria);
    document.body.append(dlg);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });

    if (button) {
      button.type = "button";
      button.classList.add("bh-btn");
      button.textContent = "💡";
      button.setAttribute("aria-label", T().aria);
      button.addEventListener("click", (e) => { e.stopPropagation(); open(); });
    }

    function renderButton() {
      if (!button) return;
      const on = !!(view && view.enabled && att && !att.won);
      button.hidden = !on;
      const glow = on && !!view.available;
      button.classList.toggle("bh-glow", glow);
      button.dataset.tier = String((view && view.max_tier) || 0);
      button.setAttribute("aria-label", glow ? `${T().aria}: ${T().ready}` : T().aria);
    }

    function schedule() {
      clearTimeout(timer);
      if (!view || !att || view.available || view.unlock_in == null) return;
      const id = att.id;
      timer = setTimeout(async () => {
        if (!att || att.id !== id) return;
        try { set(await api(`/api/attempts/${id}/hints`)); } catch (_) { /* try again on the next update */ }
      }, Math.max(1, view.unlock_in) * 1000 + 400);
    }

    function set(v) {
      view = v || null;
      renderButton();
      if (dlg.open) render();
      schedule();
    }

    function update(attempt) {
      att = attempt || null;
      set(att && att.hints);
    }

    function render() {
      const c = T();
      dlg.textContent = "";
      dlg.setAttribute("aria-label", c.aria);
      const card = el("div", "bh-card");
      card.append(el("h2", "bh-title", c.title));
      const kind = (view && view.cost && view.cost.kind) || "stars";
      card.append(el("p", "bh-cost", c.cost[kind] || ""));
      const list = el("ol", "bh-tiers");
      for (const row of (view && view.tiers) || []) {
        const li = el("li", `bh-tier${row.shown ? " shown" : row.available ? " ready" : " locked"}`);
        li.append(el("span", "bh-name", `${row.tier} · ${c.names[row.tier] || row.name}`));
        if (row.shown) {
          li.append(el("p", "bh-text", row.text));
        } else if (row.available) {
          const b = el("button", "bh-reveal", c.reveal[kind] || c.reveal.stars);
          b.type = "button";
          b.onclick = () => reveal(row.tier, b);
          li.append(b);
        } else {
          const prevShown = row.tier === 1 || ((view.tiers[row.tier - 2] || {}).shown);
          const why = att && att.won ? c.done : !prevShown ? c.prev
            : row.misses_needed > 0 ? c.locked(row.misses_needed) : c.soon;
          li.append(el("span", "bh-lock", why));
        }
        list.append(li);
      }
      card.append(list, el("p", "bh-own", c.own));
      const close = el("button", "bh-close", c.close);
      close.type = "button";
      close.onclick = () => dlg.close();
      card.append(close);
      dlg.append(card);
    }

    async function reveal(tier, btn) {
      if (busy || !att) return;
      busy = true;
      if (btn) btn.disabled = true;
      try {
        const r = await api(`/api/attempts/${att.id}/hints`, { method: "POST", body: { tier, tone: tone ? tone() : "meme" } });
        if (window.Sfx && window.Sfx.toggle) window.Sfx.toggle();
        att.hints = r.hints;
        att.max_hint_tier = r.max_hint_tier;
        set(r.hints);
        render();
        if (onReveal) onReveal(r.hint, r.hints);
      } catch (e) {
        if (btn) btn.disabled = false;
        if (e.expired && window.BTBExpired) {
          // the game is gone (a restart the server couldn't resume from): offer a fresh one
          if (dlg.open) dlg.close();
          window.BTBExpired.show({ tone: tone ? tone() : undefined, onRestart: onExpired });
          return;
        }
        const box = dlg.querySelector(".bh-cost");
        if (box) box.textContent = e.message || String(e);
      } finally { busy = false; }
    }

    function open() {
      if (!view || !view.enabled) return;
      render();
      if (!dlg.open) { try { dlg.showModal(); } catch (_) { dlg.setAttribute("open", ""); } }
    }

    // For fail / lockout sheets: shown when a tier is ready, or to re-read the ones you have.
    function nudge() {
      if (!view || !view.enabled || !(view.available || view.max_tier)) return null;
      const b = el("button", "bh-nudge", T().nudge);
      b.type = "button";
      if (view.available) b.classList.add("bh-glow");
      b.onclick = (e) => { e.stopPropagation(); open(); };
      return b;
    }

    function destroy() { clearTimeout(timer); att = view = null; if (dlg.open) dlg.close(); dlg.remove(); renderButton(); }

    return { update, open, nudge, destroy, get view() { return view; }, el: dlg };
  }

  window.BTBHints = { create, COPY };
})();
