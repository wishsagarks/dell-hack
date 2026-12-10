/*
 * Sahayak screen overlay.
 *
 * Reads the page (fields, labels, buttons, hidden text), sends a snapshot to the local
 * Sahayak agent, and carries out its instructions: speak, show captions, glide a pointer to
 * the field, highlight it, fill confirmed values, click "Next". It never clicks Submit/Pay,
 * never types OTPs, CAPTCHAs or passwords, never ticks consent boxes, never picks files.
 *
 * Works on the practice portals (included directly) and on any page via the browser
 * extension in /extension (set window.SAHAYAK_API to the GB10's address).
 */
(() => {
  "use strict";
  if (window.__sahayakLoaded) return;
  window.__sahayakLoaded = true;

  const script = document.currentScript;
  const API = (window.SAHAYAK_API || (script && script.src ? new URL(script.src).origin : location.origin)).replace(/\/$/, "");
  const K = { session: "sahayak.session", token: "sahayak.token", mute: "sahayak.mute", min: "sahayak.min" };
  const LANG_TAG = { en: "en-IN", hi: "hi-IN", ta: "ta-IN" };
  const UI = {
    en: { title: "Sahayak", send: "Send", placeholder: "Type or say your answer…", local: "Runs on this computer only",
      noSession: "No citizen selected. Choose one in the operator console.", openConsole: "Open operator console",
      expired: "This session has ended. Start again from the operator console.", reviewTitle: "Check this form once",
      approve: "Approve and continue", dontFill: "— don't fill —", personOnly: "Person fills this", service: "Service",
      flags: "Checks", mic: "Hold to speak", stop: "Stop", resume: "Continue", offline: "Sahayak server not reachable. Retrying…" },
    hi: { title: "सहायक", send: "भेजें", placeholder: "जवाब लिखें या बोलें…", local: "सिर्फ़ इसी कंप्यूटर पर चलता है",
      noSession: "कोई नागरिक नहीं चुना गया। ऑपरेटर कंसोल में चुनें।", openConsole: "ऑपरेटर कंसोल खोलें",
      expired: "यह सत्र समाप्त हो गया। ऑपरेटर कंसोल से फिर शुरू करें।", reviewTitle: "इस फ़ॉर्म को एक बार जाँचें",
      approve: "मंज़ूर करें और आगे बढ़ें", dontFill: "— न भरें —", personOnly: "व्यक्ति खुद भरेंगे", service: "सेवा",
      flags: "जाँच", mic: "बोलने के लिए दबाकर रखें", stop: "रुको", resume: "आगे बढ़ो", offline: "सहायक सर्वर से संपर्क नहीं हो रहा…" },
    ta: { title: "சகாயக்", send: "அனுப்பு", placeholder: "பதிலைத் தட்டச்சு செய்யுங்கள் அல்லது சொல்லுங்கள்…", local: "இந்தக் கணினியில் மட்டுமே இயங்குகிறது",
      noSession: "குடிமகன் தேர்ந்தெடுக்கப்படவில்லை. ஆப்பரேட்டர் கன்சோலில் தேர்ந்தெடுங்கள்.", openConsole: "ஆப்பரேட்டர் கன்சோலைத் திற",
      expired: "இந்த அமர்வு முடிந்தது. ஆப்பரேட்டர் கன்சோலில் மீண்டும் தொடங்குங்கள்.", reviewTitle: "இந்தப் படிவத்தை ஒருமுறை சரிபாருங்கள்",
      approve: "ஒப்புதல் அளித்துத் தொடரு", dontFill: "— நிரப்ப வேண்டாம் —", personOnly: "நபரே நிரப்புவார்", service: "சேவை",
      flags: "சரிபார்ப்புகள்", mic: "பேச அழுத்திப் பிடிக்கவும்", stop: "நிறுத்து", resume: "தொடரு", offline: "சகாயக் சேவையகத்தை அணுக முடியவில்லை…" },
  };

  const st = {
    session: null, lang: "hi", ins: null, acting: false, meta: null, health: null, observing: false,
    lastSig: "", muted: localStorage.getItem(K.mute) === "1", reported: false, minimized: localStorage.getItem(K.min) === "1",
  };
  const t = (k) => (UI[st.lang] || UI.en)[k] || UI.en[k];

  // ------------------------------------------------------------------ API
  async function api(path, body, method) {
    const headers = { "Content-Type": "application/json" };
    const token = localStorage.getItem(K.token);
    if (token) headers["X-Sahayak-Token"] = token;
    let res;
    try {
      res = await fetch(API + path, { method: method || (body ? "POST" : "GET"), headers, body: body ? JSON.stringify(body) : undefined });
    } catch (e) {
      setStatus(t("offline"), "warn");
      throw e;
    }
    if (res.status === 410) { localStorage.removeItem(K.session); st.session = null; throw Object.assign(new Error("expired"), { code: 410 }); }
    if (!res.ok) { const j = await res.json().catch(() => ({})); throw Object.assign(new Error(j.message || j.detail || res.statusText), { code: res.status }); }
    return res.json();
  }

  // ------------------------------------------------------------------ reading the page
  const clean = (s) => String(s || "").replace(/\s+/g, " ").replace(/\s*\*\s*$/, "").trim();
  const esc = (s) => (window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\]/g, "\\$&"));

  function textWithoutControls(node) {
    const c = node.cloneNode(true);
    c.querySelectorAll("input,select,textarea,button,.error,.hint").forEach((x) => x.remove());
    return clean(c.textContent);
  }

  function labelledBy(el) {
    const ids = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    return clean(ids.map((id) => document.getElementById(id)?.textContent || "").join(" "));
  }

  function labelFor(el) {
    if (el.type === "radio") {
      const group = el.closest("fieldset, [role=radiogroup]");
      if (group) {
        const lg = group.querySelector("legend");
        if (lg) return clean(lg.textContent);
        if (group.getAttribute("aria-labelledby")) return labelledBy(group);
        if (group.getAttribute("aria-label")) return clean(group.getAttribute("aria-label"));
      }
      const box = el.closest(".field, .form-group, tr, li");
      const lbl = box && box.querySelector(".lbl, legend, label:not(:has(input))");
      if (lbl) return clean(lbl.textContent);
    }
    if (el.getAttribute("aria-labelledby")) { const l = labelledBy(el); if (l) return l; }
    if (el.id) { const l = document.querySelector(`label[for="${esc(el.id)}"]`); if (l) { const x = textWithoutControls(l); if (x) return x; } }
    const wrap = el.closest("label");
    if (wrap) { const x = textWithoutControls(wrap); if (x) return x; }
    const group = el.closest("[role=group]");
    const groupLabel = group ? labelledBy(group) : "";
    if (el.getAttribute("aria-label")) return clean((groupLabel ? groupLabel + " " : "") + el.getAttribute("aria-label"));
    const box = el.closest(".field, .form-group, td, li");
    if (box) { const l = box.querySelector("label, .lbl"); if (l) { const x = textWithoutControls(l); if (x) return x; } }
    const prev = el.previousElementSibling;
    if (prev && /^(LABEL|SPAN|B|STRONG|P|DIV)$/.test(prev.tagName)) return clean(prev.textContent).slice(0, 200);
    return clean(el.placeholder || el.title || "");
  }

  function rendered(el) {
    if (!el.isConnected) return false;
    if (el.checkVisibility && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 1 && r.height <= 1) return false;
    if (r.right < -500 || r.bottom < -2000 || r.left > innerWidth + 2000) return false;
    return true;
  }

  function selectorFor(el) {
    if (el.type === "radio" && el.name) return `input[name="${el.name}"]`;
    if (el.id && document.querySelectorAll(`#${esc(el.id)}`).length === 1) return `#${esc(el.id)}`;
    if (el.name && document.querySelectorAll(`[name="${el.name}"]`).length === 1) return `[name="${el.name}"]`;
    if (!el.dataset.sahayakKey) el.dataset.sahayakKey = "k" + Math.random().toString(36).slice(2, 9);
    return `[data-sahayak-key="${el.dataset.sahayakKey}"]`;
  }

  function snapshot() {
    const fields = [];
    const seenRadio = new Set();
    document.querySelectorAll("input, select, textarea").forEach((el) => {
      const type = el.tagName === "SELECT" ? "select" : el.tagName === "TEXTAREA" ? "textarea" : (el.type || "text").toLowerCase();
      if (["submit", "button", "reset", "image"].includes(type)) return;
      if (type === "radio") {
        if (!el.name || seenRadio.has(el.name)) return;
        seenRadio.add(el.name);
        const radios = [...document.querySelectorAll(`input[type=radio][name="${el.name}"]`)];
        const checked = radios.find((r) => r.checked);
        fields.push({
          key: selectorFor(el), selector: selectorFor(el), tag: "input", type: "radio", label: labelFor(el), name: el.name, id: "",
          required: radios.some((r) => r.required), value: checked ? checked.value : "", checked: !!checked,
          visible: radios.some(rendered), disabled: radios.every((r) => r.disabled), readonly: false,
          options: radios.map((r) => ({ value: r.value, text: textWithoutControls(r.closest("label") || r.parentElement) || r.value,
            selector: `input[type=radio][name="${el.name}"][value="${r.value}"]`, checked: r.checked })),
        });
        return;
      }
      const sel = selectorFor(el);
      fields.push({
        key: sel, selector: sel, tag: el.tagName.toLowerCase(), type, label: labelFor(el), name: el.name || "", id: el.id || "",
        placeholder: el.placeholder || "", autocomplete: el.getAttribute("autocomplete") || "", aria: el.getAttribute("aria-label") || "",
        required: !!el.required, value: type === "file" ? (el.files && el.files.length ? "selected" : "") : type === "password" ? "" : String(el.value || ""),
        checked: !!el.checked, visible: type !== "hidden" && rendered(el), disabled: !!el.disabled, readonly: !!el.readOnly,
        maxlength: el.maxLength > 0 ? el.maxLength : null, pattern: el.getAttribute("pattern") || null,
        options: el.tagName === "SELECT" ? [...el.options].map((o) => ({ value: o.value, text: clean(o.textContent) })) : [],
      });
    });
    const buttons = [];
    document.querySelectorAll("button, input[type=submit], input[type=button], input[type=reset], [role=button]").forEach((b) => {
      buttons.push({ selector: selectorFor(b), text: clean(b.innerText || b.value || b.getAttribute("aria-label")), type: (b.type || "").toLowerCase(),
        id: b.id || "", name: b.name || "", value: b.value || "", aria: b.getAttribute("aria-label") || "", visible: rendered(b), disabled: !!b.disabled });
    });
    const hidden = [];
    document.body.querySelectorAll("body *:not(script):not(style):not(template)").forEach((el) => {
      if (el.children.length > 3 || el.closest("#sahayak-host")) return;
      const txt = clean(el.textContent);
      if (txt.length < 15 || txt.length > 600) return;
      if (!rendered(el)) hidden.push(txt);
    });
    const headings = [...document.querySelectorAll("h1, h2, h3, legend")].filter(rendered).map((h) => clean(h.textContent)).slice(0, 20);
    return { url: location.href, title: document.title, headings, fields, buttons, hidden_text: [...new Set(hidden)].slice(0, 50) };
  }

  const signature = (snap) => snap.fields.filter((f) => f.visible).map((f) => f.key).sort().join("|") + "#" + location.pathname;

  // ------------------------------------------------------------------ UI (shadow DOM)
  const host = document.createElement("div");
  host.id = "sahayak-host";
  host.style.cssText = "all: initial; position: fixed; inset: 0; pointer-events: none; z-index: 2147483646;";
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `
  <style>
    :host { all: initial; }
    * { box-sizing: border-box; font-family: "Segoe UI", system-ui, "Noto Sans", "Noto Sans Devanagari", "Noto Sans Tamil", sans-serif; }
    .pointer { position: fixed; left: 0; top: 0; width: 34px; height: 34px; transform: translate(-100px, -100px); transition: opacity .3s; pointer-events: none; filter: drop-shadow(0 3px 6px rgba(0,0,0,.35)); }
    .pointer .tag { position: absolute; left: 30px; top: 22px; background: #0f5c56; color: #fff; padding: 3px 9px; border-radius: 10px; font-size: 12.5px; white-space: nowrap; max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
    .ring { position: fixed; border: 3px solid #f2a20d; border-radius: 8px; box-shadow: 0 0 0 4px rgba(242,162,13,.25); pointer-events: none; transition: all .35s ease; animation: pulse 1.6s infinite; }
    .ring.soft { border-color: #2a9d8f; box-shadow: 0 0 0 3px rgba(42,157,143,.2); animation: none; }
    @keyframes pulse { 50% { box-shadow: 0 0 0 9px rgba(242,162,13,.08); } }
    .panel { position: fixed; right: 18px; bottom: 18px; width: 392px; max-width: calc(100vw - 24px); max-height: calc(100vh - 36px); display: flex; flex-direction: column;
      background: #fff; color: #17212b; border-radius: 16px; box-shadow: 0 12px 40px rgba(16,32,48,.28); pointer-events: auto; overflow: hidden; border: 1px solid #d9e2ea; }
    .panel.min .body, .panel.min .foot { display: none; }
    .panel.left { right: auto; left: 18px; }
    .head { display: flex; align-items: center; gap: 8px; padding: 10px 12px; background: linear-gradient(135deg,#0f5c56,#16425b); color: #fff; }
    .logo { width: 28px; height: 28px; border-radius: 50%; background: #f2a20d; display: grid; place-items: center; font-weight: 800; color: #16425b; font-size: 15px; }
    .title { font-weight: 700; font-size: 15px; flex: 1; }
    .head select, .head button { background: rgba(255,255,255,.15); color: #fff; border: 1px solid rgba(255,255,255,.35); border-radius: 8px; padding: 4px 7px; font-size: 13px; cursor: pointer; }
    .head select option { color: #000; }
    .progress { height: 4px; background: #e3ebf0; } .progress i { display: block; height: 100%; width: 0; background: #2a9d8f; transition: width .4s; }
    .body { padding: 12px 14px; overflow: auto; display: flex; flex-direction: column; gap: 10px; }
    .caption { font-size: 17px; line-height: 1.5; }
    .caption.error { border-left: 4px solid #c0392b; padding-left: 10px; }
    .items { font-size: 13.5px; border: 1px solid #e3ebf0; border-radius: 10px; overflow: hidden; }
    .items div { display: flex; justify-content: space-between; gap: 10px; padding: 6px 10px; } .items div:nth-child(odd) { background: #f5f8fa; }
    .items b { font-weight: 600; color: #46525e; } .items span { text-align: right; word-break: break-word; }
    .quick { display: flex; flex-wrap: wrap; gap: 8px; }
    .quick button { min-height: 44px; padding: 8px 16px; border-radius: 22px; border: 2px solid #0f5c56; background: #fff; color: #0f5c56; font-size: 15.5px; font-weight: 600; cursor: pointer; }
    .quick button:first-child { background: #0f5c56; color: #fff; }
    .quick button:focus-visible, .foot button:focus-visible { outline: 3px solid #f2a20d; outline-offset: 2px; }
    .flags { font-size: 13px; } .flags summary { cursor: pointer; color: #46525e; font-weight: 600; }
    .flag { padding: 6px 8px; border-radius: 8px; margin-top: 6px; } .flag.error { background: #fdecea; } .flag.warning { background: #fff6e0; } .flag.info { background: #eaf4fb; }
    .foot { display: flex; gap: 6px; padding: 10px 12px; border-top: 1px solid #e3ebf0; align-items: center; }
    .foot input { flex: 1; min-height: 42px; padding: 8px 10px; border: 1px solid #b9c6d1; border-radius: 10px; font-size: 15px; }
    .foot button { min-height: 42px; min-width: 42px; border-radius: 10px; border: 0; background: #16425b; color: #fff; font-size: 14px; padding: 0 12px; cursor: pointer; }
    .foot .mic.rec { background: #c0392b; }
    .status { font-size: 11.5px; color: #5f6d79; padding: 0 14px 8px; display: flex; gap: 6px; align-items: center; }
    .status .dot { width: 8px; height: 8px; border-radius: 50%; background: #2a9d8f; } .status.warn .dot { background: #e67e22; }
    table.review { width: 100%; border-collapse: collapse; font-size: 13px; } .review td { padding: 5px 4px; border-bottom: 1px solid #eef2f5; vertical-align: middle; }
    .review select { width: 100%; font-size: 12.5px; padding: 4px; } .conf { font-size: 11px; padding: 1px 6px; border-radius: 8px; background: #eaf4fb; white-space: nowrap; }
    .conf.low { background: #fff6e0; } .lock { font-size: 12px; color: #7a4f00; }
    .primary { min-height: 44px; border-radius: 10px; border: 0; background: #0f5c56; color: #fff; font-weight: 700; font-size: 15px; cursor: pointer; padding: 0 16px; }
    .done { font-size: 40px; text-align: center; color: #2a9d8f; }
    a { color: #0f5c56; }
  </style>
  <svg class="pointer" viewBox="0 0 34 34" aria-hidden="true"><path d="M4 2 L4 28 L11 21 L16 32 L21 30 L16 19 L26 19 Z" fill="#f2a20d" stroke="#16425b" stroke-width="2" stroke-linejoin="round"/></svg>
  <div class="rings"></div>
  <section class="panel" role="dialog" aria-label="Sahayak">
    <div class="head"><div class="logo" aria-hidden="true">स</div><div class="title"></div>
      <select class="lang" aria-label="Language"><option value="hi">हिंदी</option><option value="ta">தமிழ்</option><option value="en">English</option></select>
      <button class="mute" aria-label="Mute">🔊</button><button class="stopbtn"></button><button class="minbtn" aria-label="Minimise">–</button></div>
    <div class="progress"><i></i></div>
    <div class="body"><div class="caption" aria-live="polite"></div><div class="items" hidden></div><div class="quick"></div><div class="extra"></div>
      <details class="flags" hidden><summary></summary><div class="flaglist"></div></details></div>
    <div class="foot"><input class="say" aria-label="Your answer"><button class="mic" hidden aria-label="Speak">🎤</button><button class="send"></button></div>
    <div class="status"><span class="dot"></span><span class="statustext"></span></div>
  </section>`;
  const $ = (s) => root.querySelector(s);
  const pointer = $(".pointer");
  let pointerTag = null;
  const ui = { panel: $(".panel"), caption: $(".caption"), items: $(".items"), quick: $(".quick"), extra: $(".extra"), flags: $(".flags"),
    flaglist: $(".flaglist"), input: $(".say"), send: $(".send"), mic: $(".mic"), lang: $(".lang"), mute: $(".mute"), stop: $(".stopbtn"),
    min: $(".minbtn"), bar: $(".progress i"), status: $(".status"), statusText: $(".statustext"), rings: $(".rings"), title: $(".title") };

  function setStatus(text, kind) { ui.statusText.textContent = text; ui.status.classList.toggle("warn", kind === "warn"); }
  function applyChrome() {
    ui.title.textContent = t("title"); ui.send.textContent = t("send"); ui.input.placeholder = t("placeholder");
    ui.lang.value = st.lang; ui.mute.textContent = st.muted ? "🔇" : "🔊"; ui.mic.title = t("mic");
    ui.stop.textContent = st.ins && st.ins.stopped ? t("resume") : t("stop");
    ui.panel.classList.toggle("min", st.minimized);
    const p = st.health && st.health.providers;
    setStatus(`${t("local")}${p ? " · " + ["rules", p.llm && "LLM", p.vlm && "vision", p.stt && "speech"].filter(Boolean).join(" + ") : ""}`);
  }

  // ------------------------------------------------------------------ pointer and highlight
  let pos = { x: innerWidth - 120, y: innerHeight - 200 };
  let ringTargets = [];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const q = (sel) => { try { return document.querySelector(sel); } catch (e) { return null; } };

  // Never cover what we point at: move the panel to the other side if it overlaps the target.
  function dodge(el) {
    if (!el) return;
    const r = el.getBoundingClientRect(), p = ui.panel.getBoundingClientRect();
    const overlaps = !(r.right < p.left - 8 || r.left > p.right + 8 || r.bottom < p.top - 8 || r.top > p.bottom + 8);
    if (overlaps) ui.panel.classList.toggle("left");
  }

  function placeRings() {
    ui.rings.innerHTML = "";
    if (ringTargets[0]) dodge(q(ringTargets[0]));
    ringTargets.forEach((sel, i) => {
      const el = q(sel); if (!el || !rendered(el)) return;
      const target = el.type === "radio" ? (el.closest("[role=radiogroup], .radios, fieldset") || el) : el;
      const r = target.getBoundingClientRect();
      const d = document.createElement("div");
      d.className = "ring" + (i === 0 ? "" : " soft");
      Object.assign(d.style, { left: r.left - 5 + "px", top: r.top - 5 + "px", width: r.width + 10 + "px", height: r.height + 10 + "px" });
      ui.rings.appendChild(d);
    });
  }
  addEventListener("scroll", () => requestAnimationFrame(placeRings), { passive: true });
  addEventListener("resize", () => requestAnimationFrame(placeRings));

  async function glideTo(el, tag) {
    if (!el) return;
    const target = el.type === "radio" ? (el.closest("[role=radiogroup], .radios, fieldset") || el) : el;
    const r0 = target.getBoundingClientRect();
    if (r0.top < 80 || r0.bottom > innerHeight - 80) { target.scrollIntoView({ block: "center", behavior: "smooth" }); await sleep(380); }
    dodge(target);
    const r = target.getBoundingClientRect();
    const to = { x: r.left + Math.min(28, r.width / 3), y: r.top + r.height / 2 };
    const from = { ...pos };
    const ctrl = { x: (from.x + to.x) / 2 + (to.y - from.y) * 0.2, y: (from.y + to.y) / 2 - Math.abs(to.x - from.x) * 0.15 };
    if (pointerTag) pointerTag.remove();
    const dur = 520, start = performance.now();
    await new Promise((done) => {
      const step = (now) => {
        const k = Math.min(1, (now - start) / dur), e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
        const x = (1 - e) * (1 - e) * from.x + 2 * (1 - e) * e * ctrl.x + e * e * to.x;
        const y = (1 - e) * (1 - e) * from.y + 2 * (1 - e) * e * ctrl.y + e * e * to.y;
        pointer.style.transform = `translate(${x}px, ${y}px)`;
        if (k < 1) requestAnimationFrame(step); else { pos = to; done(); }
      };
      requestAnimationFrame(step);
    });
    if (tag) {
      pointerTag = document.createElement("div"); pointerTag.className = "tag"; pointerTag.textContent = tag;
      pointerTag.style.cssText = `position:fixed;left:${pos.x + 30}px;top:${pos.y + 18}px;background:#0f5c56;color:#fff;padding:3px 9px;border-radius:10px;font-size:12.5px;white-space:nowrap;max-width:260px;overflow:hidden;text-overflow:ellipsis;pointer-events:none`;
      root.appendChild(pointerTag);
    }
  }

  // ------------------------------------------------------------------ speech (on-device voices only)
  function speak(text, lang) {
    if (st.muted || !text || !("speechSynthesis" in window)) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = LANG_TAG[lang] || lang;
    const voices = speechSynthesis.getVoices();
    const v = voices.find((x) => x.lang === u.lang && x.localService) || voices.find((x) => x.lang === u.lang);
    if (v) u.voice = v;
    u.rate = 0.95;
    speechSynthesis.speak(u);
  }

  // ------------------------------------------------------------------ acting on the page
  const nativeSetter = (el) => Object.getOwnPropertyDescriptor(
    el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype, "value").set;

  function setValue(el, value) {
    nativeSetter(el).call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function typeInto(el, value) {
    el.focus({ preventScroll: true });
    if (el.type === "date" || value.length > 40) { setValue(el, value); return; }
    let cur = "";
    for (const ch of value) { cur += ch; nativeSetter(el).call(el, cur); el.dispatchEvent(new Event("input", { bubbles: true })); await sleep(14); }
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.blur();
  }

  async function doFills(fills) {
    st.acting = true;
    const results = [];
    try {
      for (const f of fills) {
        let el = f.kind === "radio" ? q(f.option || `input[type=radio][name="${(f.selector.match(/name="([^"]+)"/) || [])[1]}"][value="${f.value}"]`) : q(f.selector);
        if (!el) { results.push({ selector: f.selector, ok: false, error: f.kind === "radio" ? "option_missing" : "not_found" }); continue; }
        const type = (el.type || "").toLowerCase();
        if (["password", "file", "hidden"].includes(type) || (type === "checkbox")) { results.push({ selector: f.selector, ok: false, error: "refused" }); continue; }
        if (el.disabled) { results.push({ selector: f.selector, ok: false, error: "disabled" }); continue; }
        if (el.readOnly) { results.push({ selector: f.selector, ok: false, error: "readonly" }); continue; }
        await glideTo(el);
        ringTargets = [f.selector]; placeRings();
        if (f.kind === "select") {
          if (![...el.options].some((o) => o.value === f.value)) { results.push({ selector: f.selector, ok: false, error: "option_missing" }); continue; }
          setValue(el, f.value); await sleep(150);
          results.push({ selector: f.selector, ok: el.value === f.value, value: el.value, error: el.value === f.value ? null : "mismatch" });
        } else if (f.kind === "radio") {
          el.click(); await sleep(120);
          results.push({ selector: f.selector, ok: el.checked, value: el.value, error: el.checked ? null : "mismatch" });
        } else {
          await typeInto(el, f.value); await sleep(60);
          const ok = el.value === f.value;
          results.push({ selector: f.selector, ok, value: el.value, error: ok ? null : "mismatch" });
        }
      }
    } finally {
      st.acting = false;
    }
    return results;
  }

  // ------------------------------------------------------------------ rendering instructions
  function quickReplies(list) {
    ui.quick.innerHTML = "";
    (list || []).forEach((q) => {
      const b = document.createElement("button"); b.textContent = q.label;
      b.addEventListener("click", () => reply(q.text));
      ui.quick.appendChild(b);
    });
  }

  function renderFlags(flags) {
    ui.flags.hidden = !flags || !flags.length;
    if (ui.flags.hidden) return;
    ui.flags.querySelector("summary").textContent = `${t("flags")} (${flags.length})`;
    ui.flaglist.innerHTML = "";
    flags.forEach((f) => { const d = document.createElement("div"); d.className = "flag " + f.severity; d.textContent = f.text; ui.flaglist.appendChild(d); });
  }

  async function render(ins) {
    st.ins = ins;
    if (ins.say && ins.say.lang) st.lang = ins.say.lang in UI ? ins.say.lang : st.lang;
    applyChrome();
    ui.caption.textContent = ins.say ? ins.say.text : "";
    ui.caption.classList.toggle("error", ins.severity === "error");
    ui.items.hidden = !(ins.items && ins.items.length > 1);
    ui.items.innerHTML = (ins.items || []).map((i) => `<div><b></b><span></span></div>`).join("");
    [...ui.items.children].forEach((row, i) => { row.children[0].textContent = ins.items[i].label; row.children[1].textContent = ins.items[i].value; });
    ui.extra.innerHTML = "";
    quickReplies(ins.quick_replies);
    renderFlags(ins.flags);
    ui.bar.style.width = ins.progress && ins.progress.total ? `${Math.round((100 * ins.progress.done) / ins.progress.total)}%` : "0";
    ui.input.placeholder = ins.expect === "value" ? "…" : t("placeholder");
    if (ins.say && ins.say.text && ins.kind !== "fill") speak(ins.say.text, ins.say.lang);

    ringTargets = ins.highlight || [];
    if (ins.target) await glideTo(q(ins.target.selector), ins.items && ins.items.length === 1 ? ins.items[0].label : null);
    placeRings();

    if (ins.kind === "fill") {
      const results = await doFills(ins.fills);
      return handle(api(`/api/sessions/${st.session}/report`, { event: "filled", results }));
    }
    if (ins.kind === "click" && ins.click) {
      const el = q(ins.click.selector);
      if (!el || el.disabled) return handle(api(`/api/sessions/${st.session}/report`, { event: "click_failed", text: ins.click.selector }));
      await glideTo(el); await sleep(250);
      st.lastSig = "";
      api(`/api/sessions/${st.session}/report`, { event: "clicked", selector: ins.click.selector }).catch(() => {});
      el.click();
      setTimeout(() => observe(true), 1500); // if the page did not move on, the agent says so
      return;
    }
    if (ins.kind === "map_review" && ins.proposal) renderReview(ins.proposal);
    if (ins.kind === "done") { ui.extra.innerHTML = '<div class="done">✓</div>'; ringTargets = []; placeRings(); }
    if (ins.kind === "wait_user" && ins.state === "submit") watchSubmit();
  }

  async function renderReview(p) {
    if (!st.meta) st.meta = await api(`/api/meta?lang=${st.lang}`).catch(() => null);
    const concepts = (st.meta ? st.meta.concepts : []).filter((c) => c.handling === "agent" || c.handling === "sensitive");
    const rows = [...p.fields.map((f) => ({ ...f, guarded: f.source === "guard" })), ...p.unresolved.map((u) => ({ ...u, concept: "none", confidence: 0 }))];
    const box = document.createElement("div");
    box.innerHTML = `<b>${t("reviewTitle")}</b><table class="review"><tbody></tbody></table>
      <label style="font-size:13px;display:flex;gap:6px;align-items:center;margin:8px 0">${t("service")}
        <select class="svc">${Object.entries(st.meta ? st.meta.services : {}).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}<option value="unknown">—</option></select></label>
      <button class="primary approve">${t("approve")}</button>`;
    const tb = box.querySelector("tbody");
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      const lab = document.createElement("td"); lab.textContent = r.label || r.selector; lab.style.maxWidth = "150px";
      const sel = document.createElement("td");
      const conf = document.createElement("td");
      if (r.guarded) {
        sel.innerHTML = `<span class="lock">🔒 ${t("personOnly")}</span>`;
      } else {
        const s = document.createElement("select"); s.dataset.key = r.key;
        s.innerHTML = `<option value="none">${t("dontFill")}</option>` + concepts.map((c) => `<option value="${c.id}">${c.label}</option>`).join("");
        s.value = r.concept || "none"; sel.appendChild(s);
        conf.innerHTML = r.confidence ? `<span class="conf ${r.confidence < 0.75 ? "low" : ""}">${Math.round(r.confidence * 100)}%</span>` : "";
      }
      tr.append(lab, sel, conf);
      tr.addEventListener("mouseenter", () => { ringTargets = [r.selector]; placeRings(); glideTo(q(r.selector)); });
      tb.appendChild(tr);
    });
    box.querySelector(".svc").value = p.service || "unknown";
    box.querySelector(".approve").addEventListener("click", () => {
      const fields = [...tb.querySelectorAll("select")].map((s) => ({ key: s.dataset.key, concept: s.value }));
      handle(api(`/api/sessions/${st.session}/approve-map`, { fields, service: box.querySelector(".svc").value, approved_by: "operator" }));
    });
    ui.extra.innerHTML = ""; ui.extra.appendChild(box);
  }

  // ------------------------------------------------------------------ conversation
  async function handle(promise) {
    try { const ins = await promise; await render(ins); }
    catch (e) { if (e.code === 410) showNoSession(t("expired")); else if (e.code) ui.caption.textContent = e.message; }
  }
  function reply(text) {
    if (!st.session || !String(text).trim()) return;
    ui.input.value = "";
    return handle(api(`/api/sessions/${st.session}/reply`, { text }));
  }

  async function observe(force) {
    if (!st.session || st.acting) return;
    if (st.observing) { st.observeAgain = true; return; } // never drop a change: look again when free
    const snap = snapshot();
    const sig = signature(snap) + "|" + snap.fields.map((f) => f.value + (f.checked ? "1" : "")).join("|");
    if (!force && sig === st.lastSig) return;
    st.lastSig = sig; st.observing = true;
    let ins = null;
    try { ins = await api(`/api/sessions/${st.session}/observe`, { snapshot: snap }); }
    catch (e) { if (e.code === 410) showNoSession(t("expired")); else if (e.code) ui.caption.textContent = e.message; }
    finally { st.observing = false; }
    if (ins) await render(ins);
    if (st.observeAgain) { st.observeAgain = false; observe(); }
  }

  function watchSubmit() {
    if (st.reported) return;
    const check = () => {
      const ref = document.body.dataset.submittedRef;
      if (ref && !st.reported) { st.reported = true; mo.disconnect(); handle(api(`/api/sessions/${st.session}/report`, { event: "submitted", ref })); }
    };
    const mo = new MutationObserver(check);
    mo.observe(document.body, { attributes: true, attributeFilter: ["data-submitted-ref"] });
    check();
  }

  // Person edits (OTP typed, box ticked, a value changed): tell the agent so it moves on.
  let editTimer = null;
  document.addEventListener("input", (e) => { if (!st.acting && !host.contains(e.target)) { clearTimeout(editTimer); editTimer = setTimeout(() => observe(), 900); } }, true);
  document.addEventListener("change", (e) => { if (!st.acting && !host.contains(e.target)) { clearTimeout(editTimer); editTimer = setTimeout(() => observe(), 500); } }, true);
  // Pages that add or remove fields dynamically.
  let domTimer = null;
  new MutationObserver((muts) => {
    if (st.acting) return;
    if (!muts.some((m) => [...m.addedNodes, ...m.removedNodes].some((n) => n.nodeType === 1 && (n.matches?.("input,select,textarea,form") || n.querySelector?.("input,select,textarea"))))) return;
    clearTimeout(domTimer); domTimer = setTimeout(() => observe(), 800);
  }).observe(document.documentElement, { childList: true, subtree: true });

  // ------------------------------------------------------------------ controls
  ui.send.addEventListener("click", () => reply(ui.input.value));
  ui.input.addEventListener("keydown", (e) => { if (e.key === "Enter") reply(ui.input.value); });
  ui.lang.addEventListener("change", () => reply({ hi: "hindi", ta: "tamil", en: "english" }[ui.lang.value]));
  ui.mute.addEventListener("click", () => { st.muted = !st.muted; localStorage.setItem(K.mute, st.muted ? "1" : "0"); if (st.muted) speechSynthesis.cancel(); applyChrome(); });
  ui.stop.addEventListener("click", () => reply(st.ins && st.ins.stopped ? "continue" : "stop"));
  ui.min.addEventListener("click", () => { st.minimized = !st.minimized; localStorage.setItem(K.min, st.minimized ? "1" : "0"); applyChrome(); });
  root.addEventListener("keydown", (e) => { if (e.key === "Escape") reply("stop"); });

  // Push-to-talk, only when a local speech model is configured on the GB10.
  let rec = null, chunks = [];
  ui.mic.addEventListener("pointerdown", async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      rec = new MediaRecorder(stream); chunks = [];
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((x) => x.stop()); ui.mic.classList.remove("rec");
        const fd = new FormData(); fd.append("lang", st.lang); fd.append("audio", new Blob(chunks, { type: rec.mimeType }), "speech.webm");
        const headers = {}; const token = localStorage.getItem(K.token); if (token) headers["X-Sahayak-Token"] = token;
        const r = await fetch(API + "/api/stt", { method: "POST", body: fd, headers }).then((x) => x.json()).catch(() => null);
        if (r && r.text) { ui.input.value = r.text; reply(r.text); }
      };
      rec.start(); ui.mic.classList.add("rec");
    } catch (e) { setStatus("Microphone not available", "warn"); }
  });
  ui.mic.addEventListener("pointerup", () => rec && rec.state === "recording" && rec.stop());
  ui.mic.addEventListener("pointerleave", () => rec && rec.state === "recording" && rec.stop());

  function showNoSession(msg) {
    ui.caption.textContent = msg || t("noSession");
    ui.quick.innerHTML = ""; ui.items.hidden = true; ui.flags.hidden = true;
    ui.extra.innerHTML = `<a href="${API}/console/" target="_blank" rel="noopener">${t("openConsole")}</a>`;
    pointer.style.opacity = "0";
  }

  // ------------------------------------------------------------------ start
  async function start() {
    (document.body || document.documentElement).appendChild(host);
    applyChrome();
    st.health = await api("/api/health").catch(() => null);
    if (st.health && st.health.providers && st.health.providers.stt) ui.mic.hidden = false;
    applyChrome();
    const fromUrl = new URLSearchParams(location.search).get("sahayak_session");
    if (fromUrl) localStorage.setItem(K.session, fromUrl);
    st.session = localStorage.getItem(K.session);
    if (st.session) {
      const ok = await api(`/api/sessions/${st.session}`).then((s) => { st.lang = s.lang; return true; }).catch(() => false);
      if (!ok) st.session = null;
    }
    if (!st.session) {
      const latest = await api("/api/sessions/latest").catch(() => null);
      if (latest) { st.session = latest.session; st.lang = latest.lang; localStorage.setItem(K.session, st.session); }
    }
    applyChrome();
    if (!st.session) return showNoSession();
    pointer.style.opacity = "1";
    observe(true);
  }
  if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = () => {};
  window.Sahayak = { observe: () => observe(true), reply, snapshot, get state() { return st; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
