if ("serviceWorker" in navigator) {
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  });
}

// Forms that were rendered by a library get Bootstrap's classes here (no inline script: content security policy).
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(
    "form[data-bootstrap-fields] input:not([type=checkbox]):not([type=radio]):not([type=hidden]), " +
    "form[data-bootstrap-fields] textarea"
  ).forEach(function (i) {
    i.classList.add("form-control");
  });
  document.querySelectorAll("form[data-bootstrap-fields] select").forEach(function (i) {
    i.classList.add("form-select");
  });
  document.querySelectorAll(
    "form[data-bootstrap-fields] input[type=checkbox], form[data-bootstrap-fields] input[type=radio]"
  ).forEach(function (i) {
    i.classList.add("form-check-input");
  });
});
