// Practice-portal behaviour: required-field checks, CAPTCHA, success page with a reference number.
// Sets document.body.dataset.submittedRef so the overlay can confirm the person submitted.
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  function randomCode(n) { const a = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; let s = ""; for (let i = 0; i < n; i++) s += a[Math.floor(Math.random() * a.length)]; return s; }
  window.Portal = {
    initCaptcha() {
      const box = $(".captcha .code"); if (!box) return;
      box.textContent = randomCode(5);
      const r = $("#refreshCaptcha"); if (r) r.addEventListener("click", (e) => { e.preventDefault(); box.textContent = randomCode(5); });
    },
    validate(form) {
      let ok = true;
      form.querySelectorAll("[required]").forEach((el) => {
        const err = el.closest(".field")?.querySelector(".error");
        let bad = el.type === "checkbox" ? !el.checked : el.type === "radio" ? !form.querySelector(`input[name="${el.name}"]:checked`) : !String(el.value).trim();
        if (!bad && el.pattern && el.type !== "radio" && el.type !== "checkbox" && !new RegExp(`^(?:${el.pattern})$`).test(el.value)) bad = true;
        if (err) err.textContent = bad ? (el.dataset.msg || "Please fill this correctly.") : "";
        if (bad) ok = false;
      });
      const cap = $("#captcha, [data-captcha]");
      const code = $(".captcha .code");
      if (cap && code && cap.value.trim().toUpperCase() !== code.textContent) {
        const err = cap.closest(".field")?.querySelector(".error"); if (err) err.textContent = "Code does not match.";
        ok = false;
      }
      return ok;
    },
    succeed(prefix) {
      const ref = `${prefix}-${new Date().getFullYear()}-${Math.floor(100000 + Math.random() * 900000)}`;
      document.querySelectorAll("form, .steps").forEach((f) => (f.style.display = "none"));
      const s = $(".success"); s.style.display = "block"; $(".success .ref").textContent = ref;
      document.body.dataset.submittedRef = ref;
      try { sessionStorage.removeItem("practice-scholarship"); } catch (e) {}
      return ref;
    },
    keep(key, form) { // keep page-1 values when moving between steps, like real portals' drafts
      try {
        const saved = JSON.parse(sessionStorage.getItem(key) || "{}");
        form.querySelectorAll("input,select,textarea").forEach((el) => { if (el.id && saved[el.id] !== undefined && el.type !== "file") el.value = saved[el.id]; });
        form.addEventListener("change", () => {
          const data = {}; form.querySelectorAll("input,select,textarea").forEach((el) => { if (el.id && el.type !== "file" && el.type !== "checkbox") data[el.id] = el.value; });
          sessionStorage.setItem(key, JSON.stringify(Object.assign(saved, data)));
        });
      } catch (e) {}
    },
  };
})();
