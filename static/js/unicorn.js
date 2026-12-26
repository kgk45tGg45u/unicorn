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

// A form that came back with a problem: go to the first one, so that nobody has to look for it.
window.addEventListener("load", function () {
  var box = document.querySelector(".ask.has-problem");
  if (!box) { return; }
  var field = box.querySelector("input:not([type=hidden]), select, textarea");
  if (field) { field.focus({ preventScroll: true }); }
  box.scrollIntoView({ block: "center" });
});

// Somebody puts an answer right: its red message has done its work and goes away. The button checks everything again.
function putRight(field) {
  var box = field.closest(".ask.has-problem");
  if (!box) { return; }
  box.classList.remove("has-problem");
  box.querySelectorAll(".problem").forEach(function (p) { p.remove(); });
}
["input", "change"].forEach(function (kind) {
  document.addEventListener(kind, function (e) { putRight(e.target); });
});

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

// Choosing "Things" or "Help" searches at once. Without scripts the "Search" button does it.
document.addEventListener("change", function (e) {
  if (e.target.matches("[data-send]")) { e.target.form.requestSubmit(); }
});

// Names that exist already ("Do you mean one of these?"): a press writes the name into the field, with what it is
// counted in, and chooses "made in Unicorn" when somebody makes it and nothing was chosen yet.
document.addEventListener("click", function (e) {
  var button = e.target.closest("[data-pick]");
  if (!button) { return; }
  var form = button.closest("form"), name = form.querySelector("[name=name]"), uom = form.querySelector("[name=uom]");
  name.value = button.dataset.pick;
  putRight(name);
  if (uom && uom.querySelector('option[value="' + button.dataset.uom + '"]')) { uom.value = button.dataset.uom; }
  var made = form.querySelector("[name=source][value=unicorn]");
  if (made && button.dataset.made && !form.querySelector("[name=source]:checked")) {
    made.checked = true;
    made.dispatchEvent(new Event("change", { bubbles: true }));
  }
  button.closest(".known").replaceChildren();
  name.focus();
});
