// The three things a page does on its own (D-103): the values under the pointer on a chart,
// the month of the calendar, and the day that is open in the diary. Without JavaScript every
// month is on the page and each battery opens the page of its day. It only reads pages of
// this same site, already written, and never puts text in the page as HTML.
(function () {
  "use strict";
  document.documentElement.classList.add("js");

  function add(tag, css, parent) {
    var element = document.createElement(tag);
    if (css) element.className = css;
    parent.appendChild(element);
    return element;
  }

  // ---------------------------------------------------------------- the values of a chart
  function hover(svg) {
    function read(name) {
      return JSON.parse(svg.getAttribute("data-" + name) || "[]");
    }
    var labels = read("labels");
    var names = read("names");
    var units = read("units");
    var rows = read("rows");
    var slots = Number(svg.dataset.slots) || rows.length;
    var box = svg.parentElement;
    var cross = null;
    var tip = null;
    var at = -1;
    function hide() {
      if (cross) cross.remove();
      if (tip) tip.remove();
      cross = tip = null;
      at = -1;
    }
    function show(i) {
      i = Math.max(0, Math.min(rows.length - 1, i));
      if (i === at) return;
      hide();
      at = i;
      var place = ((i + 0.5) / slots) * 100;
      cross = add("span", "cross", box);
      cross.style.left = place + "%";
      tip = add("div", place > 50 ? "tip left" : "tip", box);
      tip.style.left = place + "%";
      tip.setAttribute("role", "status");
      add("strong", "", tip).textContent = labels[i];
      rows[i].forEach(function (value, k) {
        if (value === null || (value === 0 && units[k] === "MW")) return;
        var digits = units[k].indexOf("MW") === 0 ? 1 : units[k] === "%" ? 0 : 2;
        var text = value.toFixed(digits).replace("-", "\u2212");
        add("div", "", tip).textContent = names[k] + ": " + text + " " + units[k];
      });
    }
    svg.addEventListener("pointermove", function (event) {
      var area = svg.getBoundingClientRect();
      show(Math.floor(((event.clientX - area.left) / area.width) * slots));
    });
    svg.addEventListener("pointerdown", function (event) {
      var area = svg.getBoundingClientRect();
      show(Math.floor(((event.clientX - area.left) / area.width) * slots));
    });
    svg.addEventListener("pointerleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (event) {
      var step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -4, PageDown: 4 }[event.key];
      if (event.key === "Escape") hide();
      if (!step) return;
      event.preventDefault();
      show(at < 0 ? (step > 0 ? 0 : rows.length - 1) : at + step);
    });
  }

  function hoverAll(root) {
    root.querySelectorAll("svg[data-rows]").forEach(hover);
  }
  hoverAll(document);

  // ---------------------------------------------------------------- the diary
  var calendar = document.querySelector(".calendar");
  if (!calendar) return;
  var months = Array.prototype.slice.call(calendar.querySelectorAll(".month"));

  function open(month) {
    months.forEach(function (other) {
      other.hidden = other !== month;
    });
  }
  open(months[0]);

  var asked = "";
  function openDay(link) {
    asked = link.href;
    fetch(link.href)
      .then(function (answer) {
        if (!answer.ok) throw new Error(String(answer.status));
        return answer.text();
      })
      .then(function (text) {
        if (asked !== link.href) return; // another day was chosen meanwhile
        var page = new DOMParser().parseFromString(text, "text/html");
        [".day", ".winners"].forEach(function (piece) {
          var fresh = document.importNode(page.querySelector(".diary " + piece), true);
          document.querySelector(".diary " + piece).replaceWith(fresh);
          hoverAll(fresh);
        });
        calendar.querySelectorAll("[aria-current]").forEach(function (old) {
          old.removeAttribute("aria-current");
        });
        link.setAttribute("aria-current", "true");
        var day = document.querySelector(".diary .day");
        if (day.getBoundingClientRect().top > window.innerHeight * 0.75) {
          day.scrollIntoView({ block: "start", behavior: "smooth" });
        }
      })
      .catch(function () {
        window.location.href = link.href; // the page of the day always has it all
      });
  }

  calendar.addEventListener("click", function (event) {
    var link = event.target.closest("a");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    event.preventDefault();
    if (link.classList.contains("arrow")) {
      var month = document.getElementById(link.hash.slice(1));
      open(month);
      var back = month.querySelector("a.arrow");
      if (back) back.focus({ preventScroll: true });
    } else {
      openDay(link);
    }
  });
})();
