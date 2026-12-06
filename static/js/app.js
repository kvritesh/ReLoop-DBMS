// ReLoop - small progressive enhancements. Every page works without JavaScript.
(function () {
  "use strict";

  // Confirm destructive form submissions.
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    var msg = form.getAttribute("data-confirm");
    var btn = ev.submitter;
    if (btn && btn.getAttribute("data-confirm-click")) msg = btn.getAttribute("data-confirm-click");
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  // Mobile navigation toggle.
  var toggle = document.querySelector("[data-toggle-nav]");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var nav = document.getElementById("nav");
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // New-request form: dynamic lines + live availability per event window.
  var form = document.getElementById("request-form");
  if (!form) return;
  var lines = document.getElementById("lines");
  var eventSelect = document.getElementById("event-select");
  var requester = document.getElementById("requester-select");
  var hint = document.getElementById("window-hint");
  var baseUrl = form.getAttribute("data-availability-url").replace(/0$/, "");
  var free = null;

  function refreshLine(tr) {
    var sel = tr.querySelector(".res-select");
    var qty = parseInt(tr.querySelector("input[name=qty]").value || "0", 10);
    var cell = tr.querySelector(".free-cell");
    if (!sel.value || !free) { cell.textContent = "-"; cell.className = "free-cell muted"; return; }
    var n = free[sel.value] || 0;
    cell.textContent = n + " free" + (qty > n ? " - short by " + (qty - n) : "");
    cell.className = "free-cell " + (qty > n ? "free-low" : "free-ok");
  }
  function refreshAll() { lines.querySelectorAll("tr.line").forEach(refreshLine); }

  function loadAvailability() {
    free = null;
    if (!eventSelect.value) { refreshAll(); return; }
    var opt = eventSelect.options[eventSelect.selectedIndex];
    if (requester && !requester.value && opt.dataset.organizer) requester.value = opt.dataset.organizer;
    fetch(baseUrl + eventSelect.value, { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        free = data.free;
        hint.textContent = "Showing units free between " + data.start + " and " + data.end + ".";
        refreshAll();
      })
      .catch(function () { hint.textContent = "Could not load availability; you can still submit."; });
  }

  eventSelect.addEventListener("change", loadAvailability);
  lines.addEventListener("change", function (e) { var tr = e.target.closest("tr.line"); if (tr) refreshLine(tr); });
  lines.addEventListener("input", function (e) { var tr = e.target.closest("tr.line"); if (tr) refreshLine(tr); });
  lines.addEventListener("click", function (e) {
    if (!e.target.matches("[data-remove-line]")) return;
    var rows = lines.querySelectorAll("tr.line");
    var tr = e.target.closest("tr.line");
    if (rows.length > 1) tr.remove(); else { tr.querySelector("select").value = ""; refreshLine(tr); }
  });
  document.getElementById("add-line").addEventListener("click", function () {
    var first = lines.querySelector("tr.line");
    var copy = first.cloneNode(true);
    copy.querySelector("select").value = "";
    copy.querySelector("input[name=qty]").value = 1;
    lines.appendChild(copy);
    refreshLine(copy);
    copy.querySelector("select").focus();
  });
  if (eventSelect.value) loadAvailability();
})();
