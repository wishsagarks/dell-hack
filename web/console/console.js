// Operator console: citizens, documents, eligibility checks, starting a guided session, audit log.
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const K = { session: "sahayak.session", token: "sahayak.token" };
  const st = { meta: null, citizens: [], current: null, health: null };

  async function api(path, body, method) {
    const headers = { "Content-Type": "application/json" };
    const tok = localStorage.getItem(K.token);
    if (tok) headers["X-Sahayak-Token"] = tok;
    const res = await fetch(path, { method: method || (body ? "POST" : "GET"), headers, body: body ? JSON.stringify(body) : undefined });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.message || (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) || res.statusText), { code: res.status });
    return data;
  }
  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); kids.forEach((k) => e.append(k)); return e; };

  async function loadHealth() {
    try {
      st.health = await api("/api/health");
      const p = st.health.providers;
      const models = ["rules + ontology", p.llm && "local LLM", p.vlm && "vision", p.stt && "speech"].filter(Boolean).join(" · ");
      $("#health").textContent = `● ${p.mode === "local-only" ? "Local only" : "Remote models allowed"} · ${models}`;
      $("#health").classList.toggle("bad", p.mode !== "local-only");
      $("#tokenBox").hidden = !st.health.token_required;
    } catch (e) { $("#health").textContent = "Server not reachable"; $("#health").classList.add("bad"); }
  }

  async function loadCitizens(selectId) {
    try { st.citizens = await api("/api/applicants"); }
    catch (e) { if (e.code === 401) { $("#tokenBox").hidden = false; } return; }
    const ul = $("#citizenList"); ul.innerHTML = "";
    st.citizens.forEach((c) => {
      const b = el("button", { type: "button" }, el("b", { textContent: c.name }), el("small", { textContent: `${c.documents.length} documents · ${{ hi: "हिंदी", ta: "தமிழ்", en: "English" }[c.lang] || c.lang}${c.sample ? " · sample" : ""}` }));
      b.addEventListener("click", () => select(c.id));
      if (st.current && st.current.id === c.id) b.classList.add("on");
      ul.append(el("li", {}, b));
    });
    if (selectId) select(selectId);
  }

  async function loadMaps() {
    const maps = await api("/api/maps").catch(() => []);
    const ul = $("#mapList"); ul.innerHTML = "";
    maps.forEach((m) => {
      const li = el("li", {}, el("span", { textContent: `${m.learned ? "Learned: " : ""}${m.portal.replace(/^learned:/, "")} · ${m.screen} (${m.fields} fields)` }));
      if (m.learned) {
        const b = el("button", { type: "button", textContent: "Forget" });
        b.addEventListener("click", async () => { if (confirm("Forget this learned form map?")) { await api(`/api/maps/${encodeURIComponent(m.portal)}`, null, "DELETE"); loadMaps(); } });
        li.append(b);
      }
      ul.append(li);
    });
  }

  async function select(id) {
    const c = st.citizens.find((x) => x.id === id);
    if (!c) return;
    st.current = c;
    [...document.querySelectorAll("#citizenList button")].forEach((b, i) => b.classList.toggle("on", st.citizens[i].id === id));
    $("#emptyState").hidden = true; $("#citizen").hidden = false;
    $("#cName").textContent = c.name;
    $("#cMeta").textContent = `${c.sample ? "Sample citizen (fictional data) · " : ""}ID ${c.id}`;
    $("#sessionLang").value = c.lang in { hi: 1, ta: 1, en: 1 } ? c.lang : "hi";
    renderDocs(c);
    await Promise.all([loadPreview(), loadAudit()]);
  }

  function renderDocs(c) {
    const ul = $("#docs"); ul.innerHTML = "";
    if (!c.documents.length) ul.append(el("li", { className: "muted", textContent: "No documents yet." }));
    c.documents.forEach((d) => {
      const del = el("button", { type: "button", textContent: "Remove" });
      del.addEventListener("click", async () => {
        if (!confirm(`Remove ${d.label}?`)) return;
        const upd = await api(`/api/applicants/${c.id}/documents/${d.id}`, null, "DELETE");
        Object.assign(c, upd); renderDocs(c); loadPreview(); loadCitizens();
      });
      ul.append(el("li", {}, el("span", { textContent: `${d.label}${d.issued_on ? ` · issued ${d.issued_on}` : ""} · ${d.source}` }), del));
    });
  }

  async function loadPreview() {
    if (!st.current) return;
    const svc = $("#previewService").value;
    const p = await api(`/api/applicants/${st.current.id}/preview?service=${svc}&lang=en`).catch((e) => ({ flags: [{ severity: "error", text: e.message }], facts: [] }));
    const box = $("#flags"); box.innerHTML = "";
    const shown = p.flags.filter((f) => f.severity !== "info");
    if (!shown.length) box.append(el("div", { className: "flag ok", textContent: "All checks passed for this service." }));
    shown.forEach((f) => box.append(el("div", { className: `flag ${f.severity}`, textContent: f.text })));
    const tb = $("#facts"); tb.innerHTML = "";
    p.facts.forEach((f) => tb.append(el("tr", {}, el("td", { textContent: f.label }), el("td", { textContent: f.value }), el("td", { textContent: f.source }))));
  }

  async function loadAudit() {
    if (!st.current) return;
    const rows = await api(`/api/audit?applicant=${st.current.id}&limit=60`).catch(() => []);
    const ol = $("#audit"); ol.innerHTML = "";
    rows.forEach((r) => {
      const time = new Date(r.ts * 1000).toLocaleTimeString();
      const detail = Object.entries(r.data || {}).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" ");
      ol.append(el("li", {}, `${time} `, el("span", { className: "ev", textContent: r.event }), ` ${detail}`));
    });
  }

  // ---------- documents form
  function renderDocFields() {
    const type = $("#docType").value;
    const box = $("#docFields"); box.innerHTML = "";
    const fields = [...(st.meta.documents[type]?.fields || [])];
    if (!["aadhaar", "bank_passbook", "contact"].includes(type)) fields.unshift({ concept: "doc.name", label: "Name printed on document" });
    fields.forEach((f) => box.append(el("label", {}, f.label, el("input", { name: f.concept, autocomplete: "off" }))));
  }

  $("#addDoc").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const fields = {};
    for (const [k, v] of fd.entries()) if (!["type", "issued_on"].includes(k) && String(v).trim()) fields[k] = String(v).trim();
    const msg = $("#docMsg");
    try {
      const upd = await api(`/api/applicants/${st.current.id}/documents`, { type: fd.get("type"), fields, issued_on: fd.get("issued_on") || null });
      Object.assign(st.current, upd); renderDocs(st.current); renderDocFields(); e.target.reset(); renderDocFields();
      msg.className = "msg ok"; msg.textContent = "Saved."; loadPreview(); loadAudit(); loadCitizens();
    } catch (err) { msg.className = "msg"; msg.textContent = err.message; }
  });

  $("#docPhoto").addEventListener("change", async (e) => {
    const file = e.target.files[0]; if (!file) return;
    const fd = new FormData(); fd.append("doc_type", $("#docType").value); fd.append("file", file);
    const headers = {}; const tok = localStorage.getItem(K.token); if (tok) headers["X-Sahayak-Token"] = tok;
    const msg = $("#docMsg"); msg.className = "msg ok"; msg.textContent = "Reading the photo on this computer…";
    const res = await fetch(`/api/applicants/${st.current.id}/documents/scan`, { method: "POST", body: fd, headers });
    const data = await res.json().catch(() => ({}));
    e.target.value = "";
    if (!res.ok) { msg.className = "msg"; msg.textContent = data.detail || data.message || "Could not read the photo."; return; }
    Object.entries(data.fields).forEach(([k, v]) => { const inp = $(`#docFields input[name="${CSS.escape(k)}"]`); if (inp) inp.value = v; });
    if (data.issued_on) $("#addDoc [name=issued_on]").value = data.issued_on;
    msg.textContent = "Check every value against the document, then save.";
  });

  // ---------- citizens
  $("#addCitizenBtn").addEventListener("click", () => { $("#addCitizen").hidden = false; $("#addCitizen [name=name]").focus(); });
  $("#cancelAdd").addEventListener("click", () => { $("#addCitizen").hidden = true; });
  $("#addCitizen").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const contact = {}; if (fd.get("mobile")) contact["person.mobile"] = fd.get("mobile");
    try {
      const c = await api("/api/applicants", { name: fd.get("name"), lang: fd.get("lang"), contact });
      e.target.reset(); e.target.hidden = true; await loadCitizens(c.id);
    } catch (err) { $("#addMsg").textContent = err.message; }
  });
  $("#forgetBtn").addEventListener("click", async () => {
    if (!st.current) return;
    if (!confirm(`Delete ${st.current.name} and all their documents from this computer? The audit log keeps only that something happened.`)) return;
    await api(`/api/applicants/${st.current.id}`, null, "DELETE");
    localStorage.removeItem(K.session);
    st.current = null; $("#citizen").hidden = true; $("#emptyState").hidden = false; loadCitizens();
  });

  // ---------- sessions
  document.querySelectorAll("[data-portal]").forEach((b) => b.addEventListener("click", async () => {
    if (!st.current) return;
    try {
      const s = await api("/api/sessions", { applicant_id: st.current.id, lang: $("#sessionLang").value });
      localStorage.setItem(K.session, s.session);
      $("#sessionInfo").textContent = `Session started for ${s.applicant.name}. The form opens in a new tab; Sahayak appears at the bottom right.`;
      try { sessionStorage.clear(); } catch (e) {}
      window.open(`${b.dataset.portal}?sahayak_session=${s.session}`, "_blank", "noopener");
      setTimeout(loadAudit, 1500);
    } catch (err) { $("#sessionInfo").textContent = err.message; }
  }));
  $("#previewService").addEventListener("change", loadPreview);
  $("#docType").addEventListener("change", renderDocFields);
  $("#token").addEventListener("change", (e) => { localStorage.setItem(K.token, e.target.value); loadCitizens(); });

  async function init() {
    await loadHealth();
    st.meta = await api("/api/meta?lang=en").catch(() => null);
    if (st.meta) {
      Object.entries(st.meta.documents).filter(([k]) => k !== "contact").forEach(([k, v]) => $("#docType").append(el("option", { value: k, textContent: v.label })));
      renderDocFields();
    }
    await loadCitizens();
    loadMaps();
    setInterval(() => { if (!document.hidden) { loadAudit(); loadMaps(); } }, 5000);
  }
  init();
})();
