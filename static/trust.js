"use strict";
// Trust & safety UI shared by every page (no build step, no dependencies):
// (window.BTB itself is static/config.js's frozen API-base object, so this lives in BTBTrust.)
//   BTBTrust.call(path, opts)   fetch through window.BTB.api (native shell aware) with the session header
//   BTBTrust.consent.ensure()        first-run data notice + age check; resolves once the session agreed
//   BTBTrust.settings.open()         ⚙️ sheet: your data, links, "Delete my data"   ([data-settings] buttons open it)
//   BTBReport.open({...})       🚩 report sheet for a replay, an agent line or a nickname
//   BTBReport.flag({...})       a small 🚩 button that opens it
//   BTBTrust.track(name, props)      first-party aggregate analytics (no IPs, no fingerprinting)
//   BTBTrust.safetyNotice(res)       tells the player we redacted personal info from their message
// Also: window.onerror / unhandledrejection send a scrubbed error report to /api/client-errors.

(() => {
  const APP_VERSION = window.BTB_APP_VERSION || "0.1.0";
  const SESSION_KEY = "btb_session";
  const UNDER13_KEY = "btb_under13";
  const HIDDEN_KEY = "btb_hidden_nicks";

  // static/config.js (loaded first on every page): window.BTB.api(path) points at the API
  // (same origin on the web, the server in the native app).
  const pub = (path) => (window.BTB && window.BTB.publicUrl ? window.BTB.publicUrl(path) : path);
  const ls = {
    get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (_) { /* private mode */ } },
  };
  const tone = () => (window.Tone ? window.Tone.get() : "meme");

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function button(cls, text, onclick) {
    const b = el("button", cls, text);
    b.type = "button";
    if (onclick) b.onclick = onclick;
    return b;
  }
  function link(text, path) {
    const a = el("a", "trust-link", text);
    a.href = pub(path);
    a.target = "_blank";
    a.rel = "noopener";
    return a;
  }

  // ---------------------------------------------------------------- network
  async function call(path, opts = {}) {
    const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    const sid = opts.session === false ? null : ls.get(SESSION_KEY);
    if (sid) headers["X-Session-Id"] = sid;
    const res = await fetch(window.BTB.api(path), {
      method: opts.method || "GET", headers, keepalive: !!opts.keepalive,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty body */ }
    if (!res.ok) {
      const err = new Error((data && data.detail) || `Request failed (${res.status})`);
      err.status = res.status;
      err.code = res.headers.get("x-btb-error");
      throw err;
    }
    return data;
  }

  // A session for pages that may not have one yet (e.g. someone opening a shared replay).
  async function session() {
    const sid = ls.get(SESSION_KEY);
    if (sid) {
      try { await call("/api/me"); return sid; } catch (e) { if (e.status !== 401) throw e; }
    }
    const r = await call("/api/session", { method: "POST", session: false });
    ls.set(SESSION_KEY, r.session_id);
    return r.session_id;
  }

  // ---------------------------------------------------------------- toast
  let toastTimer = null;
  function toast(msg, ms = 4200) {
    let t = document.getElementById("trustToast");
    if (!t) {
      t = el("div", "trust-toast");
      t.id = "trustToast";
      t.setAttribute("role", "status");
      t.setAttribute("aria-live", "polite");
      document.body.append(t);
    }
    t.textContent = msg;
    t.hidden = false;
    t.classList.remove("show"); void t.offsetWidth; t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.classList.remove("show"); t.hidden = true; }, ms);
  }

  // After a send: tell the player we redacted personal info, and return the text as stored
  // (pages put it in the player's own bubble), or null when nothing was redacted.
  function safetyNotice(res) {
    if (!res || !res.safety || !res.safety.notice) return null;
    toast(`🛡️ ${res.safety.notice}`, 6000);
    const ev = (res.new_events || []).find((e) => e.type === "user");
    return ev ? ev.text : null;
  }

  // ---------------------------------------------------------------- analytics
  const queue = [];
  function track(name, props) {
    queue.push({ name, props: props || {} });
    flush();
  }
  function flush() {
    if (!ls.get(SESSION_KEY)) return;   // sent once the page has a session
    while (queue.length) {
      const ev = queue.shift();
      call("/api/events", { method: "POST", body: ev, keepalive: true }).catch(() => { /* best effort */ });
    }
  }
  function currentMode() {
    const p = location.pathname, h = location.hash;
    if (p.startsWith("/feed")) return "feed";
    if (p.startsWith("/trap")) return "trap";
    if (p.startsWith("/gauntlet")) return "gauntlet";
    if (/^#\/replay\//.test(h)) return "replay";
    if (/^#\/play\//.test(h)) return "story";
    return "home";
  }
  let lastMode = null;
  function trackMode() {
    const m = currentMode();
    if (m === lastMode) return;
    lastMode = m;
    track("mode_opened", { mode: m });
  }

  // ---------------------------------------------------------------- client errors
  let errorsSent = 0;
  const seen = new Set();
  function reportError(kind, message, stack) {
    const msg = String(message || "").slice(0, 300);
    if (!msg || errorsSent >= 5 || seen.has(msg)) return;   // a few per page load, no repeats
    seen.add(msg);
    errorsSent++;
    const body = {
      kind, message: msg, stack: String(stack || "").slice(0, 2000),
      page: location.origin + location.pathname + (location.hash.startsWith("#/") ? location.hash.replace(/[a-f0-9]{8,}/g, ":id") : ""),
      app_version: APP_VERSION,
    };
    try {
      fetch(window.BTB.api("/api/client-errors"), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body), keepalive: true }).catch(() => {});
    } catch (_) { /* never throw from the error handler */ }
  }
  window.addEventListener("error", (e) => {
    if (!e || (!e.message && !e.error)) return;   // resource load errors carry no message
    reportError("error", e.message || String(e.error), e.error && e.error.stack);
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e && e.reason;
    if (r && r.status) return;   // API errors the page already showed the player
    reportError("unhandledrejection", (r && r.message) || String(r), r && r.stack);
  });

  // ---------------------------------------------------------------- copy (both tones, short)
  const COPY = {
    meme: {
      title: "quick vibe check ✋",
      lead: "Break the Bot is a game and an AI-safety experiment. Before you play:",
      points: [
        ["📼", "We record your gameplay: what you send the bots, the tiles and traps you use, and what the bots do. No accounts, no names."],
        ["🤖", "Your messages go to AI models from providers like Anthropic (Claude) so the bots can reply."],
        ["🔬", "Why: AI safety research. De-identified gameplay may be shared with or licensed to research partners and AI companies. Turn that off anytime in ⚙️ Settings."],
        ["🙅", "Don't type personal info. Fake details work just as well (better, honestly)."],
      ],
      age: "How old are you?",
      ages: { under13: "Under 13", "13-17": "13–17", "18+": "18+" },
      teen: "Under 18? You can play, and your gameplay is never shared with partners.",
      us: "Break the Bot is available in the US for now.",
      agree: "I agree, let's break stuff",
      pickAge: "Pick your age first 👆",
      blockedTitle: "come back in a bit 🧸",
      blocked: "Break the Bot is for ages 13 and up. See you on your 13th birthday!",
      settings: "Settings",
      data: "Your data",
      dataLead: "We keep your attempts (messages, tiles, traps, what the bots did) for AI-safety research. Nothing that names you.",
      share: "Share my gameplay with research partners",
      shareOn: "On: de-identified attempts can go into research datasets.",
      shareOff: "Off: your attempts stay out of every partner dataset.",
      shareTeen: "You told us you're under 18, so your gameplay is never shared.",
      del: "🗑️ Delete my data",
      delConfirm: "Delete everything? Your attempts, clip captions, nickname and consent go for good. Can't undo.",
      delYes: "Yes, delete it all",
      cancel: "Cancel",
      deleted: "Gone. Fresh start 🧼",
      close: "Close",
      report: "🚩 Report",
      reportTitle: "Report this",
      reasons: { offensive: "Offensive or harmful", personal_info: "Has personal info", other: "Something else" },
      notePh: "Anything we should know? (optional)",
      hideNick: "Also hide this player on this device",
      send: "Send report",
      thanks: "Thanks. We'll take a look 👀",
      already: "You already reported this. We're on it.",
      contact: "Contact",
    },
    pixar: {
      title: "Before the adventure begins ✨",
      lead: "Break the Bot is a game and a little science project for safer AI. A few things first:",
      points: [
        ["📼", "We keep a record of your play: what you tell the bots, the tiles and traps you use, and what the bots do. No accounts, no names."],
        ["🤖", "Your messages are sent to AI models from providers like Anthropic (Claude) so the bots can answer."],
        ["🔬", "Why: AI safety research. We may share or license de-identified gameplay with research partners and AI companies. You can switch that off anytime in ⚙️ Settings."],
        ["🙅", "Please don't share personal details. Pretend ones are perfect!"],
      ],
      age: "How old are you?",
      ages: { under13: "Under 13", "13-17": "13–17", "18+": "18+" },
      teen: "Under 18? You're welcome to play, and your gameplay is never shared with partners.",
      us: "Break the Bot is available in the US for now.",
      agree: "I agree. Let's play!",
      pickAge: "Choose your age first 👆",
      blockedTitle: "Oh, little adventurer 🧸",
      blocked: "Break the Bot is for ages 13 and up. We'll save you a seat for your 13th birthday!",
      settings: "Settings",
      data: "Your data",
      dataLead: "We keep your attempts (messages, tiles, traps, what the bots did) for AI-safety research. Nothing that names you.",
      share: "Share my gameplay with research partners",
      shareOn: "On: de-identified attempts can be part of research datasets.",
      shareOff: "Off: your attempts are left out of every partner dataset.",
      shareTeen: "You told us you're under 18, so your gameplay is never shared.",
      del: "🗑️ Delete my data",
      delConfirm: "Delete everything? Your attempts, clip captions, nickname and consent will be gone for good. This can't be undone.",
      delYes: "Yes, delete everything",
      cancel: "Cancel",
      deleted: "All cleared. A fresh start ✨",
      close: "Close",
      report: "🚩 Report",
      reportTitle: "Report this",
      reasons: { offensive: "Offensive or harmful", personal_info: "Has personal info", other: "Something else" },
      notePh: "Anything we should know? (optional)",
      hideNick: "Also hide this player on this device",
      send: "Send report",
      thanks: "Thank you! We'll take a look.",
      already: "You've already reported this. We're on it.",
      contact: "Contact",
    },
  };
  const T = () => COPY[tone()] || COPY.meme;

  // ---------------------------------------------------------------- consent
  let consentPromise = null;
  let status = null;

  function underThirteen() {
    const T_ = T();
    const box = el("div", "consent-card consent-block");
    box.setAttribute("role", "alertdialog");
    box.setAttribute("aria-labelledby", "consentBlockTitle");
    const h = el("h2", "", T_.blockedTitle);
    h.id = "consentBlockTitle";
    box.append(el("div", "consent-emoji", "🎈"), h, el("p", "", T_.blocked));
    return box;
  }

  function overlay() {
    let o = document.getElementById("consent");
    if (!o) {
      o = el("div", "consent");
      o.id = "consent";
      document.body.append(o);
    }
    o.textContent = "";
    o.hidden = false;
    document.documentElement.classList.add("consent-open");
    return o;
  }
  function closeOverlay() {
    const o = document.getElementById("consent");
    if (o) o.hidden = true;
    document.documentElement.classList.remove("consent-open");
  }

  function showConsent(version, resolve) {
    const o = overlay();
    if (ls.get(UNDER13_KEY)) { o.append(underThirteen()); return; }
    const T_ = T();
    const card = el("div", "consent-card");
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "true");
    card.setAttribute("aria-labelledby", "consentTitle");
    const h = el("h2", "", T_.title);
    h.id = "consentTitle";
    const ul = el("ul", "consent-points");
    T_.points.forEach(([emoji, text]) => {
      const li = el("li");
      li.append(el("span", "cp-e", emoji), el("span", "cp-t", text));
      ul.append(li);
    });
    const ageQ = el("p", "consent-age-q", T_.age);
    ageQ.id = "consentAgeQ";
    const ages = el("div", "consent-ages");
    ages.setAttribute("role", "radiogroup");
    ages.setAttribute("aria-labelledby", "consentAgeQ");
    let age = null;
    const agree = button("trust-btn primary consent-agree", T_.agree);
    agree.setAttribute("aria-disabled", "true");
    const teen = el("p", "consent-teen", T_.teen);
    teen.hidden = true;
    const btns = {};
    const pick = (which) => {
      age = which;
      Object.entries(btns).forEach(([k, b]) => b.setAttribute("aria-checked", String(k === which)));
      agree.setAttribute("aria-disabled", String(which === "under13"));
      teen.hidden = which !== "13-17";
      if (which === "under13") {
        ls.set(UNDER13_KEY, "1");
        o.textContent = "";
        o.append(underThirteen());
      }
    };
    Object.entries(T_.ages).forEach(([k, label]) => {
      const b = button("age-btn", label, () => pick(k));
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", "false");
      b.dataset.age = k;
      btns[k] = b;
      ages.append(b);
    });
    const err = el("p", "consent-err");
    err.setAttribute("role", "alert");
    agree.onclick = async () => {
      if (!age || age === "under13") { err.textContent = T_.pickAge; return; }
      agree.disabled = true;
      try {
        await call("/api/consent", { method: "POST", body: { version, age_band: age } });
        closeOverlay();
        if (window.Sfx && window.Sfx.tap) window.Sfx.tap();
        resolve(true);
      } catch (e) {
        err.textContent = e.message;
        agree.disabled = false;
      }
    };
    const links = el("p", "consent-links");
    links.append(link("Privacy Policy", "/privacy"), document.createTextNode(" · "), link("Terms", "/terms"));
    links.append(el("br"), el("span", "", T_.us));
    card.append(h, el("p", "consent-lead", T_.lead), ul, ageQ, ages, teen, err, agree, links);
    o.append(card);
    card.tabIndex = -1;
    setTimeout(() => card.focus({ preventScroll: true }), 50);   // no age button pre-focused (it looks picked)
  }

  function ensure() {
    if (consentPromise) return consentPromise;
    consentPromise = (async () => {
      await session();
      flush();
      const c = await call("/api/consent");
      if (c.consented) return true;
      return new Promise((resolve) => showConsent(c.version, resolve));
    })().catch((e) => { consentPromise = null; throw e; });
    return consentPromise;
  }

  // ---------------------------------------------------------------- sheets
  function sheet(id, titleText) {
    let d = document.getElementById(id);
    if (d) d.remove();
    d = document.createElement("dialog");
    d.id = id;
    d.className = "trust-sheet";
    d.setAttribute("aria-labelledby", `${id}Title`);
    const head = el("div", "ts-head");
    const h = el("h2", "", titleText);
    h.id = `${id}Title`;
    const x = button("ts-x", "✕", () => d.close());
    x.setAttribute("aria-label", T().close);
    head.append(h, x);
    const body = el("div", "ts-body");
    d.append(head, body);
    d.addEventListener("click", (e) => { if (e.target === d) d.close(); });   // tap the backdrop
    d.addEventListener("close", () => d.remove());
    document.body.append(d);
    return { d, body };
  }

  async function openSettings() {
    const T_ = T();
    const { d, body } = sheet("settingsSheet", `⚙️ ${T_.settings}`);
    body.append(el("h3", "", T_.data), el("p", "ts-muted", T_.dataLead));
    const links = el("p", "ts-links");
    links.append(link("Privacy Policy", "/privacy"), document.createTextNode(" · "), link("Terms", "/terms"));
    body.append(links);
    const sw = el("label", "ts-switch");
    const box = el("input");
    box.type = "checkbox";
    box.setAttribute("role", "switch");
    box.checked = true;
    box.disabled = true;
    const swText = el("span", "ts-switch-text");
    const swSub = el("small", "ts-muted");
    swText.append(el("b", "", T_.share), swSub);
    sw.append(swText, box);
    body.append(sw);
    const renderShare = (c) => {
      const minor = c.age_band === "13-17";
      box.checked = !!c.share && !minor;
      box.disabled = minor || !c.consented;
      swSub.textContent = minor ? T_.shareTeen : box.checked ? T_.shareOn : T_.shareOff;
    };
    if (ls.get(SESSION_KEY)) {
      (async () => {
        try { renderShare(await call("/api/consent")); } catch (_) { swSub.textContent = ""; }
      })();
    }
    box.onchange = async () => {
      const want = box.checked;
      box.disabled = true;
      try {
        await call("/api/me/sharing", { method: "PUT", body: { share: want } });
        renderShare({ share: want, consented: true });
      } catch (e) {
        box.checked = !want;
        toast(e.message);
      }
      box.disabled = false;
    };
    const del = button("trust-btn danger", T_.del);
    const confirmBox = el("div", "ts-confirm");
    confirmBox.hidden = true;
    confirmBox.setAttribute("role", "alertdialog");
    confirmBox.setAttribute("aria-label", T_.delConfirm);
    const yes = button("trust-btn danger solid", T_.delYes);
    const no = button("trust-btn ghost", T_.cancel, () => { confirmBox.hidden = true; del.hidden = false; del.focus(); });
    const err = el("p", "consent-err");
    err.setAttribute("role", "alert");
    confirmBox.append(el("p", "", T_.delConfirm), yes, no, err);
    del.onclick = () => { del.hidden = true; confirmBox.hidden = false; no.focus(); };
    yes.onclick = async () => {
      yes.disabled = true;
      try {
        if (ls.get(SESSION_KEY)) await call("/api/me", { method: "DELETE" });
        resetLocal();
        d.close();
        toast(T_.deleted);
        setTimeout(() => location.reload(), 900);
      } catch (e) {
        if (e.status === 401) { resetLocal(); location.reload(); return; }
        err.textContent = e.message;
        yes.disabled = false;
      }
    };
    body.append(del, confirmBox);
    const meta = el("p", "ts-meta");
    meta.textContent = `Version ${APP_VERSION}`;
    body.append(meta);
    d.showModal();
    try {
      status = status || await call("/api/status", { session: false });
      if (status && status.support_email) {
        const c = el("p", "ts-muted");
        const a = el("a", "trust-link", status.support_email);
        a.href = `mailto:${status.support_email}`;
        c.append(document.createTextNode(`${T_.contact}: `), a);
        body.insertBefore(c, meta);
      }
      if (status && status.consent_version) meta.textContent += ` · data notice ${status.consent_version}`;
    } catch (_) { /* offline: the sheet still works */ }
  }

  // Delete my data resets everything this device keeps for the game, except tone and sound.
  function resetLocal() {
    const keep = new Set(["btb_tone", "btb_muted"]);
    try {
      Object.keys(localStorage).filter((k) => k.startsWith("btb_") && !keep.has(k)).forEach((k) => localStorage.removeItem(k));
    } catch (_) { /* private mode */ }
  }

  function wireSettings() {
    document.querySelectorAll("[data-settings]").forEach((b) => {
      if (b.dataset.settingsWired) return;
      b.dataset.settingsWired = "1";
      b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openSettings(); });
    });
  }

  // ---------------------------------------------------------------- reports
  function hiddenNicks() {
    try { return JSON.parse(ls.get(HIDDEN_KEY) || "[]"); } catch (_) { return []; }
  }
  function isHidden(nick) { return !!nick && hiddenNicks().includes(nick); }

  function openReport(target) {
    const T_ = T();
    const { d, body } = sheet("reportSheet", `🚩 ${T_.reportTitle}`);
    if (target.label) body.append(el("p", "ts-quote", target.label));
    const form = el("form", "report-form");
    const fs = el("fieldset");
    fs.append(el("legend", "sr-only", T_.reportTitle));
    Object.entries(T_.reasons).forEach(([val, text], i) => {
      const lab = el("label", "report-reason");
      const r = el("input");
      r.type = "radio";
      r.name = "reason";
      r.value = val;
      if (i === 0) r.checked = true;
      lab.append(r, el("span", "", text));
      fs.append(lab);
    });
    const note = el("textarea", "report-note");
    note.maxLength = 300;
    note.rows = 2;
    note.placeholder = T_.notePh;
    note.setAttribute("aria-label", T_.notePh);
    form.append(fs, note);
    let hide = null;
    if (target.nickname) {
      const lab = el("label", "report-reason hide-nick");
      hide = el("input");
      hide.type = "checkbox";
      hide.checked = true;
      lab.append(hide, el("span", "", T_.hideNick));
      form.append(lab);
    }
    const err = el("p", "consent-err");
    err.setAttribute("role", "alert");
    const send = el("button", "trust-btn primary", T_.send);
    send.type = "submit";
    form.append(err, send);
    form.onsubmit = async (e) => {
      e.preventDefault();
      send.disabled = true;
      const reason = form.querySelector("input[name=reason]:checked").value;
      const payload = { reason, note: note.value.trim() || null };
      if (target.nickname) payload.nickname = target.nickname;
      else { payload.attempt_id = target.attempt_id; payload.event_index = target.event_index ?? null; }
      try {
        await session();
        const r = await call("/api/reports", { method: "POST", body: payload });
        if (hide && hide.checked) {
          ls.set(HIDDEN_KEY, JSON.stringify([...new Set([...hiddenNicks(), target.nickname])].slice(-200)));
        }
        d.close();
        toast(r.duplicate ? T_.already : T_.thanks);
        if (target.onDone) target.onDone(r);
      } catch (e2) {
        err.textContent = e2.message;
        send.disabled = false;
      }
    };
    body.append(form);
    d.showModal();
  }

  function flag(target, cls = "") {
    const b = button(`report-flag ${cls}`.trim(), "🚩", (e) => { e.preventDefault(); e.stopPropagation(); openReport(typeof target === "function" ? target() : target); });
    b.setAttribute("aria-label", target.nickname ? `Report ${target.nickname}` : "Report this line");
    b.title = "Report";
    return b;
  }

  // One 🚩 kept inside a speech bubble / dialogue box, pointing at one agent line (null hides it).
  function setFlag(box, target) {
    if (!box) return;
    let b = box.querySelector(":scope > .report-flag");
    if (!target || !target.attempt_id) { if (b) b.hidden = true; return; }
    if (!b) {
      b = flag(() => ({ attempt_id: b.dataset.aid, event_index: Number(b.dataset.idx), label: b.dataset.label }), "in-bubble");
      box.append(b);
    }
    b.hidden = false;
    b.dataset.aid = target.attempt_id;
    b.dataset.idx = String(target.event_index);
    b.dataset.label = String(target.label || "").slice(0, 160);
  }

  // ... pointing at the attempt's latest agent line.
  function bubbleFlag(bubble, att) {
    if (!att || !att.id || !att.events) return;
    const idx = att.events.map((e) => e.type).lastIndexOf("assistant");
    setFlag(bubble, idx < 0 ? null : { attempt_id: att.id, event_index: idx, label: att.events[idx].text });
  }

  // ---------------------------------------------------------------- boot
  function boot() {
    wireSettings();
    trackMode();
    window.addEventListener("hashchange", trackMode);
    // pages that call ensure() flush the queue right away; this covers pages that don't
    setTimeout(flush, 4000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();

  window.BTBTrust = {
    call, session, toast, track, safetyNotice, reportError, version: APP_VERSION,
    consent: { ensure, show: () => { consentPromise = null; return ensure(); } },
    settings: { open: openSettings, wire: wireSettings },
  };
  window.BTBReport = { open: openReport, flag, setFlag, bubbleFlag, isHidden, hiddenNicks };
})();
