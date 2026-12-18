/* "Near a place / near me" search on the room list. */
(function () {
  "use strict";
  var form = document.getElementById("loc-form"); if (!form || !window.GBMS || !GBMS.geo) return;
  var input = document.getElementById("loc-input"), lat = document.getElementById("id_lat"), lng = document.getElementById("id_lng"), near = document.getElementById("id_near");
  function go(la, ln, label) {
    lat.value = (+la).toFixed(5); lng.value = (+ln).toFixed(5); near.value = label || "";
    var page = form.querySelector("[name=page]"); if (page) page.remove();
    form.submit();
  }
  GBMS.geo.bind({ input: input, box: document.getElementById("loc-suggest"), button: document.getElementById("loc-search"),
    onPick: function (r) { go(r.lat, r.lng, r.label.split(",")[0]); } });
  var me = document.getElementById("loc-me");
  if (me) me.addEventListener("click", function () {
    me.disabled = true;
    GBMS.geo.locate().then(function (p) { go(p.lat, p.lng, "My location"); })
      .catch(function () { me.disabled = false; GBMS.toast(GBMS.t("Could not get your location. Allow location access or search for an area."), "warning"); });
  });
  input.addEventListener("input", function () { if (!input.value.trim()) { lat.value = ""; lng.value = ""; near.value = ""; } });
})();
