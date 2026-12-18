/* Live notifications + chat alerts over one WebSocket per tab. */
(function () {
  "use strict";
  if (!document.body.hasAttribute("data-live")) return;
  var G = window.GBMS, retry = 0;
  function bump(sel, delta) {
    G.$$(sel).forEach(function (el) {
      var n = (parseInt(el.textContent, 10) || 0) + delta;
      el.textContent = n > 99 ? "99+" : n; el.classList.remove("hidden");
    });
  }
  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    var ws = new WebSocket(proto + location.host + "/ws/notify/");
    ws.onopen = function () { retry = 0; };
    ws.onmessage = function (e) {
      var d; try { d = JSON.parse(e.data); } catch (_) { return; }
      if (d.type === "notify") { G.toast(d.body, "info", d.url, d.title); bump("[data-badge=notif]", 1); }
      else if (d.type === "chat_alert") {
        if (location.pathname === d.url) return;
        G.toast(d.body, "info", d.url, G.t("Message from ") + d.from); bump("[data-badge=chat]", 1);
      }
    };
    ws.onclose = function (e) {
      if (e.code === 4401) return;
      retry = Math.min(retry + 1, 6); setTimeout(connect, 1000 * Math.pow(2, retry));
    };
  }
  connect();
})();
