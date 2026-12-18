/* Apply the saved (or OS) colour theme before first paint. Loaded blocking in <head>. */
(function () {
  var t = null;
  try { t = localStorage.getItem("gbms-theme"); } catch (e) {}
  if (t !== "dark" && t !== "light") t = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
})();
