"use strict";
// A game the server can't pick up again (HTTP 410: the attempt is gone, e.g. it was lost in a
// restart the server couldn't resume from). Every page's api() turns a 410 into
// BTBExpired.message() (never a raw "Request failed (410)"), and its error path calls
// BTBExpired.show({ onRestart }) for an in-game card with a one-tap "start again".
// BTBExpired.friendly(status, detail) is the message for any failed request.

(() => {
  const COPY = {
    meme: {
      title: "💀 This game got lost",
      text: "The server restarted and dropped your game. Not your fault. Run it back?",
      again: "🔁 Start again",
      later: "Not now",
      restarting: "The server is rebooting. Give it a few seconds and try again.",
    },
    pixar: {
      title: "🌙 Your game drifted away",
      text: "The server took a little nap and your game floated off. Shall we begin a fresh adventure?",
      again: "✨ Start again",
      later: "Maybe later",
      restarting: "The server is waking up from a nap. Try again in a few seconds!",
    },
  };

  const tone = () => (window.Tone && window.Tone.get ? window.Tone.get() : "meme");
  const copy = (t) => COPY[(t || tone()) === "pixar" ? "pixar" : "meme"];

  function message(t) {
    const c = copy(t);
    return `${c.title}. ${c.text}`;
  }

  // The error text for a failed request: the server's own words when it sent some (its
  // messages are written for players), a friendly line otherwise.
  function friendly(status, detail, t) {
    if (status === 410) return message(t);
    if (detail) return detail;
    if (status >= 500 || status === 0) return copy(t).restarting;
    return "Something went wrong. Try again.";
  }

  let open = null;

  function close() {
    if (open) { open.remove(); open = null; }
  }

  function show(opts = {}) {
    close();
    const c = copy(opts.tone);
    const wrap = document.createElement("div");
    wrap.className = "expired";
    wrap.setAttribute("role", "alertdialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.setAttribute("aria-labelledby", "expiredTitle");
    const card = document.createElement("div");
    card.className = "expired-card";
    const h = document.createElement("h2");
    h.id = "expiredTitle";
    h.textContent = c.title;
    const p = document.createElement("p");
    p.textContent = c.text;
    const again = document.createElement("button");
    again.type = "button";
    again.className = "expired-again";
    again.textContent = c.again;
    again.addEventListener("click", () => {
      close();
      if (window.Sfx && window.Sfx.tap) window.Sfx.tap();
      if (opts.onRestart) opts.onRestart(); else location.reload();
    });
    const later = document.createElement("button");
    later.type = "button";
    later.className = "expired-later";
    later.textContent = c.later;
    later.addEventListener("click", () => { close(); if (opts.onDismiss) opts.onDismiss(); });
    card.append(h, p, again, later);
    wrap.append(card);
    document.body.append(wrap);
    open = wrap;
    again.focus();
    return wrap;
  }

  window.BTBExpired = { COPY, message, friendly, show, close };
})();
