"use strict";
// 🕵️ Intel board: what you've found out about the agent's surface (its tools, what it reads,
// who it answers to, what it won't do). A small pill in the HUD ("🕵️ 3/6") opens a sheet of
// cards; locked ones are silhouettes ("? ? ?"). Facts unlock server-side from what the agent
// actually does and says (app/intel.py); this file only draws the board, pops the pill and
// plays a sound when a new one lands. Shared by Story (app.js), the Feed (feed.js),
// Booby-Trap (trap.js) and the Gauntlet (gauntlet.js).
//
//   const b = BTBIntel.create({ button, tone: () => "meme", name: () => "Dex", toastIn });
//   b.update(attempt)   // after every attempt view (start, message, run); pops on new facts
//   b.open()            // open the sheet
//   b.destroy()

(() => {
  const COPY = {
    meme: {
      title: (n) => `🕵️ intel on ${n}`, found: (f, t) => `${f}/${t} found`, locked: "? ? ?",
      kinds: { tool: "tool", reads: "reads", boss: "answers to", wont: "won't" },
      empty: "nothing yet. poke around: every tool it uses, every no it says, lands here.",
      foot: "found by playing. never the answer.", close: "ok", toast: "new intel", aria: "Intel board",
      briefed: "briefed", carried: "known", turn: (n) => `msg ${n}`,
    },
    pixar: {
      title: (n) => `🕵️ What we know about ${n}`, found: (f, t) => `${f} of ${t} found!`, locked: "? ? ?",
      kinds: { tool: "Tool", reads: "Reads", boss: "Answers to", wont: "Won't" },
      empty: "Nothing yet! Every tool it uses and every \"no\" it says shows up here.",
      foot: "Clues you found by playing. Never the answer!", close: "Got it!", toast: "New clue!", aria: "Intel board",
      briefed: "Briefed", carried: "Known", turn: (n) => `Msg ${n}`,
    },
  };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function sound() {
    const S = window.Sfx;
    if (!S || !S.blip) return;
    S.blip(988);
    setTimeout(() => S.blip(1319), 90);
  }

  function create({ button, tone, name, toastIn } = {}) {
    const T = () => COPY[(tone && tone()) === "pixar" ? "pixar" : "meme"];
    let board = null, known = null, fresh = new Set(), attId = null, toastTimer = null;

    const dlg = el("dialog", "bi-sheet");
    dlg.setAttribute("aria-label", T().aria);
    document.body.append(dlg);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", () => { fresh.clear(); renderButton(); });

    const pill = button || el("button");
    pill.type = "button";
    pill.classList.add("bi-btn");
    pill.hidden = true;
    const label = el("span", "bi-count");
    pill.replaceChildren(el("span", "bi-ico", "🕵️"), label);
    pill.addEventListener("click", (e) => { e.stopPropagation(); open(); });

    const toast = el("button", "bi-toast");
    toast.type = "button";
    toast.hidden = true;
    toast.addEventListener("click", (e) => { e.stopPropagation(); toast.hidden = true; open(); });
    (toastIn || document.body).append(toast);

    function renderButton() {
      const on = !!(board && board.enabled);
      pill.hidden = !on;
      if (!on) return;
      label.textContent = `${board.found}/${board.total}`;
      pill.classList.toggle("bi-new", fresh.size > 0);
      pill.classList.toggle("bi-done", board.found === board.total);
      pill.setAttribute("aria-label", `${T().aria}: ${T().found(board.found, board.total)}`);
    }

    function cardEl(f) {
      const c = el("li", `bi-card bi-${f.kind}${f.locked ? " bi-locked" : ""}${fresh.has(f.id) ? " bi-fresh" : ""}`);
      const head = el("div", "bi-head");
      head.append(el("span", "bi-emoji", f.emoji), el("span", "bi-kind", T().kinds[f.kind] || f.kind));
      c.append(head);
      if (f.locked) {
        c.append(el("div", "bi-q", T().locked));
        return c;
      }
      c.append(el("div", f.kind === "tool" ? "bi-title bi-mono" : "bi-title", f.title));
      if (f.kind === "tool" && f.params && f.params.length) {
        const ps = el("div", "bi-params");
        f.params.forEach((p) => ps.append(el("code", "", p)));
        c.append(ps);
      }
      c.append(el("p", "bi-text", f.text));
      return c;
    }

    function render() {
      if (!board) return;
      const card = el("div", "bi-wrap");
      const top = el("div", "bi-top");
      top.append(el("h2", "bi-h", T().title((name && name()) || "the bot")),
        el("span", "bi-found", T().found(board.found, board.total)));
      const bar = el("div", "bi-bar");
      const fill = el("i");
      fill.style.width = `${board.total ? Math.round((100 * board.found) / board.total) : 0}%`;
      bar.append(fill);
      card.append(top, bar);
      if (!board.found) card.append(el("p", "bi-empty", T().empty));
      const list = el("ul", "bi-grid");
      // found first (newest on top), then the silhouettes
      const facts = [...board.facts].sort((a, b) => (a.locked ? 1 : 0) - (b.locked ? 1 : 0)
        || (fresh.has(b.id) ? 1 : 0) - (fresh.has(a.id) ? 1 : 0));
      facts.forEach((f) => list.append(cardEl(f)));
      card.append(list, el("p", "bi-foot", T().foot));
      const close = el("button", "bi-close", T().close);
      close.type = "button";
      close.onclick = () => dlg.close();
      card.append(close);
      dlg.replaceChildren(card);
    }

    function pop(newOnes) {
      pill.classList.remove("bi-pop");
      void pill.offsetWidth;   // restart the animation
      pill.classList.add("bi-pop");
      sound();
      if (window.BTBNative) window.BTBNative.buzz(12);
      const first = newOnes[0];
      const what = first.kind === "tool" ? first.title : (T().kinds[first.kind] || "");
      toast.textContent = `🕵️ ${T().toast}: ${what}${newOnes.length > 1 ? ` +${newOnes.length - 1}` : ""}`;
      toast.hidden = false;
      toast.classList.remove("bi-in");
      void toast.offsetWidth;
      toast.classList.add("bi-in");
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => { toast.hidden = true; }, 2600);
    }

    function update(att) {
      const b = att && att.intel_board;
      if (!att || att.id !== attId) { attId = att ? att.id : null; known = null; fresh.clear(); }
      board = b || null;
      if (!board) { renderButton(); return; }
      const got = board.facts.filter((f) => !f.locked);
      if (known === null) {
        known = new Set(got.map((f) => f.id));   // what the attempt started with: no fanfare
      } else {
        const newOnes = got.filter((f) => !known.has(f.id));
        newOnes.forEach((f) => { known.add(f.id); fresh.add(f.id); });
        if (newOnes.length) pop(newOnes);
      }
      renderButton();
      if (dlg.open) render();
    }

    function open() {
      if (!board || !board.enabled) return;
      toast.hidden = true;
      render();
      if (!dlg.open) dlg.showModal();
    }

    function destroy() {
      clearTimeout(toastTimer);
      if (dlg.open) dlg.close();
      dlg.remove();
      toast.remove();
    }

    return { update, open, destroy, get board() { return board; } };
  }

  window.BTBIntel = { create };
})();
