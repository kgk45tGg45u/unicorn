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

// A question that only belongs to one answer appears when that answer is chosen: data-show-if="source=buy_outside" or
// "rhythm=month|year". Without scripts every question is simply there. A hidden question is switched off, so it cannot
// stop the form and is not sent.
(function () {
  function chosen(form, name) {
    var fields = form.querySelectorAll('[name="' + name + '"]'), values = [];
    fields.forEach(function (f) {
      if ((f.type !== "radio" && f.type !== "checkbox") || f.checked) { values.push(f.value); }
    });
    return values;
  }
  function refresh(form) {
    form.querySelectorAll("[data-show-if]").forEach(function (box) {
      var parts = box.dataset.showIf.split("="), wanted = parts[1].split("|");
      var outer = box.parentElement.closest("[data-show-if]");
      var on = !(outer && outer.hidden) && chosen(form, parts[0]).some(function (v) { return wanted.indexOf(v) >= 0; });
      box.hidden = !on;
      box.querySelectorAll("input, select, textarea").forEach(function (f) {
        if (!f.closest("[hidden]") || !on) { f.disabled = !on; }
      });
    });
  }
  document.addEventListener("change", function (e) {
    var form = e.target.closest("form");
    if (form && form.querySelector("[data-show-if]")) { refresh(form); }
  });
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form").forEach(function (form) {
      if (form.querySelector("[data-show-if]")) { refresh(form); }
    });
  });
})();

// "Everything in Unicorn": the list gets shorter while a word is typed. Without scripts the "Find" button does it.
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("input[data-filter]").forEach(function (field) {
    var list = document.querySelector(field.dataset.filter);
    var nothing = document.querySelector(".nothing");
    if (!list) { return; }
    field.addEventListener("input", function () {
      var words = field.value.toLowerCase().split(/\s+/).filter(Boolean), any = false;
      list.querySelectorAll("section").forEach(function (group) {
        var some = false;
        group.querySelectorAll("li").forEach(function (row) {
          var text = row.dataset.words.toLowerCase();
          var ok = words.every(function (w) { return text.indexOf(w) >= 0; });
          row.hidden = !ok;
          some = some || ok;
        });
        group.hidden = !some;
        any = any || some;
      });
      if (nothing) { nothing.hidden = any; }
    });
  });
});
