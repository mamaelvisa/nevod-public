// Terminal-grade line chart (2026-07-12, explicit user request): real
// date/value axes sized to the actual data range, gridline toggle,
// resize-responsive (redraws when its container stretches - ResizeObserver,
// not a fixed canvas size), hover crosshair + value tooltip, double-click
// to zoom into a larger modal (reuses winchrome.js's generic openModal).
// Canvas 2D, no charting library - this project stays dependency-light and
// a line/gridline/tooltip chart doesn't need one.
(function () {
  "use strict";

  function niceStep(range, targetTicks) {
    if (range <= 0) return 1;
    var rough = range / targetTicks;
    var mag = Math.pow(10, Math.floor(Math.log10(rough)));
    var norm = rough / mag;
    var step = norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10;
    return step * mag;
  }

  function niceTicks(min, max, targetTicks) {
    var step = niceStep(max - min, targetTicks);
    if (!isFinite(step) || step <= 0) return [min, max];
    var start = Math.ceil(min / step) * step;
    var ticks = [];
    for (var v = start; v <= max + step * 1e-9; v += step) ticks.push(v);
    return ticks;
  }

  function timeTicks(minMs, maxMs, targetTicks) {
    var span = maxMs - minMs;
    var step = span / targetTicks;
    var ticks = [];
    for (var i = 0; i <= targetTicks; i++) ticks.push(minMs + i * step);
    return ticks;
  }

  function fmtNum(v) {
    return v.toLocaleString("ru-RU", { maximumFractionDigits: Math.abs(v) < 100 ? 2 : 0 });
  }

  function fmtDate(ms, spanMs) {
    var d = new Date(ms);
    if (spanMs > 1000 * 60 * 60 * 24 * 400) return d.toLocaleDateString("ru-RU", { year: "numeric", month: "short" });
    if (spanMs > 1000 * 60 * 60 * 24 * 3) return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "short" });
    return d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  }

  function cssVar(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (v && v.trim()) || fallback;
  }

  function nearestPoint(points, xMin, xMax, plotW, padL, hoverXpx) {
    var t = xMin + (hoverXpx - padL) / plotW * (xMax - xMin);
    var lo = 0, hi = points.length - 1;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (new Date(points[mid].t).getTime() < t) lo = mid + 1; else hi = mid;
    }
    var candidates = [points[lo]];
    if (lo > 0) candidates.push(points[lo - 1]);
    candidates.sort(function (a, b) {
      return Math.abs(new Date(a.t).getTime() - t) - Math.abs(new Date(b.t).getTime() - t);
    });
    return candidates[0];
  }

  function draw(canvas, points, state) {
    var dpr = window.devicePixelRatio || 1;
    var rect = canvas.getBoundingClientRect();
    var W = Math.max(40, rect.width), H = Math.max(40, rect.height);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    var textColor = cssVar("--text-muted", "#666");
    var axisColor = cssVar("--border-strong", "#999");
    var gridColor = cssVar("--border", "#ccc");
    var lineColor = state.color || cssVar("--accent", "#0a66c2");
    var panelColor = cssVar("--panel", "#fff");
    var font = "10px " + cssVar("--font-ui", "sans-serif");

    if (!points.length) {
      ctx.fillStyle = textColor; ctx.font = font;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("нет данных для графика", W / 2, H / 2);
      return;
    }

    var pad = { l: 64, r: 14, t: 10, b: 24 };
    var plotW = W - pad.l - pad.r, plotH = H - pad.t - pad.b;

    var xs = points.map(function (p) { return new Date(p.t).getTime(); });
    var ys = points.map(function (p) { return p.v; });
    var xMin = Math.min.apply(null, xs), xMax = Math.max.apply(null, xs);
    var yMin = Math.min.apply(null, ys), yMax = Math.max.apply(null, ys);
    if (xMin === xMax) xMax = xMin + 1;
    if (yMin === yMax) { yMin -= 1; yMax += 1; }
    var yPad = (yMax - yMin) * 0.08;
    yMin -= yPad; yMax += yPad;

    function X(x) { return pad.l + (x - xMin) / (xMax - xMin) * plotW; }
    function Y(y) { return pad.t + (1 - (y - yMin) / (yMax - yMin)) * plotH; }

    var yTicks = niceTicks(yMin, yMax, 5);
    var xTicks = timeTicks(xMin, xMax, 5);

    if (state.grid) {
      ctx.strokeStyle = gridColor; ctx.lineWidth = 1;
      yTicks.forEach(function (t) {
        var y = Y(t);
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(W - pad.r, y); ctx.stroke();
      });
      xTicks.forEach(function (t) {
        var x = X(t);
        ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, H - pad.b); ctx.stroke();
      });
    }

    ctx.fillStyle = textColor; ctx.font = font;
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    yTicks.forEach(function (t) { ctx.fillText(fmtNum(t), pad.l - 6, Y(t)); });
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    xTicks.forEach(function (t) { ctx.fillText(fmtDate(t, xMax - xMin), X(t), H - pad.b + 5); });

    ctx.strokeStyle = axisColor; ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.l, pad.t); ctx.lineTo(pad.l, H - pad.b); ctx.lineTo(W - pad.r, H - pad.b);
    ctx.stroke();

    function pathThroughPoints() {
      ctx.beginPath();
      points.forEach(function (p, i) {
        var x = X(new Date(p.t).getTime()), y = Y(p.v);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
    }

    // fill under the curve (subtle, terminal-style)
    pathThroughPoints();
    ctx.lineTo(X(xMax), H - pad.b); ctx.lineTo(X(xMin), H - pad.b); ctx.closePath();
    ctx.save(); ctx.globalAlpha = 0.12; ctx.fillStyle = lineColor; ctx.fill(); ctx.restore();

    pathThroughPoints();
    ctx.strokeStyle = lineColor; ctx.lineWidth = 1.6; ctx.stroke();

    if (state.hover) {
      var nearest = nearestPoint(points, xMin, xMax, plotW, pad.l, state.hover.x);
      if (nearest) {
        var px = X(new Date(nearest.t).getTime()), py = Y(nearest.v);
        ctx.strokeStyle = axisColor; ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(px, pad.t); ctx.lineTo(px, H - pad.b); ctx.stroke();
        ctx.setLineDash([]);
        ctx.beginPath(); ctx.arc(px, py, 3, 0, Math.PI * 2);
        ctx.fillStyle = lineColor; ctx.fill();

        var label = fmtDate(new Date(nearest.t).getTime(), xMax - xMin) + "   " + fmtNum(nearest.v);
        ctx.font = font;
        var tw = ctx.measureText(label).width + 12;
        var tx = Math.min(Math.max(px - tw / 2, pad.l), W - pad.r - tw);
        var ty = pad.t + 4;
        ctx.fillStyle = panelColor; ctx.strokeStyle = axisColor;
        ctx.beginPath(); ctx.rect(tx, ty, tw, 18); ctx.fill(); ctx.stroke();
        ctx.fillStyle = textColor; ctx.textAlign = "left"; ctx.textBaseline = "middle";
        ctx.fillText(label, tx + 6, ty + 9);
      }
    }
  }

  function mount(container, points, opts) {
    opts = opts || {};
    container.innerHTML = "";
    container.style.display = "flex";
    container.style.flexDirection = "column";
    container.style.gap = "6px";
    container.style.height = container.style.height || "100%";

    var toolbar = document.createElement("div");
    toolbar.className = "row chart-toolbar";
    var gridLabel = document.createElement("label");
    gridLabel.className = "check";
    var gridCheck = document.createElement("input");
    gridCheck.type = "checkbox"; gridCheck.checked = true;
    gridLabel.appendChild(gridCheck);
    gridLabel.appendChild(document.createTextNode("Сетка"));
    toolbar.appendChild(gridLabel);
    if (!opts.isModal) {
      var hint = document.createElement("span");
      hint.className = "muted";
      hint.textContent = "двойной клик — крупно";
      toolbar.appendChild(hint);
    }
    container.appendChild(toolbar);

    var canvasWrap = document.createElement("div");
    canvasWrap.className = "chart-canvas-wrap";
    var canvas = document.createElement("canvas");
    canvasWrap.appendChild(canvas);
    container.appendChild(canvasWrap);

    var state = { grid: true, hover: null, color: opts.color };

    function redraw() { draw(canvas, points, state); }

    gridCheck.addEventListener("change", function () { state.grid = gridCheck.checked; redraw(); });

    canvas.addEventListener("mousemove", function (e) {
      var r = canvas.getBoundingClientRect();
      state.hover = { x: e.clientX - r.left, y: e.clientY - r.top };
      redraw();
    });
    canvas.addEventListener("mouseleave", function () { state.hover = null; redraw(); });

    if (!opts.isModal) {
      canvas.addEventListener("dblclick", function () {
        if (!window.NevodWM || !NevodWM.openModal) return;
        NevodWM.openModal(opts.title || "График", function (body) {
          var big = document.createElement("div");
          big.style.cssText = "width:100%; height:100%;";
          body.appendChild(big);
          mount(big, points, Object.assign({}, opts, { isModal: true }));
        });
      });
    }

    if (window.ResizeObserver) {
      var ro = new ResizeObserver(function () { redraw(); });
      ro.observe(canvasWrap);
    } else {
      window.addEventListener("resize", redraw);
    }
    // First paint deferred one frame: mount() is often called synchronously
    // right after inserting `container` into the DOM (e.g. the double-click
    // zoom handler below builds a fresh modal body and mounts into it in
    // the same tick) - reading getBoundingClientRect() before the browser
    // has run a layout pass for that brand-new subtree returns the canvas's
    // UA-default intrinsic box (300x150), not its real CSS size. A
    // ResizeObserver correction arrives eventually, but there's no reason
    // to show one bad-sized frame first when rAF avoids it outright.
    requestAnimationFrame(redraw);
    return { redraw: redraw, setPoints: function (p) { points = p; redraw(); } };
  }

  window.NevodChart = { mount: mount };
})();
