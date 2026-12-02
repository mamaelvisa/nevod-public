// Window-chrome + classic-app UI mechanics (2026-07-12): drag, resize with
// magnetic edge-snapping ("клеить" windows to each other), minimize, tabs,
// button-rename, a generic sortable-table utility, a Windows-logic menu bar,
// and window-layout save/export/import/reset. Pure UI plumbing - no fetch
// calls, no knowledge of catalog/queue/scenario shapes. app.js (loaded
// after this file) owns all data wiring and calls into window.NevodWM /
// window.NevodSort where it needs window-management or table-sorting.
(function () {
  "use strict";

  var desktop = document.getElementById("desktop");
  var desktopInner = document.getElementById("desktopInner");
  var chips = document.getElementById("chips");
  var wins = Array.prototype.slice.call(document.querySelectorAll(".win"));
  var z = 10;
  var SNAP_THRESHOLD = 10;
  var STORAGE_KEY = "nevod_gui_layout_v1";
  var defaultLayout = null;
  var chipsByTitle = {};
  // Вид menu's checkbox display, per window - registered by initMenubar(),
  // re-run by refreshViewMenu() on every state change (see hideWindow/
  // closeWindow/showWindow below) so the checkbox reflects reality
  // regardless of WHICH control changed it (titlebar buttons, a taskbar
  // chip click, the Вид menu itself) - fixes a real bug (2026-07-12: "вид
  // - галочки стоят, но окна я позакрывал" / "рассинхрон отклика") where
  // each item's checked state was a closure computed once at menu-build
  // time and only ever refreshed by clicking THAT SAME item.
  var viewMenuRefreshers = [];
  function refreshViewMenu() { viewMenuRefreshers.forEach(function (fn) { fn(); }); }

  function setActivity(title, isActive) {
    var chip = chipsByTitle[title];
    if (!chip) return;
    chip.classList.toggle("has-activity", !!isActive);
  }

  function front(w) {
    z += 1;
    w.style.zIndex = z;
    wins.forEach(function (o) { o.classList.remove("active"); });
    w.classList.add("active");
  }

  function winRect(el) {
    return {
      l: parseInt(el.style.left, 10) || 0,
      t: parseInt(el.style.top, 10) || 0,
      w: el.offsetWidth,
      h: el.offsetHeight,
    };
  }

  // ------------------------------------------------- minimize/close/maximize --
  // Minimize collapses to a titlebar strip that stays visible on the
  // desktop (classic taskbar-minimize) - Close hides the whole window
  // (display:none) - both are restorable the same way (chip click / Вид
  // menu checkbox), there is no real "destroy" concept for a fixed panel.

  function isHidden(w) {
    return w.classList.contains("minimized") || w.classList.contains("closed");
  }

  function hideWindow(w) {
    if (!w.classList.contains("minimized")) {
      w.dataset.restoreHeight = w.style.height || (w.offsetHeight + "px");
    }
    w.classList.add("minimized");
    refreshViewMenu();
  }

  function closeWindow(w) {
    if (!isHidden(w)) {
      w.dataset.restoreHeight = w.style.height || (w.offsetHeight + "px");
    }
    w.classList.add("closed");
    refreshViewMenu();
  }

  function showWindow(w) {
    w.classList.remove("minimized");
    w.classList.remove("closed");
    if (w.dataset.restoreHeight) w.style.height = w.dataset.restoreHeight;
    front(w);
    refreshViewMenu();
  }

  function toggleMaximize(w) {
    if (isHidden(w)) showWindow(w);
    if (w.classList.contains("maximized")) {
      w.style.left = w.dataset.preMaxLeft;
      w.style.top = w.dataset.preMaxTop;
      w.style.width = w.dataset.preMaxWidth;
      w.style.height = w.dataset.preMaxHeight;
      w.dataset.restoreHeight = w.dataset.preMaxHeight;
      w.classList.remove("maximized");
      var btn = w.querySelector('[data-action="max"]');
      if (btn) { btn.textContent = "□"; btn.title = "Развернуть"; }
    } else {
      w.dataset.preMaxLeft = w.style.left;
      w.dataset.preMaxTop = w.style.top;
      w.dataset.preMaxWidth = w.style.width || (w.offsetWidth + "px");
      w.dataset.preMaxHeight = w.dataset.restoreHeight || w.style.height || (w.offsetHeight + "px");
      var margin = 8;
      w.style.left = (desktop.scrollLeft + margin) + "px";
      w.style.top = (desktop.scrollTop + margin) + "px";
      w.style.width = (desktop.clientWidth - margin * 2) + "px";
      w.style.height = (desktop.clientHeight - margin * 2) + "px";
      w.dataset.restoreHeight = w.style.height;
      w.classList.add("maximized");
      var btn2 = w.querySelector('[data-action="max"]');
      if (btn2) { btn2.textContent = "❐"; btn2.title = "Восстановить"; }
    }
    front(w);
  }

  // ---------------------------------------------------------------- snap --

  function snapPosition(movingWin, left, top) {
    var r = winRect(movingWin);
    var xTargets = [0];
    var yTargets = [0];
    wins.forEach(function (o) {
      if (o === movingWin || isHidden(o)) return;
      var orect = winRect(o);
      xTargets.push(orect.l, orect.l + orect.w);
      yTargets.push(orect.t, orect.t + orect.h);
    });
    function snap1D(pos, size, targets) {
      var best = pos, bestDist = SNAP_THRESHOLD + 1;
      targets.forEach(function (t) {
        [t - pos, t - (pos + size)].forEach(function (d) {
          if (Math.abs(d) < bestDist) { bestDist = Math.abs(d); best = pos + d; }
        });
      });
      return best;
    }
    return { left: snap1D(left, r.w, xTargets), top: snap1D(top, r.h, yTargets) };
  }

  function snapSize(movingWin, w, h) {
    var r = winRect(movingWin);
    var xTargets = [desktopInner.offsetWidth];
    var yTargets = [desktopInner.offsetHeight];
    wins.forEach(function (o) {
      if (o === movingWin || isHidden(o)) return;
      var orect = winRect(o);
      xTargets.push(orect.l, orect.l + orect.w);
      yTargets.push(orect.t, orect.t + orect.h);
    });
    var right = r.l + w, bottom = r.t + h;
    xTargets.forEach(function (t) { if (Math.abs(t - right) <= SNAP_THRESHOLD) right = t; });
    yTargets.forEach(function (t) { if (Math.abs(t - bottom) <= SNAP_THRESHOLD) bottom = t; });
    return { w: right - r.l, h: bottom - r.t };
  }

  // ------------------------------------------------------------- per-win --

  wins.forEach(function (w) {
    front(w);

    var chip = document.createElement("div");
    chip.className = "chip" + (w.classList.contains("locked-win") ? " locked" : "");
    var chipDot = document.createElement("span");
    chipDot.className = "chip-activity";
    chip.appendChild(chipDot);
    chip.appendChild(document.createTextNode(w.getAttribute("data-title")));
    chipsByTitle[w.getAttribute("data-title")] = chip;
    chip.addEventListener("click", function () {
      showWindow(w);
      w.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
    });
    chips.appendChild(chip);

    // drag (disabled while maximized - classic apps don't let you drag a
    // maximized window either, restore first)
    var bar = w.querySelector(".titlebar");
    var dragging = false, sx = 0, sy = 0, ox = 0, oy = 0;
    bar.addEventListener("mousedown", function (e) {
      if (e.target.closest(".ico") || w.classList.contains("maximized")) return;
      dragging = true; front(w);
      sx = e.clientX; sy = e.clientY;
      ox = parseInt(w.style.left, 10) || 0;
      oy = parseInt(w.style.top, 10) || 0;
      e.preventDefault();
    });
    document.addEventListener("mousemove", function (e) {
      if (!dragging) return;
      var raw = { left: ox + (e.clientX - sx), top: oy + (e.clientY - sy) };
      var snapped = snapPosition(w, raw.left, raw.top);
      w.style.left = snapped.left + "px";
      w.style.top = snapped.top + "px";
    });
    document.addEventListener("mouseup", function () { dragging = false; });
    w.addEventListener("mousedown", function () { front(w); });
    bar.addEventListener("dblclick", function (e) {
      if (e.target.closest(".ico")) return;
      toggleMaximize(w);
    });

    // resize
    var handle = document.createElement("div");
    handle.className = "resize-handle";
    handle.title = "Изменить размер";
    w.appendChild(handle);
    var resizing = false, rsx = 0, rsy = 0, ow = 0, oh = 0;
    handle.addEventListener("mousedown", function (e) {
      if (w.classList.contains("maximized")) return;
      resizing = true; front(w);
      rsx = e.clientX; rsy = e.clientY;
      ow = w.offsetWidth; oh = w.offsetHeight;
      e.preventDefault(); e.stopPropagation();
    });
    document.addEventListener("mousemove", function (e) {
      if (!resizing) return;
      var minW = parseInt(w.style.minWidth, 10) || 320;
      var minH = parseInt(w.style.minHeight, 10) || 200;
      var rawW = ow + (e.clientX - rsx);
      var rawH = oh + (e.clientY - rsy);
      var snapped = snapSize(w, rawW, rawH);
      w.style.width = Math.max(minW, snapped.w) + "px";
      w.style.height = Math.max(minH, snapped.h) + "px";
      w.dataset.restoreHeight = w.style.height;
    });
    document.addEventListener("mouseup", function () { resizing = false; });

    // minimize / maximize / close - the classic Windows title-bar trio.
    // "Close" hides the window the same way "minimize" does (there is no
    // real close/destroy concept for a fixed set of tool panels) -
    // reopen either one via its taskbar chip or the Вид menu checkbox.
    var minBtn = w.querySelector('[data-action="min"]');
    if (minBtn) {
      minBtn.addEventListener("click", function () { hideWindow(w); });
    }
    var maxBtn = w.querySelector('[data-action="max"]');
    if (maxBtn) {
      maxBtn.addEventListener("click", function () { toggleMaximize(w); });
    }
    var closeBtn = w.querySelector('[data-action="close"]');
    if (closeBtn) {
      closeBtn.addEventListener("click", function () { closeWindow(w); });
    }

    // tabs
    w.querySelectorAll(".tab[data-tab]").forEach(function (t) {
      t.addEventListener("click", function () {
        var group = t.parentElement.querySelectorAll(".tab");
        group.forEach(function (g) { g.classList.remove("active"); });
        t.classList.add("active");
        var panes = w.querySelectorAll(".tabpane");
        panes.forEach(function (p) { p.classList.remove("active"); });
        var target = w.querySelector('.tabpane[data-pane="' + t.getAttribute("data-tab") + '"]');
        if (target) target.classList.add("active");
      });
    });
  });

  // renamable buttons: double-click to edit
  document.querySelectorAll(".renamable").forEach(function (el) {
    el.addEventListener("dblclick", function () {
      el.contentEditable = "true";
      el.focus();
      document.execCommand && document.execCommand("selectAll", false, null);
    });
    el.addEventListener("blur", function () { el.contentEditable = "false"; });
    el.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); el.blur(); }
    });
  });

  // heatmap (static mockup decoration, unrelated to real data)
  var hm = document.getElementById("heatmap");
  if (hm) {
    var palette = ["#2F8F5C", "#4FAE7C", "#8FBF7A", "#E0B94D", "#D9614F"];
    for (var i = 0; i < 45; i++) {
      var d = document.createElement("div");
      d.style.background = palette[Math.floor(Math.random() * palette.length)];
      d.style.opacity = (0.35 + Math.random() * 0.65).toFixed(2);
      hm.appendChild(d);
    }
  }

  // ---------------------------------------------------------- arrangement --

  function _unmaximize(w) {
    if (!w.classList.contains("maximized")) return;
    w.classList.remove("maximized");
    var btn = w.querySelector('[data-action="max"]');
    if (btn) { btn.textContent = "□"; btn.title = "Развернуть"; }
  }

  function cascade() {
    var step = 30, x0 = 24, y0 = 24;
    wins.forEach(function (w, i) {
      _unmaximize(w);
      showWindow(w);
      w.style.left = (x0 + (i % 10) * step) + "px";
      w.style.top = (y0 + (i % 10) * step) + "px";
    });
  }

  function tile() {
    var cols = Math.ceil(Math.sqrt(wins.length));
    var rows = Math.ceil(wins.length / cols);
    var cw = Math.floor(desktopInner.offsetWidth / cols);
    var ch = Math.floor(desktopInner.offsetHeight / rows);
    wins.forEach(function (w, i) {
      _unmaximize(w);
      showWindow(w);
      var col = i % cols, row = Math.floor(i / cols);
      var minW = parseInt(w.style.minWidth, 10) || 320;
      var minH = parseInt(w.style.minHeight, 10) || 200;
      w.style.left = (col * cw) + "px";
      w.style.top = (row * ch) + "px";
      w.style.width = Math.max(minW, cw - 8) + "px";
      w.style.height = Math.max(minH, ch - 8) + "px";
      w.dataset.restoreHeight = w.style.height;
    });
  }

  function toggleWindow(title) {
    // Вид menu checkbox = "is this panel on screen at all" - maps to
    // close's full-hide behaviour, not minimize's titlebar-strip (a
    // checkbox has only two states, and "still a visible strip on the
    // desktop" reads as broken/half-hidden from the menu, not off).
    var w = wins.find(function (x) { return x.getAttribute("data-title") === title; });
    if (!w) return;
    if (isHidden(w)) showWindow(w);
    else closeWindow(w);
  }

  // -------------------------------------------------------- layout persist --

  function captureLayout() {
    return wins.map(function (w) {
      return {
        title: w.getAttribute("data-title"),
        left: parseInt(w.style.left, 10) || 0,
        top: parseInt(w.style.top, 10) || 0,
        width: parseInt(w.style.width, 10) || w.offsetWidth,
        height: parseInt(w.dataset.restoreHeight || w.style.height, 10) || w.offsetHeight,
        minimized: w.classList.contains("minimized"),
        closed: w.classList.contains("closed"),
      };
    });
  }

  function applyLayout(layout) {
    if (!Array.isArray(layout)) throw new Error("layout must be a list of window entries");
    layout.forEach(function (item) {
      var w = wins.find(function (x) { return x.getAttribute("data-title") === item.title; });
      if (!w || !item || typeof item.left !== "number") return;
      w.style.left = item.left + "px";
      w.style.top = item.top + "px";
      if (item.width) w.style.width = item.width + "px";
      if (item.height) { w.style.height = item.height + "px"; w.dataset.restoreHeight = item.height + "px"; }
      _unmaximize(w);
      w.classList.toggle("minimized", !!item.minimized);
      w.classList.toggle("closed", !!item.closed);
    });
    // applyLayout hides/shows windows via raw classList toggles (not
    // show/close/minimizeWindow), so the Вид menu's checkboxes went stale
    // after a profile restore at page load - every box ticked while every
    // window sat closed, until each item was clicked once (user, 2026-07-27).
    // Same class of bug as 2026-07-12, same cure: one refresh at the end.
    refreshViewMenu();
  }

  function saveLayout() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(captureLayout())); } catch (e) { /* storage unavailable - not fatal */ }
  }

  function exportLayout() {
    var blob = new Blob([JSON.stringify(captureLayout(), null, 2)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "nevod-layout.json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(a.href);
  }

  function importLayoutFile(file) {
    var reader = new FileReader();
    reader.onload = function () {
      try {
        applyLayout(JSON.parse(String(reader.result)));
        saveLayout();
      } catch (e) {
        alert("Не удалось прочитать файл конфигурации: " + e.message);
      }
    };
    reader.readAsText(file);
  }

  function resetLayout() {
    if (defaultLayout) { applyLayout(defaultLayout); saveLayout(); }
  }

  function restoreFromStorage() {
    var raw;
    try { raw = localStorage.getItem(STORAGE_KEY); } catch (e) { return; }
    if (!raw) return;
    try { applyLayout(JSON.parse(raw)); } catch (e) { /* corrupt/incompatible - ignore, keep defaults */ }
  }

  defaultLayout = captureLayout();
  restoreFromStorage();

  // -------------------------------------------------------------- menubar --

  function initMenubar() {
    var menubar = document.getElementById("menubar");
    if (!menubar) return;
    var menus = Array.prototype.slice.call(menubar.querySelectorAll(".menu"));
    var openMenu = null;

    function closeAll() {
      menus.forEach(function (m) { m.classList.remove("open"); });
      openMenu = null;
    }
    menus.forEach(function (m) {
      var label = m.querySelector(".menu-label");
      label.addEventListener("click", function (e) {
        e.stopPropagation();
        if (m.classList.contains("open")) { closeAll(); return; }
        closeAll();
        m.classList.add("open"); openMenu = m;
      });
      label.addEventListener("mouseenter", function () {
        if (openMenu && openMenu !== m) { closeAll(); m.classList.add("open"); openMenu = m; }
      });
    });
    // Close only on a click OUTSIDE the menubar (explicit user request,
    // 2026-07-12: toggling a Вид checkbox used to close the whole menu via
    // this same listener, since the click bubbles up from inside it -
    // forcing a reopen for every single checkbox). A click on the menubar
    // itself (a command item, a checkable item, or empty menu-drop space)
    // never closes anything anymore - only clicking elsewhere does.
    document.addEventListener("click", function (e) {
      if (!menubar.contains(e.target)) closeAll();
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeAll(); });

    // Вид: one checkable item per window - toggling "показ" reuses minimize
    // semantics (a hidden window IS a minimized one, no third state needed).
    var viewDrop = document.getElementById("viewMenuDrop");
    if (viewDrop) {
      wins.forEach(function (w) {
        var title = w.getAttribute("data-title");
        var item = document.createElement("button");
        item.type = "button";
        item.className = "menu-item";
        function label() {
          var shown = !isHidden(w);
          item.innerHTML = '<span><span class="chk">' + (shown ? "✓" : "") + "</span>" + title + "</span>";
        }
        label();
        viewMenuRefreshers.push(label);
        // toggleWindow -> showWindow/closeWindow already calls
        // refreshViewMenu() (which re-runs every item's label(), including
        // this one) - no need to call label() again here.
        item.addEventListener("click", function () { toggleWindow(title); });
        viewDrop.appendChild(item);
      });
    }

    menubar.addEventListener("click", function (e) {
      var item = e.target.closest(".menu-item");
      if (!item || item.disabled) return;
      var cmd = item.getAttribute("data-cmd");
      if (cmd) runCommand(cmd, item);
    });

    function focusWindow(title) {
      var w = wins.find(function (x) { return x.getAttribute("data-title") === title; });
      if (!w) return null;
      showWindow(w);
      w.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
      return w;
    }

    function runCommand(cmd, sourceEl) {
      switch (cmd) {
        case "save-layout": saveLayout(); break;
        case "export-layout": exportLayout(); break;
        case "import-layout": document.getElementById("importLayoutInput").click(); break;
        case "reset-layout": resetLayout(); break;
        case "cascade": cascade(); break;
        case "tile": tile(); break;
        case "about":
          alert("НЕВОД — пробный GUI тестера Setka.\nЧерновик, дорабатывается вместе с пользователем.");
          break;
        case "glossary":
          if (window.NevodApp && window.NevodApp.openGlossary) window.NevodApp.openGlossary();
          break;
        case "profiles":
          if (window.NevodApp && window.NevodApp.openProfilesFlyout && sourceEl) {
            var r = sourceEl.getBoundingClientRect();
            window.NevodApp.openProfilesFlyout(r.right + 2, r.top);
          }
          break;
        case "reload-catalogs":
          if (window.NevodApp && window.NevodApp.reloadCatalogs) window.NevodApp.reloadCatalogs();
          break;
        case "automation-settings":
          if (window.NevodApp && window.NevodApp.openAutomationSettings) window.NevodApp.openAutomationSettings();
          break;
        case "mt5-pocket-connect":
          if (window.NevodApp && window.NevodApp.openMt5Panel) window.NevodApp.openMt5Panel();
          break;
        case "db-mode-mt5-only":
          if (window.NevodApp && window.NevodApp.setDbMode) window.NevodApp.setDbMode("mt5_only");
          break;
        case "db-mode-mt5-nevod":
          if (window.NevodApp && window.NevodApp.setDbMode) window.NevodApp.setDbMode("mt5_nevod");
          break;
        case "new-scenario": {
          var w1 = focusWindow("Сценарии и заметки");
          if (w1) {
            var tab = w1.querySelector('.tab[data-tab="sc-list"]'); if (tab) tab.click();
            var f = document.getElementById("newScenarioTitle"); if (f) f.focus();
          }
          break;
        }
        case "new-note": {
          var w2 = focusWindow("Сценарии и заметки");
          if (w2) {
            var tab2 = w2.querySelector('.tab[data-tab="sc-notes"]'); if (tab2) tab2.click();
            var f2 = document.getElementById("notesRunId"); if (f2) f2.focus();
          }
          break;
        }
      }
    }

    var importInput = document.getElementById("importLayoutInput");
    if (importInput) {
      importInput.addEventListener("change", function (e) {
        var f = e.target.files && e.target.files[0];
        if (f) importLayoutFile(f);
        e.target.value = "";
      });
    }
  }
  initMenubar();

  // ------------------------------------------------------------ context menu --
  // Generic right-click menu (explicit user request, 2026-07-12: column
  // show/hide + filter menus on Мониторинг прогона). `items`: array of
  // {label, checked (bool|undefined - renders a checkbox when defined),
  // onClick(item)} or {sep:true} for a divider. Closes on outside
  // click/Escape/item click (checkable items stay open - caller re-renders
  // by re-opening or by returning `keepOpen:true` from onClick).
  var _openContextMenu = null;

  function closeContextMenu() {
    // real bug found 2026-07-13 ("правый клик... больше не вызывается"):
    // the two once-listeners armed below are asymmetric - a menu closed
    // via a CLICK only ever fires (and self-unregisters) the "click" one;
    // the "contextmenu" one stays armed with nothing to fire it, since no
    // contextmenu event happened while the menu was open. It then survives
    // into the NEXT contextmenu event - which is a request to OPEN a new
    // menu - and, because that event also bubbles to document, immediately
    // closes the menu that same dispatch just opened. Removing both
    // listener types on EVERY close (whichever triggered it) guarantees
    // neither survives past the menu's lifetime.
    document.removeEventListener("click", closeContextMenu);
    document.removeEventListener("contextmenu", closeContextMenu);
    if (_openContextMenu) { _openContextMenu.remove(); _openContextMenu = null; }
  }

  function contextMenu(x, y, items) {
    closeContextMenu();
    var menu = document.createElement("div");
    menu.className = "menu-drop";
    menu.style.cssText = "display:block; position:fixed; left:" + x + "px; top:" + y + "px; z-index:9500;";
    items.forEach(function (item) {
      if (item.sep) {
        var sep = document.createElement("div");
        sep.className = "menu-sep";
        menu.appendChild(sep);
        return;
      }
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "menu-item";
      var chk = item.checked === undefined ? "" : '<span class="chk">' + (item.checked ? "✓" : "") + "</span>";
      btn.innerHTML = "<span>" + chk + esc(item.label) + "</span>";
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        var keepOpen = item.onClick && item.onClick(item);
        // Every checkable caller's onClick toggles its OWN boolean state
        // (catalogColState.visibleCols, catalogFilterState.activeFilters,
        // etc.) - `item.checked` itself was only ever a snapshot taken when
        // `items` was built, so re-rendering with the SAME stale `items`
        // array (below) kept showing the OLD checkmark forever even though
        // the underlying toggle worked (bug found 2026-07-12: "галочки не
        // появляются и не пропадают, но колонки добавляются и убираются").
        // Flipping it here keeps the popup's own display in sync without
        // every caller needing to rebuild `items` itself.
        if (item.checked !== undefined) item.checked = !item.checked;
        if (!keepOpen) closeContextMenu();
        else contextMenu(x, y, items); // re-render with updated checked states
      });
      menu.appendChild(btn);
    });
    document.body.appendChild(menu);
    _openContextMenu = menu;
    // reposition if it would overflow the viewport
    var rect = menu.getBoundingClientRect();
    if (rect.right > window.innerWidth) menu.style.left = Math.max(0, window.innerWidth - rect.width - 4) + "px";
    if (rect.bottom > window.innerHeight) menu.style.top = Math.max(0, window.innerHeight - rect.height - 4) + "px";
    setTimeout(function () {
      document.addEventListener("click", closeContextMenu, { once: true });
      document.addEventListener("contextmenu", closeContextMenu, { once: true });
    }, 0);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // -------------------------------------------------------------- modal --
  // Generic overlay/lightbox, reused by chart.js's double-click zoom and by
  // any future panel that needs a focused, larger surface (e.g. an
  // MT5-style parameter picker) - one implementation, not one per caller.

  function openModal(titleText, buildBody) {
    var overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    var box = document.createElement("div");
    box.className = "modal-box";
    var bar = document.createElement("div");
    bar.className = "modal-titlebar";
    var ttl = document.createElement("span");
    ttl.className = "ttl";
    ttl.textContent = titleText;
    var closeBtn = document.createElement("button");
    closeBtn.className = "ico";
    closeBtn.textContent = "✕";
    closeBtn.title = "Закрыть";
    bar.appendChild(ttl);
    bar.appendChild(closeBtn);
    var body = document.createElement("div");
    body.className = "modal-body";
    box.appendChild(bar);
    box.appendChild(body);
    overlay.appendChild(box);
    document.body.appendChild(overlay);

    function close() {
      overlay.remove();
      document.removeEventListener("keydown", onKey);
    }
    function onKey(e) { if (e.key === "Escape") close(); }
    closeBtn.addEventListener("click", close);
    overlay.addEventListener("click", function (e) { if (e.target === overlay) close(); });
    document.addEventListener("keydown", onKey);

    buildBody(body, close);
    return { close: close, body: body };
  }

  // ----------------------------------------------------- sortable tables --

  var NevodSort = {
    // Attaches uniform click-to-sort behaviour to every `<th data-key
    // data-type>` in `theadRow`. First click: numeric columns sort
    // descending (largest first), text columns sort ascending (A-Z) - the
    // convention every window's table follows. Calls onSort(key, dir, type)
    // with dir = 1 (asc) | -1 (desc); the caller re-sorts its own cached
    // row data and re-renders (this utility never touches row data itself).
    attach: function (theadRow, onSort) {
      var ths = Array.prototype.slice.call(theadRow.querySelectorAll("th[data-key]"));
      var state = { key: null, dir: 1, type: "text" };
      ths.forEach(function (th) {
        th.classList.add("sortable");
        var arrow = document.createElement("span");
        arrow.className = "sort-arrow";
        th.appendChild(arrow);
        th.addEventListener("click", function () {
          var key = th.getAttribute("data-key");
          var type = th.getAttribute("data-type") || "text";
          if (state.key === key) { state.dir *= -1; }
          else { state.key = key; state.dir = (type === "num") ? -1 : 1; }
          // real bug found 2026-07-13 ("net profit сортирует вразнобой"):
          // `type` used to live only in this closure's local var, never
          // written onto `state` - every caller reads sort.type off the
          // RETURNED state object (see applyCatalogSortAndRender/
          // applyQueueSortAndRender in app.js), so it was always
          // undefined there and every column - numeric or not - sorted
          // as strings ("967.23" > "5343.92" lexicographically).
          state.type = type;
          ths.forEach(function (o) { o.querySelector(".sort-arrow").textContent = ""; });
          arrow.textContent = state.dir === 1 ? " ▲" : " ▼";
          onSort(state.key, state.dir, type);
        });
      });
      return state;
    },
    // Generic comparator-based sort: `get(row)` returns the raw value for
    // the active column. Null/undefined/'' always sort last regardless of
    // direction (classic-app convention - clicking again doesn't make
    // blanks jump to the top).
    sort: function (rows, get, dir, type) {
      var copy = rows.slice();
      copy.sort(function (a, b) {
        var va = get(a), vb = get(b);
        var na = (va === null || va === undefined || va === "");
        var nb = (vb === null || vb === undefined || vb === "");
        if (na && nb) return 0;
        if (na) return 1;
        if (nb) return -1;
        if (type === "num") return (Number(va) - Number(vb)) * dir;
        va = String(va).toLowerCase(); vb = String(vb).toLowerCase();
        if (va < vb) return -1 * dir;
        if (va > vb) return 1 * dir;
        return 0;
      });
      return copy;
    },
  };

  window.NevodWM = {
    wins: wins, front: front, cascade: cascade, tile: tile, toggleWindow: toggleWindow,
    saveLayout: saveLayout, exportLayout: exportLayout, importLayoutFile: importLayoutFile,
    resetLayout: resetLayout, setActivity: setActivity, openModal: openModal,
    contextMenu: contextMenu, closeContextMenu: closeContextMenu,
    captureLayout: captureLayout, applyLayout: applyLayout, // exposed for app.js's user-profile system
  };
  window.NevodSort = NevodSort;
})();
