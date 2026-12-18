/* Auto-continue to the payment gateway (the visible button is the fallback). */
(function () {
  var f = document.getElementById("gw-form");
  if (f) setTimeout(function () { f.submit(); }, 500);
})();
