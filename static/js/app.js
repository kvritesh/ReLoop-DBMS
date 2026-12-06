// ReLoop - small progressive enhancements. Every page works without JavaScript.
(function () {
  "use strict";

  // ---- Theme: saved choice > system preference > dark ----------------------
  var root = document.documentElement;
  var STORE = "reloop-theme";
  var toggles = Array.prototype.slice.call(document.querySelectorAll("[data-theme-toggle]"));

  function savedTheme() {
    try { var t = localStorage.getItem(STORE); return (t === "light" || t === "dark") ? t : null; }
    catch (e) { return null; }
  }
  function labelToggles() {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    var text = "Switch to " + next + " mode";
    toggles.forEach(function (b) {
      b.setAttribute("aria-label", text);
      b.setAttribute("title", text);
    });
  }
  function setTheme(theme, persist) {
    root.classList.add("theme-switching");
    root.setAttribute("data-theme", theme);
    if (persist) { try { localStorage.setItem(STORE, theme); } catch (e) {} }
    labelToggles();
    window.setTimeout(function () { root.classList.remove("theme-switching"); }, 320);
  }
  toggles.forEach(function (b) {
    b.addEventListener("click", function () {
      setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
    });
  });
  labelToggles();
  // Until the user picks a theme, follow the operating-system setting live.
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: light)");
    var onSystemChange = function (e) { if (!savedTheme()) setTheme(e.matches ? "light" : "dark", false); };
    if (mq.addEventListener) mq.addEventListener("change", onSystemChange);
    else if (mq.addListener) mq.addListener(onSystemChange);
  }
  // Keep every open tab in sync when the theme is changed in another tab.
  window.addEventListener("storage", function (e) {
    if (e.key === STORE && (e.newValue === "light" || e.newValue === "dark")) setTheme(e.newValue, false);
  });

  // ---- Confirm destructive actions with a themed dialog ---------------------
  var dialog = document.getElementById("confirm-dialog");
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    var btn = ev.submitter;
    var msg = form.getAttribute("data-confirm");
    if (btn && btn.getAttribute("data-confirm-click")) msg = btn.getAttribute("data-confirm-click");
    if (!msg) return;
    ev.preventDefault();
    if (!dialog || typeof dialog.showModal !== "function") {
      if (window.confirm(msg)) submitWith(form, btn);
      return;
    }
    document.getElementById("confirm-message").textContent = msg;
    var okLabel = btn ? (btn.textContent || "").trim() : "";
    document.getElementById("confirm-ok").textContent = okLabel && okLabel.length < 28 ? okLabel : "Confirm";
    dialog.returnValue = "";
    dialog.onclose = function () {
      if (dialog.returnValue === "ok") submitWith(form, btn);
    };
    dialog.showModal();
    document.getElementById("confirm-ok").focus();
  });
  function submitWith(form, btn) {
    // form.submit() skips the submitter's name/value, so carry it in a hidden field
    if (btn && btn.name) {
      var hidden = document.createElement("input");
      hidden.type = "hidden"; hidden.name = btn.name; hidden.value = btn.value;
      form.appendChild(hidden);
    }
    form.submit();
  }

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
