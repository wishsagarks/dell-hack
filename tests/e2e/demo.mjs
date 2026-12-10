// End-to-end run of the three practice portals in a real browser.
// Plays the citizen and the operator: answers Sahayak, does the person-only steps
// (CAPTCHA, OTP, upload, declaration, Submit), approves the unseen form once.
// Writes screenshots and a transcript to tests/e2e/output/.
//
// Usage: server running on :8765 with SAHAYAK_TODAY=2026-12-10, then
//   node tests/e2e/demo.mjs [scholarship|pension|ration|all]
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.SAHAYAK_URL || "http://127.0.0.1:8765";
const OUT = path.join(path.dirname(new URL(import.meta.url).pathname), "output");
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const which = process.argv[2] || "all";
const SHOTS = process.env.SHOTS !== "0";

const transcript = [];
const log = (s) => { transcript.push(s); console.log(s); };

async function api(p, body) {
  const r = await fetch(BASE + p, { method: body ? "POST" : "GET", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) throw new Error(`${p}: ${r.status} ${await r.text()}`);
  return r.json();
}

const current = (page) => page.evaluate(() => {
  const s = window.Sahayak && window.Sahayak.state;
  const i = s && s.ins;
  return i ? { kind: i.kind, state: i.state, text: i.say && i.say.text, target: i.target && i.target.selector, key: (i.state || "") + "|" + (i.say && i.say.text) + "|" + (i.progress && i.progress.done) } : null;
});

async function waitNext(page, lastKey, timeout = 15000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const c = await current(page).catch(() => null);
    if (c && c.key !== lastKey && c.kind !== "fill" && c.kind !== "click") return c;
    await page.waitForTimeout(150);
  }
  throw new Error("Sahayak did not respond; last=" + lastKey);
}

async function quick(page, label) {
  const buttons = page.locator("#sahayak-host .quick button");
  if (label) await buttons.filter({ hasText: label }).first().click();
  else await buttons.first().click();
}

async function personAction(page, target) {
  const el = page.locator(target).first();
  const type = await el.evaluate((e) => e.type).catch(() => "");
  if (type === "file") {
    await el.setInputFiles({ name: "income-certificate.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 practice") });
    return "chose the file";
  }
  if (type === "checkbox") { await el.check(); return "ticked the declaration"; }
  if (target === "#otp") {
    await page.click("#sendOtp"); await page.fill("#otp", "123456"); return "typed the OTP";
  }
  if (target === "#captcha" || target === "#f13") {
    const code = await page.locator(".captcha .code").first().textContent();
    await el.fill(code.trim()); return "typed the CAPTCHA";
  }
  return null;
}

async function run(browser, name, applicant, lang, url, answers = {}) {
  log(`\n=== ${name}: ${applicant} (${lang}) ===`);
  const s = await api("/api/sessions", { applicant_id: applicant, lang });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(`${BASE}${url}?sahayak_session=${s.session}`);
  let c = await waitNext(page, null);
  let step = 0;
  for (let guard = 0; guard < 80; guard++) {
    step++;
    log(`[${c.state}] ${c.text}`);
    if (SHOTS && (step <= 3 || ["map_review", "submit", "done", "name_choice", "value", "eligibility"].includes(c.state))) {
      await page.screenshot({ path: path.join(OUT, `${name}-${String(step).padStart(2, "0")}-${c.state}.png`) });
    }
    if (c.kind === "done") break;
    const key = c.key;
    if (c.state === "map_review") {
      log("  operator: approves Sahayak's reading of the form");
      await page.locator("#sahayak-host .approve").click();
    } else if (c.state === "value") {
      const a = answers[c.target] || "skip";
      log(`  person says: ${a}`);
      await page.locator("#sahayak-host .say").fill(a);
      await page.locator("#sahayak-host .say").press("Enter");
    } else if (c.state === "user") {
      const did = await personAction(page, c.target);
      log(`  person ${did || "says done"}`);
      if (!did) await quick(page);
    } else if (c.state === "submit") {
      log("  person checks the form and presses Submit");
      await page.waitForTimeout(400);
      await page.locator(c.target).click();
    } else if (c.state === "next" || c.state === "navigating") {
      log("  person: yes");
      await quick(page);
      await page.waitForLoadState("load");
    } else {
      log("  person: yes");
      await quick(page);
    }
    c = await waitNext(page, key, 20000);
  }
  if (SHOTS) await page.screenshot({ path: path.join(OUT, `${name}-final.png`), fullPage: true });
  const audit = await api(`/api/audit?session=${s.session}&limit=500`);
  const events = audit.map((a) => a.event);
  log(`audit events: ${[...new Set(events)].join(", ")}`);
  if (errors.length) log(`PAGE ERRORS: ${errors.join(" | ")}`);
  const submitted = events.includes("submitted_by_person");
  await page.close();
  return { name, submitted, errors, events };
}

const browser = await chromium.launch();
const results = [];
try {
  if (which === "all" || which === "scholarship")
    results.push(await run(browser, "scholarship", "sample-priya", "hi", "/portals/scholarship/step1.html"));
  if (which === "all" || which === "pension")
    results.push(await run(browser, "pension", "sample-ramesh", "hi", "/portals/pension/index.html"));
  if (which === "all" || which === "ration")
    results.push(await run(browser, "ration", "sample-lakshmi", "ta", "/portals/ration/index.html", { "#f2": "முருகன்", "#f12": "skip" }));
} finally {
  await browser.close();
  fs.writeFileSync(path.join(OUT, "transcript.txt"), transcript.join("\n") + "\n");
}
const failed = results.filter((r) => !r.submitted || r.errors.length);
console.log(`\n${results.length - failed.length}/${results.length} flows submitted cleanly`);
process.exit(failed.length ? 1 : 0);
