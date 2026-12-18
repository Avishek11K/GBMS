/* Leaflet + OpenStreetMap. Modes: browse (search results) | detail (one pin) | picker (landlord sets the room location). */
(function () {
  "use strict";
  var el = document.getElementById("map"); if (!el || typeof L === "undefined") return;
  var G = window.GBMS, mode = el.dataset.mode || "browse";
  function json(id) { var n = document.getElementById(id); return n ? JSON.parse(n.textContent) : null; }
  var rooms = json("map-data") || [], center = json("map-center");
  var KTM = [27.7172, 85.324];
  var map = L.map(el, { scrollWheelZoom: false }).setView(KTM, 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
  map.on("focus", function () { map.scrollWheelZoom.enable(); }); map.on("blur", function () { map.scrollWheelZoom.disable(); });
  function money(n) { return G.t("Rs.") + " " + Number(n).toLocaleString("en-IN"); }
  function pin(r) {
    var cls = /^[a-z]+$/.test(r.status) ? r.status : "available";
    return L.divIcon({ className: "", html: '<div class="pin pin-' + cls + '">' + Number(r.price).toLocaleString("en-IN") + "</div>", iconSize: [60, 26], iconAnchor: [30, 26], popupAnchor: [0, -24] });
  }
  function popup(r) {
    var d = document.createElement("div"); d.className = "map-pop";
    if (r.img) { var im = document.createElement("img"); im.src = r.img; im.alt = ""; d.appendChild(im); }
    var a = document.createElement("a"); a.href = r.url; var b = document.createElement("b"); b.textContent = r.title; a.appendChild(b); d.appendChild(a);
    var p = document.createElement("div"); p.textContent = money(r.price) + " " + G.t("/ month") + " · " + r.statusLabel; d.appendChild(p);
    var ad = document.createElement("div"); ad.className = "small muted"; ad.textContent = r.address + (r.dist != null ? " · " + r.dist + " " + G.t("km away") : ""); d.appendChild(ad);
    return d;
  }
  function mePin() { return L.divIcon({ className: "", html: '<div class="pin pin-me"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }); }

  if (mode === "picker") {
    var lat = document.getElementById("id_latitude"), lng = document.getElementById("id_longitude"), marker, rTimer;
    var addr = document.getElementById("id_address"), city = document.getElementById("id_city"), status = document.getElementById("map-status");
    if (addr) addr.addEventListener("input", function () { addr.removeAttribute("data-auto"); });
    if (city) city.addEventListener("input", function () { city.removeAttribute("data-auto"); });
    function setStatus(t, ok) { if (status) { status.textContent = t; status.className = "map-hint" + (ok ? " ok" : ""); } }
    function autofill(ll) {
      clearTimeout(rTimer);
      rTimer = setTimeout(function () {
        G.geo.reverse(ll.lat, ll.lng).then(function (j) {
          var r = j && j.result; if (!r) return;
          if (addr && (!addr.value || addr.hasAttribute("data-auto"))) { addr.value = r.address || ""; addr.setAttribute("data-auto", "1"); }
          if (city && (!city.value || city.hasAttribute("data-auto"))) { city.value = r.city || ""; city.setAttribute("data-auto", "1"); }
          setStatus(G.t("Pin set near ") + (r.label || r.address || "selected spot").split(",").slice(0, 3).join(","), true);
        }).catch(function () {});
      }, 500);
    }
    function place(ll, zoom, noFill) {
      lat.value = ll.lat.toFixed(6); lng.value = ll.lng.toFixed(6);
      if (marker) marker.setLatLng(ll); else { marker = L.marker(ll, { draggable: true }).addTo(map); marker.on("dragend", function () { place(marker.getLatLng()); }); }
      if (zoom) map.setView(ll, zoom); else map.panTo(ll);
      setStatus(G.t("Pin set. Drag the pin to fine-tune."), true);
      if (!noFill) autofill(ll);
    }
    if (lat.value && lng.value) place({ lat: parseFloat(lat.value), lng: parseFloat(lng.value) }, 16, true);
    map.on("click", function (e) { place(e.latlng); });
    var me = document.getElementById("locate-me");
    if (me) me.addEventListener("click", function () {
      G.geo.locate().then(function (p) { place(p, 17); }).catch(function () { G.toast(G.t("Could not get your location. Search for it or tap the map."), "warning"); });
    });
    G.geo.bind({ input: document.getElementById("map-search"), box: document.getElementById("map-suggest"), button: document.getElementById("map-search-btn"),
      onPick: function (r) { place({ lat: r.lat, lng: r.lng }, 16); } });
  } else {
    var pts = [];
    rooms.forEach(function (r) {
      if (r.lat == null || r.lng == null) return;
      L.marker([r.lat, r.lng], { icon: pin(r) }).addTo(map).bindPopup(popup(r)); pts.push([r.lat, r.lng]);
    });
    var fitted = false;
    if (center) {
      L.marker([center.lat, center.lng], { icon: mePin(), interactive: false }).addTo(map);
      var circle = L.circle([center.lat, center.lng], { radius: center.radius * 1000, color: "#0f766e", weight: 1.5, fillColor: "#0f766e", fillOpacity: .06 }).addTo(map);
      map.fitBounds(circle.getBounds(), { padding: [20, 20] }); fitted = true;
    } else if (pts.length === 1) { map.setView(pts[0], 16); fitted = true; }
    else if (pts.length) { map.fitBounds(pts, { padding: [40, 40], maxZoom: 15 }); fitted = true; }
    var btn = document.getElementById("map-search-area");
    if (btn && mode === "browse") {
      var ready = false; setTimeout(function () { ready = true; }, 900);
      map.on("moveend", function () { if (ready) btn.classList.add("show"); });
      btn.addEventListener("click", function () {
        var c = map.getCenter(), b = map.getBounds(), km = Math.max(1, Math.min(50, Math.ceil(c.distanceTo(b.getNorthEast()) / 1000)));
        var q = new URLSearchParams(location.search); q.delete("page"); q.set("view", "map");
        q.set("lat", c.lat.toFixed(5)); q.set("lng", c.lng.toFixed(5)); q.set("near", "Map area");
        var allowed = [1, 2, 5, 10, 25, 50], r = allowed.find(function (x) { return x >= km; }) || 50; q.set("radius", r);
        location.search = q.toString();
      });
    }
  }
  setTimeout(function () { map.invalidateSize(); }, 250);
})();
