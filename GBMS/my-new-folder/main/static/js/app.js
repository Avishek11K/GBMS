/* GBMS global UI behaviour. No inline JS anywhere (CSP-friendly). */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var csrf = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  window.GBMS = window.GBMS || {}; window.GBMS.csrf = csrf;
  var I18N = {}; try { I18N = JSON.parse(document.getElementById("i18n-data").textContent); } catch (e) {}
  window.GBMS.t = function (k) { return I18N[k] || k; };
  var tr = window.GBMS.t; window.GBMS.$ = $; window.GBMS.$$ = $$;

  // light / dark theme
  $$("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("gbms-theme", next); } catch (e) {}
    });
  });

  // mobile drawer
  $$("[data-nav-toggle]").forEach(function (b) {
    b.addEventListener("click", function (e) { e.preventDefault(); document.body.classList.toggle("nav-open"); });
  });
  var scrim = $(".scrim");
  if (scrim) scrim.addEventListener("click", function () { document.body.classList.remove("nav-open"); });

  // dropdowns
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-dropdown]");
    $$(".dropdown.open").forEach(function (d) { if (!t || d !== t.closest(".dropdown")) d.classList.remove("open"); });
    if (t) { var d = t.closest(".dropdown"); d.classList.toggle("open"); }
  });

  // modals
  function openModal(id) { var m = document.getElementById(id); if (m) { m.classList.add("open"); var f = m.querySelector("textarea,input:not([type=hidden]),button.quick"); if (f) setTimeout(function () { f.focus(); }, 50); } }
  function closeModals() { $$(".modal.open").forEach(function (m) { m.classList.remove("open"); }); }
  window.GBMS.openModal = openModal;
  document.addEventListener("click", function (e) {
    var o = e.target.closest("[data-modal-open]"); if (o) { e.preventDefault(); openModal(o.getAttribute("data-modal-open")); return; }
    if (e.target.closest("[data-modal-close]") || (e.target.classList && e.target.classList.contains("modal"))) closeModals();
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") { closeModals(); closeLightbox(); document.body.classList.remove("nav-open"); } });

  // confirm before destructive actions
  document.addEventListener("submit", function (e) {
    var msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // prevent double submits
  document.addEventListener("submit", function (e) {
    if (e.defaultPrevented) return;
    var btn = e.target.querySelector("button[type=submit]:not([data-keep])");
    if (btn && !e.target.hasAttribute("data-multi")) setTimeout(function () { btn.disabled = true; btn.dataset.t = btn.innerHTML; btn.innerHTML = '<i class="bi bi-arrow-repeat"></i> ' + window.GBMS.t("Please wait..."); }, 0);
  });
  window.addEventListener("pageshow", function (e) { if (e.persisted) $$("button[type=submit][disabled]").forEach(function (b) { b.disabled = false; if (b.dataset.t) b.innerHTML = b.dataset.t; }); });

  // show/hide password
  $$("[data-toggle-password]").forEach(function (b) {
    b.addEventListener("click", function () {
      var i = document.getElementById(b.getAttribute("data-toggle-password")); if (!i) return;
      var show = i.type === "password"; i.type = show ? "text" : "password";
      b.innerHTML = show ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
    });
  });

  // image preview for inputs with data-preview="#target"
  $$("input[type=file][data-preview]").forEach(function (inp) {
    inp.addEventListener("change", function () {
      var box = $(inp.getAttribute("data-preview")); if (!box) return;
      box.innerHTML = "";
      Array.prototype.forEach.call(inp.files, function (f) {
        if (!/^image\//.test(f.type)) return;
        var d = document.createElement("div"); d.className = "thumb";
        var im = document.createElement("img"); im.src = URL.createObjectURL(f); im.alt = ""; d.appendChild(im); box.appendChild(d);
      });
    });
  });
  // single-avatar preview
  $$("input[type=file][data-avatar]").forEach(function (inp) {
    inp.addEventListener("change", function () {
      var f = inp.files[0]; var t = $(inp.getAttribute("data-avatar")); if (!f || !t) return;
      t.innerHTML = ""; var im = document.createElement("img"); im.src = URL.createObjectURL(f); im.alt = ""; t.appendChild(im);
    });
  });

  // copy to clipboard
  $$("[data-copy]").forEach(function (b) {
    b.addEventListener("click", function () {
      var txt = b.getAttribute("data-copy");
      (navigator.clipboard ? navigator.clipboard.writeText(txt) : Promise.reject()).then(function () { toast(tr("Copied: ") + txt, "success"); }, function () { toast(txt, "info"); });
    });
  });

  // print
  $$("[data-print]").forEach(function (b) { b.addEventListener("click", function () { window.print(); }); });

  // favourite (heart) without page reload
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-fav]"); if (!b) return;
    e.preventDefault();
    fetch(b.getAttribute("data-fav"), { method: "POST", headers: { "X-CSRFToken": csrf, "X-Requested-With": "fetch" }, credentials: "same-origin" })
      .then(function (r) { if (r.status === 403 || r.redirected) { location.href = "/login/?next=" + encodeURIComponent(location.pathname); return null; } return r.json(); })
      .then(function (j) { if (!j) return; b.classList.toggle("on", j.saved); var i = b.querySelector("i"); if (i) i.className = j.saved ? "bi bi-heart-fill" : "bi bi-heart"; toast(j.saved ? tr("Saved to your list") : tr("Removed from saved"), "info"); });
  });

  // lightbox
  var lb = $("#lightbox");
  function closeLightbox() { if (lb) lb.classList.remove("open"); }
  document.addEventListener("click", function (e) {
    var im = e.target.closest("[data-zoom]");
    if (im && lb) { lb.querySelector("img").src = im.getAttribute("data-zoom"); lb.classList.add("open"); }
    else if (lb && e.target.closest("#lightbox")) closeLightbox();
  });

  // toast helper (also used by notify.js)
  function toast(msg, kind, href, title) {
    var box = $("#flash"); if (!box) return;
    var t = document.createElement("div"); t.className = "toast " + (kind || "info");
    var icons = { success: "bi-check-circle-fill", error: "bi-x-octagon-fill", warning: "bi-exclamation-triangle-fill", info: "bi-info-circle-fill" };
    var ic = document.createElement("i"); ic.className = "bi " + (icons[kind] || icons.info);
    var wrap = href ? document.createElement("a") : document.createElement("div"); if (href) wrap.href = href;
    if (title) { var b = document.createElement("b"); b.textContent = title; wrap.appendChild(b); }
    var s = document.createElement("span"); s.textContent = msg; wrap.appendChild(s);
    var x = document.createElement("button"); x.className = "x"; x.type = "button"; x.setAttribute("aria-label", tr("Dismiss")); x.innerHTML = "&times;";
    x.addEventListener("click", function () { t.remove(); });
    t.appendChild(ic); t.appendChild(wrap); t.appendChild(x); box.appendChild(t);
    setTimeout(function () { t.remove(); }, 6500);
  }
  window.GBMS.toast = toast;
  $$(".toast[data-auto]").forEach(function (t) { setTimeout(function () { t.remove(); }, 6500); });
  $$(".toast .x").forEach(function (x) { x.addEventListener("click", function () { x.closest(".toast").remove(); }); });

  // auto-grow textarea
  $$("textarea[data-autogrow]").forEach(function (ta) {
    ta.addEventListener("input", function () { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 120) + "px"; });
  });
})();
