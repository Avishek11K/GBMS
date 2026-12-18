/* Realtime chat thread. Uses textContent everywhere (no HTML injection). */
(function () {
  "use strict";
  var root = document.getElementById("chat"); if (!root) return;
  var me = parseInt(root.dataset.me, 10), conv = root.dataset.conv, canSend = root.dataset.canSend === "1";
  var log = document.getElementById("chat-log"), form = document.getElementById("chat-form");
  var input = document.getElementById("chat-input"), typing = document.getElementById("typing"), conn = document.getElementById("conn");
  var ws, retry = 0, seen = {}, typingTimer, lastTyping = 0;
  function bottom() { log.scrollTop = log.scrollHeight; }
  bottom();
  Array.prototype.forEach.call(log.querySelectorAll("[data-id]"), function (n) { seen[n.dataset.id] = n; });

  function bubble(m) {
    if (seen[m.id]) return;
    var b = document.createElement("div"); b.className = "bubble" + (m.sender === me ? " me" : ""); b.dataset.id = m.id;
    var t = document.createElement("span"); t.textContent = m.body; b.appendChild(t);
    var ts = document.createElement("span"); ts.className = "ts"; ts.textContent = m.ts;
    if (m.sender === me) { var k = document.createElement("i"); k.className = "bi bi-check2 tick"; ts.appendChild(k); }
    b.appendChild(ts); log.appendChild(b); seen[m.id] = b; bottom();
  }
  function status(ok) { conn.textContent = ok ? window.GBMS.t("Live") : window.GBMS.t("Reconnecting..."); conn.className = "conn" + (ok ? " ok" : ""); }
  function send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); }

  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    ws = new WebSocket(proto + location.host + "/ws/chat/" + conv + "/");
    ws.onopen = function () { retry = 0; status(true); send({ type: "read" }); };
    ws.onmessage = function (e) {
      var d; try { d = JSON.parse(e.data); } catch (_) { return; }
      if (d.type === "message") {
        bubble(d);
        if (d.sender !== me) { typing.textContent = ""; if (!document.hidden) send({ type: "read" }); }
      } else if (d.type === "read" && d.by !== me) {
        d.ids.forEach(function (id) { var n = seen[id]; if (n) { var k = n.querySelector(".tick"); if (k) { k.className = "bi bi-check2-all tick read"; } } });
      } else if (d.type === "typing" && d.by !== me) {
        typing.textContent = window.GBMS.t("typing..."); clearTimeout(typingTimer); typingTimer = setTimeout(function () { typing.textContent = ""; }, 2000);
      } else if (d.type === "error") { window.GBMS.toast(window.GBMS.t("This room is now fixed with another tenant. Messaging is closed."), "error"); }
    };
    ws.onclose = function (e) {
      status(false); if (e.code === 4401 || e.code === 4403) { conn.textContent = window.GBMS.t("No access"); return; }
      retry = Math.min(retry + 1, 6); setTimeout(connect, 800 * Math.pow(2, retry));
    };
  }
  connect();
  document.addEventListener("visibilitychange", function () { if (!document.hidden) send({ type: "read" }); });

  if (form && canSend) {
    form.addEventListener("submit", function (e) {
      e.preventDefault(); var body = input.value.trim(); if (!body) return;
      if (!ws || ws.readyState !== 1) { window.GBMS.toast(window.GBMS.t("Reconnecting, please try again in a moment."), "warning"); return; }
      send({ type: "message", body: body }); input.value = ""; input.style.height = "auto"; input.focus();
    });
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
    input.addEventListener("input", function () { var n = Date.now(); if (n - lastTyping > 1200) { lastTyping = n; send({ type: "typing" }); } });
  }
})();
