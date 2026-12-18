/* Quick "report a problem" popup: pick a tile, optional note, send. */
(function () {
  "use strict";
  var modal = document.getElementById("problem-modal"); if (!modal) return;
  var cat = document.getElementById("pm-category"), desc = document.getElementById("pm-description"), step2 = document.getElementById("pm-step2"), send = document.getElementById("pm-send");
  var touched = false;
  desc.addEventListener("input", function () { touched = true; });
  Array.prototype.forEach.call(modal.querySelectorAll(".quick"), function (q) {
    q.addEventListener("click", function () {
      Array.prototype.forEach.call(modal.querySelectorAll(".quick"), function (o) { o.classList.remove("sel"); });
      q.classList.add("sel"); cat.value = q.dataset.category;
      if (!touched || !desc.value.trim()) { desc.value = q.dataset.preset || ""; touched = false; }
      step2.classList.remove("hidden"); send.disabled = false; desc.focus();
    });
  });
})();
