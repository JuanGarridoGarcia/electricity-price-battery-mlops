// Beat the model (D-103): the visitor plans the battery with the forecast the system had, and
// both plans are paid with the real prices. The days and the battery come from the page, and
// each day from its file of the API of this same site. Every value drawn is a number of ours
// or a fixed word: nothing typed by anyone reaches the page. `Game` can be run without a
// page: test T-369 pays the system's own plans with it.
var Game = (function () {
  "use strict";
  var BUY = 1;
  var SELL = 2;
  var HOURS = 24;
  var MINUS = "\u2212";
  var WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December"];

  // ---------------------------------------------------------------- the battery
  // Pays 96 orders (1 buys, 2 sells, 0 rests) at 96 prices. `power` gives the MW of each
  // order; without it the battery works at full power, as in the game.
  function pay(battery, orders, prices, power) {
    var side = Math.sqrt(battery.roundTrip);
    var stored = 0;
    var used = 0;
    var euros = 0;
    var bought = 0;
    var paid = 0;
    var sold = 0;
    var income = 0;
    var level = [];
    var moved = [];
    var why = [];
    orders.forEach(function (order, i) {
      var limit = power ? power[i] : battery.power;
      var mw = 0;
      why[i] = "";
      if (order === BUY) {
        mw = Math.min(limit, (battery.energy - stored) / (side * 0.25));
        if (mw < 0.01) why[i] = "full";
        stored += mw * side * 0.25;
        bought += mw * 0.25;
        paid += prices[i] * mw * 0.25;
        euros -= prices[i] * mw * 0.25;
      } else if (order === SELL) {
        var rest = ((battery.uses * battery.energy - used) * side) / 0.25;
        mw = Math.max(0, Math.min(limit, (stored * side) / 0.25, rest));
        if (mw < 0.01) why[i] = rest < 0.01 ? "rest" : "empty";
        stored -= (mw * 0.25) / side;
        used += (mw * 0.25) / side;
        sold += mw * 0.25;
        income += prices[i] * mw * 0.25;
        euros += (prices[i] - battery.wear) * mw * 0.25;
      }
      level.push(stored);
      moved.push(mw);
    });
    return {
      euros: euros, level: level, moved: moved, why: why,
      buyAt: bought > 0.01 ? paid / bought : null, sellAt: sold > 0.01 ? income / sold : null
    };
  }

  function quarters(plan) {
    var out = [];
    plan.forEach(function (order) { out.push(order, order, order, order); });
    return out;
  }

  // Three hours in a row to buy and the two best later to sell: a plan to start from.
  function simplePlan(forecast) {
    var mean = [];
    for (var h = 0; h < HOURS; h++) {
      mean.push((forecast[4 * h] + forecast[4 * h + 1] + forecast[4 * h + 2] + forecast[4 * h + 3]) / 4);
    }
    var best = null;
    for (var b = 0; b + 3 < HOURS - 1; b++) {
      for (var s = b + 3; s + 1 < HOURS; s++) {
        var gain = mean[s] + mean[s + 1] - (mean[b] + mean[b + 1] + mean[b + 2]) * 0.75;
        if (!best || gain > best[0]) best = [gain, b, s];
      }
    }
    return mean.map(function (_, hour) {
      if (hour >= best[1] && hour < best[1] + 3) return BUY;
      return hour === best[2] || hour === best[2] + 1 ? SELL : 0;
    });
  }

  function winner(you, system) {
    return Math.abs(you - system) < 0.01 ? "tie" : you > system ? "you" : "sys";
  }

  // ---------------------------------------------------------------- words and drawings
  function number(value, digits) {
    var text = Math.abs(value).toFixed(digits);
    return (value < 0 && Number(text) ? MINUS : "") + text;
  }
  function euros(value) { return number(value, 2) + " €"; }
  function hour(h) { return (h < 10 ? "0" : "") + h + ":00"; }
  function place(value) { return Number(value.toFixed(2)); }
  function parts(day) {
    var when = new Date(day + "T00:00Z");
    return { day: when.getUTCDate(), week: when.getUTCDay(), month: when.getUTCMonth(), year: when.getUTCFullYear() };
  }
  function named(day) {
    var p = parts(day);
    return LONG[p.week] + " " + p.day + " " + MONTHS[p.month];
  }
  function monthOf(day) { return day.slice(0, 7); }

  function chart(data, real) {
    var all = data.low.concat(data.high, data.forecast, data.price);
    var step = 50;
    var top = Math.max.apply(null, all);
    var floor = Math.min.apply(null, all.concat(0));
    while ((top - floor) / step > 6) step *= 2;
    var a = Math.floor(floor / step) * step;
    var b = Math.ceil(top / step) * step;
    function y(v) { return place(100 - ((v - a) / (b - a)) * 100); }
    function line(values) {
      return values.map(function (v, i) { return place(i + 0.5) + " " + y(v); });
    }
    var grid = "";
    var words = "";
    for (var v = a; v <= b; v += step) {
      grid += '<line class="' + (v ? "grid" : "zero") + '" x1="0" x2="96" y1="' + y(v) + '" y2="' + y(v) + '"/>';
      words += '<span class="y" style="top:' + y(v) + '%">' + number(v, 0) + "</span>";
    }
    var range = line(data.high).concat(line(data.low).reverse()).join("L");
    return '<div class="drawn"><svg class="chart" role="img" aria-label="' +
      (real ? "Forecast, its range and the real price" : "Forecast and its range") +
      ' of the 96 quarter-hours, in euros per MWh" viewBox="0 0 96 100" preserveAspectRatio="none">' + grid +
      '<path class="range" d="M' + range + 'Z"/><path class="line forecast" d="M' + line(data.forecast).join("L") + '"/>' +
      (real ? '<path class="line real" d="M' + line(data.price).join("L") + '"/>' : "") + "</svg>" + words + "</div>";
  }

  function hoursUnder() {
    return '<div class="hours" aria-hidden="true">' + [0, 6, 12, 18].map(function (h) {
      return '<span class="' + (h ? "" : "first") + (h % 12 ? " long" : "") + '" style="left:' + place(h / 0.24) + '%">' + hour(h) + "</span>";
    }).join("") + "</div>";
  }

  function lane(name, buys, sells) {
    function marks(powers, css) {
      var runs = [];
      powers.forEach(function (mw, i) {
        if (mw < 0.01) return;
        var last = runs[runs.length - 1];
        if (last && i - last[1] <= 2) last[1] = i;
        else runs.push([i, i]);
      });
      return runs.map(function (run) {
        return '<i class="' + css + '" style="left:' + place(run[0] / 0.96) + "%;width:" + place((run[1] + 1 - run[0]) / 0.96) + '%"></i>';
      }).join("");
    }
    return '<div class="lane"><b>' + name + "</b>" + marks(buys, "buys") + marks(sells, "sells") + "</div>";
  }

  var KEYS = {
    prices: '<span><i></i>forecast</span><span><i class="k-range"></i>its 80% range</span>',
    real: '<span><i class="k-real"></i>real price</span>',
    lanes: '<span><i class="k-buy"></i>buys</span><span><i class="k-sell"></i>sells</span>'
  };
  function cable() {
    var found = document.querySelector(".board").parentElement.querySelector(".cable");
    return found ? found.outerHTML : "";
  }

  // ---------------------------------------------------------------- the game on the page
  function start(section) {
    var days = JSON.parse(section.dataset.days);
    var battery = JSON.parse(section.dataset.battery);
    var months = days.map(monthOf).filter(function (m, i, all) { return all.indexOf(m) === i; });
    var board = section.querySelector(".board");
    var result = document.querySelector(".result");
    var score = document.querySelector(".score");
    var dark = result.innerHTML;
    var line = cable();
    var known = {}; // the days already read
    var plans = {};
    var open = {}; // the days with the switch on
    var first = {}; // who won the first try of each day
    var tool = BUY;
    var day = days[days.length - 1];
    var month = monthOf(day);

    function plan() {
      if (!plans[day]) plans[day] = new Array(HOURS).fill(0);
      return plans[day];
    }

    function hint(paper, orders) {
      if (open[day]) return "your plan is closed";
      var buys = orders.indexOf(BUY) >= 0;
      var sells = paper.moved.some(function (mw, i) { return mw > 0.01 && orders[i >> 2] === SELL; });
      if (!buys) return tool === BUY ? "now click the cheap hours" : "first press Buy: the battery starts empty";
      if (!sells) return tool === SELL ? "now click dear hours that come later" : "now press Sell for the dear hours";
      return "ready? turn on the switch below";
    }

    function drawScore() {
      var who = Object.keys(first).map(function (d) { return first[d]; });
      function count(name) { return who.filter(function (w) { return w === name; }).length; }
      var words = "days won, first try only";
      if (who.length) {
        words = who.length + (who.length > 1 ? " days" : " day") + " played" + (count("tie") ? ", " + count("tie") + " tied" : "");
      }
      score.innerHTML = '<span>You</span><span></span><span>The system</span><b class="you">' + count("you") +
        '</b><i aria-hidden="true">:</i><b>' + count("sys") + "</b><small>" + words + "</small>";
    }

    function drawBoard() {
      var data = known[day];
      var orders = plan();
      var closed = open[day] ? " disabled" : "";
      var paper = pay(battery, quarters(orders), data.forecast);
      var at = months.indexOf(month);
      var p = parts(month + "-01");
      function arrow(to, sign, name) {
        if (months.length < 2) return "";
        return '<button type="button" class="arrow" data-month="' + (months[to] || "") + '" data-key="' + name + '" aria-label="' + name + ' month"' + (months[to] ? "" : " disabled") + ">" + sign + "</button>";
      }
      var chips = days.filter(function (d) { return monthOf(d) === month; }).map(function (d) {
        return '<button type="button" class="chip" data-day="' + d + '" data-key="' + d + '" aria-pressed="' + (d === day) + '"><i class="' + (first[d] || "") + '"></i>' + WEEK[parts(d).week] + " " + parts(d).day + "</button>";
      }).join("");
      var tools = [[BUY, "Buy", "buy"], [SELL, "Sell", "sell"], [0, "Erase", ""]].map(function (t) {
        return '<button type="button" class="tool ' + t[2] + '" data-tool="' + t[0] + '" data-key="tool' + t[0] + '" aria-pressed="' + (t[0] === tool) + '"' + closed + ">" + t[1] + "</button>";
      }).join("");
      var cells = orders.map(function (order, h) {
        var mean = (data.forecast[4 * h] + data.forecast[4 * h + 1] + data.forecast[4 * h + 2] + data.forecast[4 * h + 3]) / 4;
        var energy = paper.moved.slice(4 * h, 4 * h + 4).reduce(function (x, z) { return x + z; });
        var idle = order && energy < 0.05;
        var word = !order ? "" : idle ? paper.why[4 * h + 3] : order === BUY ? "buy" : "sell";
        return '<button type="button" class="hour ' + (idle ? "idle" : word) + '" data-hour="' + h + '" data-key="hour' + h + '" aria-label="' + hour(h) + ", forecast " + number(mean, 0) + " euros, " + (word || "nothing") + '"' + closed + "><span>" + hour(h) + "</span><span>" + number(mean, 0) + " €</span><strong>" + (word || "·") + "</strong></button>";
      }).join("");
      var before = 0;
      var level = "M0 100" + paper.level.map(function (mwh, i) {
        var step = "L" + i + " " + place(100 - (before / battery.energy) * 100) + "L" + (i + 1) + " " + place(100 - (mwh / battery.energy) * 100);
        before = mwh;
        return step;
      }).join("") + "L96 100Z";
      board.innerHTML =
        '<div class="pick">' + arrow(at - 1, "‹", "Previous") + '<strong class="serif">' + MONTHS[p.month] + " " + p.year + "</strong>" + arrow(at + 1, "›", "Next") +
        '<div class="chips" role="group" aria-label="Day to play">' + chips + "</div></div>" +
        '<div class="said-day"><strong>The forecast for ' + named(day) + ', €/MWh</strong><p class="keys">' + KEYS.prices + "</p></div>" +
        '<div class="plot">' + chart(data, false) + "</div>" +
        '<div class="tools"><div role="group" aria-label="What to do in the hours you choose">' + tools + '</div><span class="hand" role="status">' + hint(paper, orders) + "</span>" +
        '<button type="button" class="link" data-example="1" data-key="example"' + closed + '>Show me an example</button><button type="button" class="link" data-clear="1" data-key="clear"' + closed + ">Start again</button></div>" +
        '<div class="hours-board" role="group" aria-label="Your plan, hour by hour">' + cells + "</div>" +
        '<div class="stored"><strong>Energy in your battery</strong><div><div class="drawn"><svg class="chart" role="img" aria-label="Energy stored through the day with your plan" viewBox="0 0 96 100" preserveAspectRatio="none"><path d="' + level + '"/></svg></div><i aria-hidden="true"></i></div></div>' +
        '<div class="expected"><div><span class="you">With the forecast, you would earn<strong class="serif">' + euros(paper.euros) + '</strong></span><span>The system expects<strong class="serif">' + euros(data.planned) + "</strong></span></div>" +
        '<button type="button" class="switch" data-go="1" data-key="go" aria-pressed="' + Boolean(open[day]) + '"><i aria-hidden="true"></i>' + (open[day] ? "Play another day" : "Turn on the real prices") + "</button></div>";
    }

    function drawResult() {
      if (!open[day]) { result.innerHTML = dark; return; }
      var data = known[day];
      var orders = plan();
      var yours = pay(battery, quarters(orders), data.price);
      var gap = yours.euros - data.used;
      var who = winner(yours.euros, data.used);
      var idle = !orders.some(Boolean);
      var said = { tie: ["A tie.", "Nobody earns more"], you: ["You win", "by " + euros(gap)], sys: ["The system wins", "by " + euros(-gap)] }[who];
      var why = idle
        ? who === "you" ? "You did nothing, and that day it was the better plan." : "Your battery rested all day, so you earned nothing."
        : { tie: "Two plans, the same money.", you: "The real prices were not the expected ones, and your hours fitted them better.", sys: "You both had the same forecast. Its hours were better this time." }[who];
      function mine(order) {
        return yours.moved.map(function (mw, i) { return orders[i >> 2] === order ? mw : 0; });
      }
      function mean(powers) {
        var energy = 0;
        var money = 0;
        powers.forEach(function (mw, i) { energy += mw; money += mw * data.price[i]; });
        return energy ? money / energy : null;
      }
      function filled(name, value, css) {
        var share = data.most > 0 ? Math.max(0, Math.min(100, (value / data.most) * 100)) : 0;
        return '<li class="' + css + '"><span class="name">' + name + '<strong class="serif">' + euros(value) + '</strong></span><span class="cell-battery"><span><span style="width:' + place(share) + '%"></span></span><span aria-hidden="true"></span></span></li>';
      }
      function row(name, you, system) {
        function price(v) { return v === null ? "nothing" : number(v, 0) + " €"; }
        return '<tr><th scope="row">' + name + "</th><td>" + price(you) + "</td><td>" + price(system) + "</td></tr>";
      }
      result.innerHTML = "<h2>" + said[0] + " <span>" + said[1] + "</span></h2>" + line + '<p class="lead">' + why + "</p>" +
        '<div class="paid"><div class="card"><div class="keys">' + KEYS.prices + KEYS.real + '</div><div class="plot">' + chart(data, true) + hoursUnder() +
        '<div class="lanes">' + lane("you", mine(BUY), mine(SELL)) + lane("system", data.charge, data.discharge) + '</div><div class="keys">' + KEYS.lanes + "</div></div></div>" +
        '<div class="card"><ul class="money">' + filled("You", yours.euros, "you") + filled("The system", data.used, "system") + filled("The most possible", data.most, "") + "</ul>" +
        '<table class="bought"><thead><tr><td></td><th scope="col">You</th><th scope="col">The system</th></tr></thead><tbody>' + row("Bought at", yours.buyAt, mean(data.charge)) + row("Sold at", yours.sellAt, mean(data.discharge)) +
        '</tbody></table><p class="note">Average price of each MWh.</p><button type="button" class="link" data-again="1" data-key="again">Try this day again</button></div></div>';
    }

    function draw() {
      var focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : "";
      drawScore();
      drawBoard();
      drawResult();
      if (!focus) return;
      var same = document.querySelector('[data-key="' + focus + '"]');
      if (same) same.focus({ preventScroll: true });
    }

    function load(next) {
      if (known[next]) { day = next; month = monthOf(next); draw(); return; }
      section.setAttribute("aria-busy", "true");
      fetch("api/v1/days/" + next + ".json").then(function (answer) {
        if (!answer.ok) throw new Error(String(answer.status));
        return answer.json();
      }).then(function (found) {
        function list(values) { return values.map(Number); }
        var p = found.periods;
        known[next] = {
          forecast: list(p.forecast), low: list(p.low), high: list(p.high), price: list(p.price),
          charge: list(p.charge_mw), discharge: list(p.discharge_mw),
          used: Number(found.euros.used), most: Number(found.max_euros), planned: Number(found.planned_euros)
        };
        day = next;
        month = monthOf(next);
        section.removeAttribute("aria-busy");
        draw();
      }).catch(function () {
        section.removeAttribute("aria-busy");
        if (!known[day]) board.textContent = "The day could not be loaded. Try again in a moment.";
      });
    }

    // ---------------------------------------------------------------- what the visitor does
    var paint = null; // what a drag over the hours leaves in them
    var mouse = false;
    function put(h, order) {
      if (open[day] || plan()[h] === order) return;
      plan()[h] = order;
      draw();
    }
    function wanted(h) { return plan()[h] === tool ? 0 : tool; }
    function cell(event) { return event.target.closest(".hour"); }

    board.addEventListener("pointerdown", function (event) {
      mouse = false;
      var at = cell(event);
      if (!at || at.disabled || event.pointerType !== "mouse" || event.button) return;
      event.preventDefault();
      mouse = true;
      paint = wanted(+at.dataset.hour);
      put(+at.dataset.hour, paint);
    });
    board.addEventListener("pointerover", function (event) {
      if (paint === null) return;
      if (!(event.buttons & 1)) { paint = null; return; }
      var at = cell(event);
      if (at) put(+at.dataset.hour, paint);
    });
    document.addEventListener("pointerup", function () { paint = null; });

    function turnOn() {
      open[day] = true;
      if (!first[day]) {
        first[day] = winner(pay(battery, quarters(plan()), known[day].price).euros, known[day].used);
      }
      draw();
      result.scrollIntoView({ block: "start", behavior: "smooth" });
    }
    function another() {
      var from = days.indexOf(day);
      var left = days.filter(function (d) { return !first[d]; });
      var earlier = left.filter(function (d) { return days.indexOf(d) < from; });
      load(earlier.pop() || left.pop() || days[(from + days.length - 1) % days.length]);
    }
    function click(event) {
      var button = event.target.closest("button");
      if (!button || button.disabled) return;
      var asked = button.dataset;
      if (asked.hour) {
        if (mouse) { mouse = false; return; } // the pointer already did it
        put(+asked.hour, wanted(+asked.hour));
      } else if (asked.day) load(asked.day);
      else if (asked.month) { month = asked.month; draw(); }
      else if (asked.go) { if (open[day]) another(); else turnOn(); }
      else {
        if (asked.tool) tool = +asked.tool;
        if (asked.clear) { plans[day] = null; tool = BUY; }
        if (asked.example) plans[day] = simplePlan(known[day].forecast);
        if (asked.again) open[day] = false;
        draw();
        if (asked.again) section.scrollIntoView({ block: "start", behavior: "smooth" });
      }
    }
    board.addEventListener("click", click);
    result.addEventListener("click", click);
    load(day);
  }

  if (typeof document !== "undefined") {
    var section = document.querySelector(".game");
    if (section) start(section);
  }
  return { pay: pay, quarters: quarters, simplePlan: simplePlan, winner: winner, BUY: BUY, SELL: SELL };
})();
if (typeof module !== "undefined") module.exports = Game;
