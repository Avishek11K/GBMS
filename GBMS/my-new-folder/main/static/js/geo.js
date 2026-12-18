/* Location helpers shared by the room form and the room search. Talks only to our own /api/geo/ endpoints. */
(function () {
  "use strict";
  var G = (window.GBMS = window.GBMS || {});
  function getJSON(url) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } }).then(function (r) {
      return r.json().then(function (j) { j._status = r.status; return j; });
    });
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; }

  G.geo = {
    search: function (q) { return getJSON("/api/geo/search/?q=" + encodeURIComponent(q)); },
    reverse: function (lat, lng) { return getJSON("/api/geo/reverse/?lat=" + lat + "&lng=" + lng); },
    locate: function () {
      return new Promise(function (resolve, reject) {
        if (!navigator.geolocation) return reject(new Error("unsupported"));
        navigator.geolocation.getCurrentPosition(function (p) { resolve({ lat: p.coords.latitude, lng: p.coords.longitude }); },
          function (e) { reject(e); }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
      });
    },
    /* Wire an input + results box. opts: {input, box, button, onPick(result)} */
    bind: function (o) {
      var timer, token = 0;
      function close() { o.box.classList.remove("open"); o.box.innerHTML = ""; }
      function show(results, note) {
        o.box.innerHTML = "";
        results.forEach(function (r) {
          var b = el("button"); b.type = "button"; b.appendChild(el("i", "bi bi-geo-alt-fill")); b.appendChild(el("span", "", r.label));
          b.addEventListener("click", function () { close(); o.input.value = r.label.split(",")[0]; o.onPick(r); });
          o.box.appendChild(b);
        });
        if (!results.length) o.box.appendChild(el("div", "none", note || G.t("No match. Try a nearby landmark, or tap the map.")));
        o.box.classList.add("open");
      }
      function run(force) {
        var q = o.input.value.trim(); if (q.length < (force ? 2 : 3)) { close(); return; }
        var my = ++token; o.box.innerHTML = ""; o.box.appendChild(el("div", "none", G.t("Searching…"))); o.box.classList.add("open");
        G.geo.search(q).then(function (j) {
          if (my !== token) return;
          if (j._status === 429) return show([], G.t("Too many searches. Please wait a moment."));
          show(j.results || [], j.partial ? G.t("Online search is unavailable right now. Tap the map instead.") : "");
        }).catch(function () { if (my === token) show([], G.t("Search failed. Check your connection or tap the map.")); });
      }
      o.input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { run(false); }, 450); });
      o.input.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); clearTimeout(timer); run(true); } else if (e.key === "Escape") close(); });
      if (o.button) o.button.addEventListener("click", function () { clearTimeout(timer); run(true); });
      document.addEventListener("click", function (e) { if (!o.box.contains(e.target) && e.target !== o.input) close(); });
    }
  };
})();
