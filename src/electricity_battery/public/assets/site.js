// Tooltips for the page's charts (D-081). Each chart carries its values as data
// attributes (a label, and one row of numbers per period or day); the crosshair snaps to
// the nearest point under the pointer, or moves with the arrow keys once the chart has
// focus. Text only (textContent): nothing is fetched and nothing is loaded from elsewhere.
(function () {
  "use strict";
  function read(svg, name) {
    return JSON.parse(svg.getAttribute("data-" + name) || "[]");
  }
  function format(value, digits) {
    return value.toLocaleString("en-GB", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    });
  }
  function setUp(svg) {
    var labels = read(svg, "labels");
    var rows = read(svg, "rows");
    if (!rows.length) return;
    var names = read(svg, "names");
    var units = read(svg, "units");
    var digits = read(svg, "digits");
    var x0 = parseFloat(svg.dataset.x0);
    var dx = parseFloat(svg.dataset.dx) || 1;
    var ns = "http://www.w3.org/2000/svg";
    var cross = document.createElementNS(ns, "line");
    cross.setAttribute("class", "cross");
    cross.setAttribute("y1", svg.dataset.top);
    cross.setAttribute("y2", svg.dataset.bottom);
    cross.style.display = "none";
    svg.appendChild(cross);
    var box = svg.parentNode;
    var tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;
    box.appendChild(tip);
    var current = -1;

    function scale() {
      return svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
    }

    function show(i) {
      i = Math.max(0, Math.min(rows.length - 1, i));
      current = i;
      var x = x0 + i * dx;
      cross.setAttribute("x1", x);
      cross.setAttribute("x2", x);
      cross.style.display = "";
      tip.textContent = "";
      var head = document.createElement("b");
      head.textContent = labels[i];
      tip.appendChild(head);
      rows[i].forEach(function (value, j) {
        if (value === null) return;
        var line = document.createElement("div");
        line.textContent = names[j] + " " + format(value, digits[j]) + " " + units[j];
        tip.appendChild(line);
      });
      tip.hidden = false;
      var k = scale();
      var left = x * k + 12;
      if (left + tip.offsetWidth > box.clientWidth) left = x * k - tip.offsetWidth - 12;
      tip.style.left = Math.max(0, left) + "px";
      tip.style.top = parseFloat(svg.dataset.top) * k + "px";
    }

    function hide() {
      cross.style.display = "none";
      tip.hidden = true;
    }

    svg.addEventListener("pointermove", function (event) {
      var x = (event.clientX - svg.getBoundingClientRect().left) / scale();
      if (x < parseFloat(svg.dataset.left) || x > parseFloat(svg.dataset.right)) return hide();
      show(Math.round((x - x0) / dx));
    });
    svg.addEventListener("pointerleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (event) {
      if (event.key === "ArrowRight") show(current < 0 ? 0 : current + 1);
      else if (event.key === "ArrowLeft") show(current < 0 ? rows.length - 1 : current - 1);
      else if (event.key === "Escape") hide();
      else return;
      event.preventDefault();
    });
  }
  document.querySelectorAll("svg.chart").forEach(setUp);
})();
