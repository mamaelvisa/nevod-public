// Trial GUI wiring (2026-07-12) - talks to gui/server.py's REST API over
// same-origin fetch. Layered ON TOP of winchrome.js (window drag/resize/
// snap/menubar/sortable-table utility, loaded before this file): this file
// owns data fetching/rendering/actions only, never window chrome itself.
// Windows not wired here yet (Мониторинг/Корзины) stay the static mockup
// content - visibly a placeholder, not silently pretending to be live.
(function () {
  "use strict";

  var state = {
    catalog: null,
    masterRows: [],      // full catalog.all_runs() listing - source of truth for broker/symbol dropdowns
    displayRows: [],      // whatever is currently in the Список table (browse listing OR a query result)
    displayMode: "browse", // 'browse' | 'query'
    catalogSort: null,
    queueTickets: [],
    queueSort: null,
    selectedActiveFields: null, // null = use campaign's own default field set
    selectedFieldBounds: null, // {field: {lo, hi}} custom sampled-range overrides from the picker
    selectedFieldOverrides: null, // {field: value} baseline overrides for NON-optimized bool/enum fields
    catalogStats: null,
    notesIndex: {}, // run_id -> note record, for the 📝 highlight in Картотека
    mt5Detected: { broker: null, symbols: [] }, // from a real connected MT5 terminal, see wireDetectBroker()
    cachedSymbols: null, // symbols with actual ticks in tick_cache/ - null = not loaded yet (no filtering), see loadCachedSymbols()
    mt5Status: null, // /api/mt5/status snapshot - see refreshMt5Status()/setMt5Badge()
    personalPending: [], // GET .../personal_pending - this user's "личный прогон" cards awaiting completion
    completeCardRunStatus: {}, // run_id -> {ticketId, state} - Картотека row-level "К эталону" action tracking
    catalogRenderedRows: [], // the exact array renderCatalogRows() last drew - delegated row actions index into this
    dbMode: "mt5_nevod", // "mt5_nevod" (все карточки) | "mt5_only" (скрывает use_probe/use_adx_gate - см. setDbMode())
    selectedRunIds: {}, // run_id -> true, Картотека multi-select for "+ Создать корзину из отмеченных" (2026-07-16)
    baskets: [], // Корзины window's basket list for the current catalog, see refreshBaskets()
    basketDetail: null, // currently open basket's full doc (legs + last_analysis), see openBasketDetail()
    basketSelectedId: null,
  };

  // ------------------------------------------------------------- DB MODE --
  // File -> "Режим базы" (2026-07-15, user request): use_adx_gate/use_probe
  // are Nevod-only synthetic knobs with no real .set-file counterpart (see
  // scripts/pilot_community_sets.py's module docstring) - a stock MT5
  // Setka EA could never reproduce a card that uses them. "Только MT5-
  // совместимость" hides such cards from Картотека; "MT5/Nevod" (default)
  // shows everything. Persisted so the choice survives a reload.
  var DB_MODE_LS_KEY = "nevod_db_mode";

  function loadDbMode() {
    try {
      var v = localStorage.getItem(DB_MODE_LS_KEY);
      if (v === "mt5_only" || v === "mt5_nevod") state.dbMode = v;
    } catch (e) { /* localStorage unavailable - keep the in-memory default */ }
  }

  function setDbMode(mode) {
    if (mode !== "mt5_only" && mode !== "mt5_nevod") return;
    state.dbMode = mode;
    try { localStorage.setItem(DB_MODE_LS_KEY, mode); } catch (e) { /* ignore */ }
    setDbModeBadge();
    if (state.catalog) applyCatalogSortAndRender();
  }

  function setDbModeBadge() {
    var mtItem = document.getElementById("dbModeMt5OnlyItem");
    var bothItem = document.getElementById("dbModeMt5NevodItem");
    if (mtItem) mtItem.textContent = (state.dbMode === "mt5_only" ? "✓ " : "") + "Только MT5-совместимость";
    if (bothItem) bothItem.textContent = (state.dbMode === "mt5_nevod" ? "✓ " : "") + "MT5/Nevod (все карточки)";
  }

  function api(path, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    return fetch(path, opts).then(function (r) {
      return r.json().then(function (body) {
        if (!r.ok) throw new Error((body && body.error) || (r.status + " " + r.statusText));
        return body;
      });
    });
  }

  function setConn(ok, text) {
    var el = document.getElementById("connStatus");
    if (!el) return;
    el.textContent = text;
    el.className = "badge " + (ok ? "good" : "bad");
  }

  // ---------------------------------------------------------------- MT5 --
  // File -> "Подключить встроенный MetaTrader 5" (2026-07-14, user idea,
  // ROADMAP.md W6/W6a): a bundled project-local portable terminal, offered
  // only when NOTHING is currently reachable via the MetaTrader5 Python
  // package (see pocket_terminal.py's module docstring - mt5.initialize()
  // attaches to whatever terminal is running, pocket or otherwise, so a
  // second one would just be redundant/confusing).

  function setMt5Badge() {
    var el = document.getElementById("mt5Status");
    if (!el) return;
    var s = state.mt5Status;
    if (!s || !s.connected) {
      el.textContent = "MT5: не подключен";
      el.className = "badge bad";
    } else if (s.is_demo === false) {
      // real-money account - the "только демо-счёт" recommendation made
      // structurally visible, not just advisory text in the modal.
      el.textContent = "MT5: " + s.broker + " (РЕАЛЬНЫЙ счёт!)";
      el.className = "badge warn";
    } else if (s.maxbars_ok === false) {
      el.textContent = "MT5: " + s.broker + " (maxbars низкий)";
      el.className = "badge warn";
    } else if (s.algo_trading_ok === false) {
      el.textContent = "MT5: " + s.broker + " (Algo Trading выкл.)";
      el.className = "badge warn";
    } else if (s.dlls_allowed_ok === false) {
      el.textContent = "MT5: " + s.broker + " (DLL imports запрещены)";
      el.className = "badge warn";
    } else {
      el.textContent = "MT5: " + s.broker;
      el.className = "badge good";
    }
    var menuItem = document.getElementById("mt5PocketMenuItem");
    if (menuItem) {
      // "только если не залогинен" (explicit user request) - the action
      // is a bootstrap/fallback for "nothing connected", not a way to
      // spin up a redundant second terminal.
      menuItem.disabled = !!(s && s.connected);
      menuItem.title = s && s.connected ? "MT5 уже подключен" : "";
    }
  }

  function refreshMt5Status() {
    return api("/api/mt5/status").then(function (data) {
      state.mt5Status = data;
      setMt5Badge();
      return data;
    }).catch(function () {
      state.mt5Status = null;
      setMt5Badge();
    });
  }

  function openMt5Panel() {
    if (!window.NevodWM || !NevodWM.openModal) return;
    NevodWM.openModal("Встроенный MetaTrader 5", function (body, close) {
      function render() {
        var s = state.mt5Status;
        var html = '<div style="margin-bottom:12px; color:var(--warn); font-weight:600;">' +
          "Настоятельно рекомендуется использовать только демо-счёт." +
          "</div>";
        if (s && s.connected) {
          html += '<div class="muted" style="margin-bottom:10px;">Уже подключено: <b>' + esc(s.broker) + "</b> (" +
            (s.is_demo ? "демо" : "<span style=\"color:var(--bad)\">РЕАЛЬНЫЙ счёт</span>") + ")</div>";
          html += '<div style="margin-bottom:6px;">Проверка настроек:</div><ul style="margin:0 0 6px 18px; padding:0;">' +
            '<li>' + (s.maxbars_ok
              ? '<span style="color:var(--good)">maxbars в порядке (' + s.maxbars + ")</span>"
              : '<span style="color:var(--bad)">maxbars=' + s.maxbars + " ниже безопасного порога — " +
                "поднимите Tools &gt; Options &gt; Charts &gt; Max bars in chart в терминале</span>") + "</li>" +
            '<li>' + (s.algo_trading_ok
              ? '<span style="color:var(--good)">Algo Trading включена</span>'
              : '<span style="color:var(--bad)">Algo Trading выключена — включите кнопку в терминале</span>') + "</li>" +
            '<li>' + (s.dlls_allowed_ok
              ? '<span style="color:var(--good)">DLL imports разрешены</span>'
              : '<span style="color:var(--bad)">DLL imports запрещены — Tools &gt; Options &gt; Expert Advisors &gt; ' +
                "Allow DLL imports</span>") + "</li>" +
            "</ul>";
        } else {
          html += '<div class="muted" style="margin-bottom:10px;">MT5 сейчас не подключен.</div>';
          if (!s || !s.pocket_provisioned) {
            html += '<div style="color:var(--bad); margin-bottom:10px;">Карманный терминал не установлен ' +
              "(mt5_pocket/terminal64.exe отсутствует) — нужна ручная установка.</div>";
          } else {
            html += '<button class="btn primary" id="mt5ConnectBtn">Подключить встроенный MetaTrader 5</button>' +
              '<div class="muted" id="mt5ConnectStatus" style="margin-top:8px;"></div>';
          }
        }
        body.innerHTML = html;
        var btn = body.querySelector("#mt5ConnectBtn");
        if (btn) {
          btn.addEventListener("click", function () {
            var st = body.querySelector("#mt5ConnectStatus");
            btn.disabled = true;
            api("/api/mt5/pocket/connect", { method: "POST" }).then(function () {
              st.textContent = "терминал запущен — войдите вручную в открывшемся окне (демо-счёт), " +
                "окно панели можно закрыть, статус обновится в шапке автоматически.";
              // poll until login completes, same 5s cadence as the queue poll -
              // stops itself once the modal's own body left the DOM too
              // (closed via Escape/click-outside/its own ✕, not just the
              // "connected" case above), so this never polls forever.
              var poll = setInterval(function () {
                if (!document.body.contains(body)) { clearInterval(poll); return; }
                refreshMt5Status().then(function (data) {
                  if (data && data.connected) {
                    clearInterval(poll);
                    render();
                  }
                });
              }, 5000);
            }).catch(function (err) {
              st.textContent = "ошибка: " + err.message;
              btn.disabled = false;
            });
          });
        }
      }
      refreshMt5Status().then(render);
      render();
    });
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    return String(iso).slice(0, 10);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // ---------------------------------------------------------- catalog picker --

  // "Отобразить все" (2026-07-15, user request): a sentinel catalog value
  // meaning "merge every catalog's cards into one Список view" - read-only
  // browsing across catalogs, not a real catalog on disk. Every row gets a
  // "_catalog" field (its OWN real catalog name) so row actions (open/
  // export/complete/verify - see wireCatalogRowActions) can still resolve
  // which catalog to hit; see that function for how state.catalog gets
  // narrowed back to a real name the moment a specific row is acted on.
  var ALL_CATALOGS_SENTINEL = "__ALL__";

  function loadCatalogs() {
    return api("/api/catalogs").then(function (list) {
      setConn(true, "подключено");
      var picker = document.getElementById("catalogPicker");
      picker.innerHTML = "";
      if (!list.length) {
        picker.innerHTML = '<option value="">нет каталогов в run_catalog/</option>';
        return null;
      }
      var allOpt = document.createElement("option");
      allOpt.value = ALL_CATALOGS_SENTINEL;
      allOpt.textContent = "Отобразить все (" + list.reduce(function (n, c) { return n + (c.cards || 0); }, 0) + ")";
      picker.appendChild(allOpt);
      list.forEach(function (c) {
        var opt = document.createElement("option");
        opt.value = c.name;
        opt.textContent = c.name + " (" + c.cards + ")";
        picker.appendChild(opt);
      });
      // EURUSD_v5_fullcosts is the project's largest/most-current campaign
      // catalog - a more useful default than alphabetically-first.
      var preferred = list.some(function (c) { return c.name === "EURUSD_v5_fullcosts"; })
        ? "EURUSD_v5_fullcosts" : list[0].name;
      picker.value = preferred;
      state.catalog = preferred;
      picker.onchange = function () {
        state.catalog = picker.value;
        state.selectedRunIds = {};
        updateCreateBasketBtn();
        refreshCatalogView();
        refreshScenarios();
        refreshInformer();
        refreshBaskets();
      };
      return preferred;
    }).catch(function (err) {
      setConn(false, "нет связи с сервером");
      throw err;
    });
  }

  function refreshCatalogView() {
    if (!state.catalog) return;
    var tbody = document.getElementById("catalogTableBody");
    tbody.innerHTML = '<tr><td class="muted">загрузка…</td></tr>';
    if (state.catalog === ALL_CATALOGS_SENTINEL) {
      api("/api/catalogs").then(function (list) {
        return Promise.all(list.map(function (c) {
          return api("/api/catalog/" + encodeURIComponent(c.name) + "/cards")
            .then(function (rows) {
              rows.forEach(function (r) { r._catalog = c.name; });
              return rows;
            })
            .catch(function () { return []; }); // one broken catalog must not blank the whole "все" view
        }));
      }).then(function (perCatalog) {
        var merged = [].concat.apply([], perCatalog);
        state.masterRows = merged;
        state.displayRows = merged;
        state.displayMode = "browse";
        resetFilterUI();
        applyCatalogSortAndRender();
      }).catch(function (err) {
        tbody.innerHTML = '<tr><td class="neg">' + esc(err.message) + "</td></tr>";
      });
      refreshNotesIndex();
      return;
    }
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/cards")
      .then(function (rows) {
        state.masterRows = rows;
        state.displayRows = rows;
        state.displayMode = "browse";
        resetFilterUI();
        applyCatalogSortAndRender();
      })
      .catch(function (err) {
        tbody.innerHTML = '<tr><td class="neg">' + esc(err.message) + "</td></tr>";
      });
    refreshNotesIndex();
  }

  // -------------------------------------------------------------- rendering --
  // Картотека's column/filter chrome (explicit user request, 2026-07-12:
  // "как уже делали, пихай всё" - reuses the exact right-click column-
  // toggle + filter/threshold mechanism built for Мониторинг прогона, not
  // a parallel implementation). Unlike Мониторинг, this operates on REAL
  // query_catalog()/all_runs() data - browse mode simply doesn't have most
  // of these fields (config-only listing), shown as "—", not fabricated.

  var CATALOG_METRICS = [
    { key: "run_id", label: "ID", type: "text",
      tip: "Идентификатор карточки в картотеке" },
    { key: "window", label: "Окно", type: "text",
      tip: "Период теста (начало → конец), за который взяты метрики. Если карточка ещё ни разу не тестировалась - дата её создания" },
    { key: "direction", label: "Напр.", type: "text",
      tip: "Направление торговли: B — buy, S — sell, BS — обе стороны" },
    { key: "user", label: "Ник", type: "text",
      tip: "Ник воркера, последним записавшего карточку (проставляется автоматически при каждой записи)" },
    { key: "recovery_factor", label: "RecF", type: "num",
      tip: "Recovery Factor — чистая прибыль делённая на максимальную просадку по эквити. Чем выше, тем лучше" },
    { key: "profit", label: "Net Profit", type: "num",
      tip: "Чистая прибыль за период (сумма прибыли закрытых сделок)" },
    { key: "equity_dd", label: "Просадка", type: "num",
      tip: "Максимальная просадка по эквити — учитывает плавающий убыток открытых позиций, не только закрытые сделки" },
    { key: "trades", label: "Сделок", type: "num",
      tip: "Число закрытых сделок (циклов сетки) за период" },
    { key: "sharpe_ratio", label: "Sharpe", type: "num",
      tip: "Коэффициент Шарпа — средняя доходность сделки к её разбросу (риску)" },
    { key: "ulcer_index", label: "Ulcer", type: "num",
      tip: "Ulcer Index — среднеквадратичная глубина и длительность просадок по эквити (чем ниже, тем спокойнее кривая)" },
    { key: "martin_ratio", label: "Martin", type: "num",
      tip: "Martin Ratio (Ulcer Performance Index) — прибыль на единицу Ulcer Index" },
    { key: "profit_factor", label: "Profit Factor", type: "num",
      tip: "Отношение суммы прибыльных сделок к сумме убыточных (по модулю). Пусто, если убыточных сделок не было (деление на ноль)" },
    { key: "expected_payoff", label: "Expected Payoff", type: "num",
      tip: "Средняя прибыль на одну сделку" },
    { key: "z_score", label: "Z-score", type: "num",
      tip: "Статистическая проверка независимости последовательности выигрышей/проигрышей друг от друга" },
    { key: "stopped_out", label: "Stop-out", type: "text",
      tip: "Признак реального стоп-аута (принудительного закрытия по марже) в этом проходе" },
    { key: "seismo_score", label: "Seismo", type: "num",
      tip: "Seismo-score (0-100) — сводная метрика устойчивости по плавающим просадкам этого прохода: глубина зависаний, темп, концентрация. Реально только в режиме «Список» (query-режим не отдаёт его — как z-score/profit factor)" },
    { key: "mt5_compatible", label: "MT5-совместимы", type: "text",
      tip: "Совместимость с реальным экспортом в Setka (.set) — карточка проверена: ADX-гейт и пробный режим выключены (use_adx_gate/use_probe), И волатильность-адаптивное масштабирование сетки/TP зафиксировано в 1.0 (vol_ratio_min/max) — без этого последнего условия карточка НЕ идентична реальному MT5, даже если оба флага выключены" },
    { key: "has_infinite_balance", label: "Безлимитный баланс", type: "text",
      tip: "Есть эталонный python-проход с безлимитным балансом (≥$500 000) — показывает реальную потребность бота в капитале" },
    { key: "has_piggy_bank", label: "С копилкой", type: "text",
      tip: "Есть эталонный python-проход на $10 000 с включённой копилкой (выводом прибыли)" },
    { key: "has_mt5_verified", label: "MT5-проверен", type: "text",
      tip: "Есть хотя бы один реальный проход в MT5 (engine=mt5), подтверждающий карточку вручную — отдельно от «MT5-совместимы» и не требуется для «Завершена (M1)»" },
    { key: "standard_complete", label: "Завершена (M1)", type: "text",
      tip: "Карточка завершена по черновому стандарту M1: есть все 3 эталонных python-прохода — безлимитный баланс, $10k без копилки, $10k с копилкой" },
    { key: "status", label: "Статус", type: "text",
      tip: "Статус строки: в картотеке / не тестировалось / есть данные / без метрик (pruned)" },
  ];
  var CATALOG_DEFAULT_COLS = ["run_id", "window", "direction", "user", "recovery_factor", "equity_dd", "trades", "status"];
  // stopped_out genuinely has NO source today: it only lives nested inside
  // a conditional stop_out dict, not a flat metric column - listed anyway
  // (toggleable, "пихай всё"), always "—" in both modes.
  //
  // mt5_compatible (task #62/#96 follow-up, 2026-07-18): REAL now, in both
  // modes - gui/server.py::_with_compat_flags() (browse) and
  // catalog/query.py::_row_for_match() (query) both compute it via
  // search_space.compat_flags_from_fields(), the SAME canonical check the
  // per-card /compat endpoint and .set export gate use. Closes the "no
  // batch check exists" gap this comment used to describe - the check now
  // also covers vol_ratio_min/max, not just use_adx_gate/use_probe (a real
  // GBPJPY card looked compatible under the OLD two-field-only check while
  // diverging from real MT5 by -95% - see CORE_LOG.md).
  // profit_factor/expected_payoff/z_score/seismo_score were ALSO "—" in
  // EVERY mode until 2026-07-12/2026-07-14 (user reports: "данные
  // неполные, начиная колонки profit factor пусто", "почему не вижу
  // колонку seismo") - report.compute_metrics()/seismo_components()
  // always compute them, they just never made it into the test_runs SQL
  // columns; now real in browse mode (gui/server.py::_with_latest_
  // metrics()), still "—" in query mode (query_catalog()'s
  // _row_for_match doesn't carry them - a separate, still-open gap) -
  // NOT listed in CATALOG_NO_SOURCE (that's for "no source in EITHER
  // mode"), catalogFmt's plain val==null check already renders "—"
  // wherever the field is genuinely absent from a row.
  // has_infinite_balance/has_piggy_bank/has_mt5_verified/standard_complete
  // (2026-07-12, standard_format.py) are REAL in BROWSE mode only -
  // catalog_cards() merges them onto every row via one indexed SQL
  // aggregate (see catalogFmt's boolean handling below instead of the "—"
  // placeholder these NO_SOURCE keys get) - query_catalog() (query mode,
  // the /query POST route) does NOT carry them, so they legitimately fall
  // back to "—" there via catalogFmt's plain val==null check.
  var CATALOG_NO_SOURCE = { stopped_out: true };
  // 2026-07-15, user request ("выдели заметки напротив комьюнити-сетов
  // другим цветом") - marker every community-set-derived note starts
  // with (see the .set-import pipeline scripts) so the 📝 button can
  // tell it apart from an ordinary manual note - see catalogFmt/render
  // below and .act-note.community-note in index.html's CSS.
  var COMMUNITY_NOTE_MARKER = "[Сет сообщества]";
  var CATALOG_BOOL_KEYS = { has_infinite_balance: true, has_piggy_bank: true, has_mt5_verified: true, standard_complete: true, mt5_compatible: true };

  var catalogColState = { visibleCols: CATALOG_DEFAULT_COLS.slice() };

  var CATALOG_FILTER_DEFS = [
    { key: "no_trades", label: "Нет трейдов", hasThreshold: false,
      test: function (r) { return (r.trades || 0) === 0; } },
    { key: "unprofitable", label: "Убыточные", hasThreshold: false,
      test: function (r) { return (r.profit || 0) < 0; } },
    { key: "high_dd", label: "Просадка выше порога", hasThreshold: true, defaultThreshold: 5000, unit: "$",
      test: function (r, t) { return r.equity_dd != null && r.equity_dd > t; } },
    { key: "low_sharpe", label: "Низкий коэффициент Шарпа", hasThreshold: true, defaultThreshold: 0.5, unit: "",
      test: function (r, t) { return r.sharpe_ratio != null && r.sharpe_ratio < t; } },
    // 2026-07-14, user request ("трешхолд по количеству трейдов, z-score,
    // seismo") - same hasThreshold/test(row,threshold) shape as high_dd/
    // low_sharpe above, no new plumbing needed beyond the defs themselves.
    { key: "low_trades", label: "Сделок меньше порога", hasThreshold: true, defaultThreshold: 10, unit: "",
      test: function (r, t) { return r.trades != null && r.trades < t; } },
    // z_score: statistical independence of the win/loss sequence - |z|
    // above ~2 is the conventional "probably not random" threshold, so
    // this flags a SUSPICIOUSLY non-random streak pattern in either
    // direction (not just "low"), matching |z| the metric itself is
    // naturally read as (see the column tooltip above).
    { key: "high_abs_zscore", label: "|Z-score| выше порога", hasThreshold: true, defaultThreshold: 2.0, unit: "",
      test: function (r, t) { return r.z_score != null && Math.abs(r.z_score) > t; } },
    // seismo_score: 0-100, HIGHER = more dangerous (seismo.py's own
    // hang/tempo/concentration weighting - see scripts/seismo_report.py's
    // "danger score" framing) - same "above threshold = flag" direction
    // as high_dd.
    { key: "high_seismo", label: "Seismo выше порога", hasThreshold: true, defaultThreshold: 50, unit: "",
      test: function (r, t) { return r.seismo_score != null && r.seismo_score > t; } },
  ];
  var catalogFilterState = { activeFilters: {}, thresholds: {} };
  CATALOG_FILTER_DEFS.forEach(function (f) { if (f.hasThreshold) catalogFilterState.thresholds[f.key] = f.defaultThreshold; });

  function catalogAccessor(key, row, mode) {
    switch (key) {
      case "window": return row.period_start || row.created_at || "";
      // "user" (2026-07-12 fix - "ник не отображается"): browse mode used
      // to hardcode "" regardless of data - catalog_cards() now carries a
      // real worker_nick (renamed to "user" server-side to match query
      // mode's own key), so both modes read the same row.user field. A
      // card whose LAST write predates worker-identity stamping
      // (2026-07-10) genuinely has no nick - honest "—", not a bug.
      case "user": return row.user || "";
      default: return CATALOG_NO_SOURCE[key] ? null : row[key];
    }
  }

  function catalogFmt(key, row, mode) {
    if (key === "status") return badgeForStatus(row, mode);
    if (key === "window") {
      // fixed 2026-07-13 ("отображается не диапазон дат, а только одна
      // дата"): browse mode used to show fmtDate(created_at) - a single
      // card-creation timestamp - instead of the test period. Both modes
      // now show the SAME period_start -> period_end range (server joins
      // it from the latest test_run, see _with_latest_metrics in
      // server.py); a card with no test_runs yet has no period, so it
      // honestly falls back to the creation date instead of "— → —".
      var v = row.period_start
        ? (row.period_start || "—") + " → " + (row.period_end || "—")
        : fmtDate(row.created_at);
      return esc(v);
    }
    if (CATALOG_NO_SOURCE[key]) return "—";
    var val = catalogAccessor(key, row, mode);
    if (val == null || val === "") return "—";
    if (CATALOG_BOOL_KEYS[key]) return (val === true || val === 1) ? "да" : "нет";
    if (typeof val === "number") return Number.isInteger(val) ? String(val) : val.toFixed(2);
    return esc(String(val));
  }

  function renderCatalogTableHead() {
    var thead = document.getElementById("catalogTableHead");
    if (!thead) return;
    var cols = CATALOG_METRICS.filter(function (m) { return catalogColState.visibleCols.indexOf(m.key) !== -1; });
    thead.innerHTML = '<tr><th title="Отметить для «+ Создать корзину из отмеченных»" style="width:24px;"><input type="checkbox" id="catalogSelectAllCb"></th>' +
      '<th data-key="symbol" data-type="text" title="Торговый инструмент (тикер)">Тикер</th>' +
      cols.map(function (c) {
        return '<th data-key="' + c.key + '" data-type="' + c.type + '"' +
          (c.tip ? ' title="' + esc(c.tip) + '"' : "") + ">" + esc(c.label) + "</th>";
      }).join("") + '<th title="Действия с карточкой">Действия</th></tr>';

    var selectAllCb = document.getElementById("catalogSelectAllCb");
    if (selectAllCb) {
      selectAllCb.addEventListener("change", function () {
        // "выбрать всё" applies to the rows CURRENTLY rendered (post-filter),
        // same "displayed = actionable" convention wireCompleteAllVisibleBtn
        // already uses for its own "все отображаемые" wording.
        state.catalogRenderedRows.forEach(function (row) {
          if (!row.run_id) return;
          if (selectAllCb.checked) state.selectedRunIds[row.run_id] = true;
          else delete state.selectedRunIds[row.run_id];
        });
        applyCatalogSortAndRender();
        updateCreateBasketBtn();
      });
    }

    var headRow = thead.querySelector("tr");
    headRow.addEventListener("contextmenu", function (e) {
      e.preventDefault();
      var items = CATALOG_METRICS.map(function (m) {
        return {
          label: m.label, checked: catalogColState.visibleCols.indexOf(m.key) !== -1,
          onClick: function () {
            var i = catalogColState.visibleCols.indexOf(m.key);
            if (i === -1) catalogColState.visibleCols.push(m.key); else catalogColState.visibleCols.splice(i, 1);
            renderCatalogTableHead();
            applyCatalogSortAndRender();
            return true; // checklist - keep the menu open
          },
        };
      });
      NevodWM.contextMenu(e.clientX, e.clientY, items);
    });
    if (window.NevodSort) {
      state.catalogSort = NevodSort.attach(headRow, function () { applyCatalogSortAndRender(); });
    }
  }

  function wireCompleteAllVisibleBtn() {
    var btn = document.getElementById("completeAllVisibleBtn");
    var status = document.getElementById("completeAllVisibleStatus");
    if (!btn) return;
    btn.addEventListener("click", function () {
      // "все отображаемые" = the exact rows renderCatalogRows() last drew
      // (state.catalogRenderedRows), i.e. filters already applied - a card
      // hidden by an active filter is not "displayed" and stays untouched.
      var candidates = state.catalogRenderedRows.filter(function (row) {
        if (!row.run_id) return false; // "not_tested" gap rows (query mode) have no card to complete yet
        if (row.standard_complete) return false; // already has all 3 reference passes - nothing to queue
        var tracked = state.completeCardRunStatus[row.run_id];
        return !(tracked && (tracked.state === "queued" || tracked.state === "running"));
      });
      if (!candidates.length) {
        status.textContent = "нечего ставить в очередь (всё завершено или уже в очереди)";
        return;
      }
      btn.disabled = true;
      status.textContent = "ставим в очередь: " + candidates.length + " карточек одним batch-тикетом…";
      // real parallel dispatch (2026-07-13, scripts/complete_cards_batch.py):
      // ONE ticket for the whole batch - AdaptiveScheduler (local) +
      // batch_runner.py (one ssh session, FARMNODE's own thread pool) do the
      // actual fan-out inside that single subprocess, not N queue tickets.
      // remote_host is a plain string, same as campaigns' own --remote-host -
      // not a hardcoded worker registry; drop it (pass null) to run local-only
      // if FARMNODE isn't reachable right now.
      var symbol = candidates[0].symbol;
      var runIds = candidates.map(function (row) { return row.run_id; });
      candidates.forEach(function (row) {
        state.completeCardRunStatus[row.run_id] = { ticketId: null, state: "queued" };
      });
      api("/api/queue", {
        method: "POST",
        body: JSON.stringify({
          type: "complete_cards_batch",
          priority: computeAutomationPriority(),
          args: {
            run_ids: runIds, catalog_dir: "run_catalog/" + state.catalog, symbol: symbol,
            remote_host: "worker@192.0.2.40", remote_fraction: 0.85,
          },
          note: "gui-complete-cards-batch:" + runIds.length + "-cards",
        }),
      }).then(function (ticket) {
        candidates.forEach(function (row) {
          state.completeCardRunStatus[row.run_id] = { ticketId: ticket.id, state: "queued" };
        });
        status.textContent = candidates.length + " карточек поставлено одним batch-тикетом (" + ticket.id + ")";
      }).catch(function (err) {
        candidates.forEach(function (row) {
          state.completeCardRunStatus[row.run_id] = { ticketId: null, state: "failed" };
        });
        status.textContent = "ошибка постановки в очередь: " + err.message;
      }).then(function () {
        btn.disabled = false;
        applyCatalogSortAndRender();
        refreshQueue();
      });
    });
  }

  // ------------------------------------------------------------- baskets --
  // Корзины (2026-07-16, was "полностью макет" - see GLOSSARY_HTML): a
  // basket is created here in Картотека from checked rows (state.selectedRunIds),
  // then managed/analyzed/re-optimized in the Корзины window below.

  function updateCreateBasketBtn() {
    var btn = document.getElementById("createBasketBtn");
    if (!btn) return;
    var n = Object.keys(state.selectedRunIds).length;
    btn.disabled = n === 0;
    btn.textContent = n ? "+ Создать корзину из отмеченных (" + n + ")" : "+ Создать корзину из отмеченных";
  }

  function wireCreateBasket() {
    var btn = document.getElementById("createBasketBtn");
    var status = document.getElementById("createBasketStatus");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var runIds = Object.keys(state.selectedRunIds);
      if (!runIds.length) return;
      if (!state.catalog || state.catalog === ALL_CATALOGS_SENTINEL) {
        alert("выберите конкретный каталог (не «Отобразить все») перед созданием корзины");
        return;
      }
      var name = prompt("Название корзины:");
      if (!name || !name.trim()) return;
      btn.disabled = true;
      status.textContent = "создаём…";
      api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets", {
        method: "POST",
        body: JSON.stringify({ basket_name: name.trim(), run_ids: runIds }),
      }).then(function (res) {
        status.textContent = "корзина «" + name.trim() + "» создана (" + runIds.length + " ножек) — см. окно «Корзины»";
        state.selectedRunIds = {};
        applyCatalogSortAndRender();
        updateCreateBasketBtn();
        refreshBaskets();
      }).catch(function (err) {
        status.textContent = "ошибка: " + err.message;
      }).then(function () {
        btn.disabled = Object.keys(state.selectedRunIds).length === 0;
      });
    });
  }

  function openCatalogFilterMenu(x, y) {
    var items = CATALOG_FILTER_DEFS.map(function (f) {
      var label = f.label + (f.hasThreshold ? " (" + f.unit + catalogFilterState.thresholds[f.key] + ")" : "");
      return {
        label: label, checked: !!catalogFilterState.activeFilters[f.key],
        onClick: function () {
          catalogFilterState.activeFilters[f.key] = !catalogFilterState.activeFilters[f.key];
          applyCatalogSortAndRender();
          return true;
        },
      };
    });
    items.push({ sep: true });
    items.push({ label: "Настроить фильтры…", onClick: function () { openCatalogFilterSettings(); } });
    NevodWM.contextMenu(x, y, items);
  }

  function openCatalogFilterSettings() {
    NevodWM.openModal("Настройка фильтров картотеки", function (body, close) {
      var rowsHtml = CATALOG_FILTER_DEFS.map(function (f) {
        return '<div class="row" style="align-items:center; gap:10px; margin-bottom:8px;">' +
          '<label class="check" style="min-width:260px;"><input type="checkbox" class="cf-enable" data-key="' + f.key + '"' +
          (catalogFilterState.activeFilters[f.key] ? " checked" : "") + ">" + esc(f.label) + "</label>" +
          (f.hasThreshold
            ? '<span class="muted">порог</span><input type="number" class="cf-threshold" data-key="' + f.key + '" value="' + catalogFilterState.thresholds[f.key] + '" style="width:90px;"><span class="muted">' + esc(f.unit) + "</span>"
            : "") + "</div>";
      }).join("");
      body.innerHTML = rowsHtml + '<div class="row" style="margin-top:12px; justify-content:flex-end;"><button class="btn primary" id="cfApplyBtn">Применить</button></div>';
      body.querySelector("#cfApplyBtn").addEventListener("click", function () {
        body.querySelectorAll(".cf-enable").forEach(function (cb) { catalogFilterState.activeFilters[cb.getAttribute("data-key")] = cb.checked; });
        body.querySelectorAll(".cf-threshold").forEach(function (inp) { catalogFilterState.thresholds[inp.getAttribute("data-key")] = parseFloat(inp.value) || 0; });
        applyCatalogSortAndRender();
        close();
      });
    });
  }

  function applyCatalogSortAndRender() {
    var rows = state.displayRows || [];
    if (window.NevodSort && state.catalogSort && state.catalogSort.key) {
      var s = state.catalogSort;
      if (s.key === "symbol") rows = NevodSort.sort(rows, function (r) { return r.symbol || ""; }, s.dir, s.type);
      else rows = NevodSort.sort(rows, function (r) { return catalogAccessor(s.key, r, state.displayMode); }, s.dir, s.type);
    }
    renderCatalogRows(rows, state.displayMode);
  }

  function badgeForStatus(row, mode) {
    if (row.status === "not_tested") return '<span class="badge">не тестировалось</span>';
    if (mode === "browse") {
      // Browse mode's badge stays generic regardless of metric presence -
      // gui/server.py::catalog_cards() DOES now join each card's latest
      // test_run metrics (fixed 2026-07-12), but a card can legitimately
      // have zero test_runs yet (brand new/pruned every trial) without
      // that being a "pruned" signal the way it is in query mode below
      // (which only ever sees rows that already matched a real test_run).
      return '<span class="badge">в картотеке</span>';
    }
    if (row.status === "ok" || row.status === undefined) {
      // Query mode DID match a real test_run for this window - every
      // metric null here means that test_run is a PRUNED trial
      // (margin_check/config.validate() rejected it before it ran), not
      // missing data - "есть данные" would mislead.
      if (row.recovery_factor == null && row.profit == null && row.trades == null) {
        return '<span class="badge warn">без метрик (pruned)</span>';
      }
      return '<span class="badge good">есть данные</span>';
    }
    return '<span class="badge">' + esc(row.status) + "</span>";
  }

  // Performance (real bug, 2026-07-12 - "ощутимо лагает при прокрутке и
  // тыкании... чекбоксы, сортировка"): a catalog can have thousands of
  // rows, all rendered at once (no virtualization yet - a bigger, separate
  // task). The old renderCatalogRows() built one <tr> via createElement +
  // appendChild PER ROW and attached up to 5 addEventListener calls to
  // EACH row (~12,800 listener objects for a 2560-row catalog, recreated
  // on every single sort/filter/column-toggle re-render) - both are
  // classic large-list DOM bottlenecks. Rewritten to (a) build the whole
  // tbody as ONE html string + ONE innerHTML write, and (b) delegate every
  // row action to a SINGLE pair of listeners on the tbody itself, attached
  // ONCE (wireCatalogRowActions, called from init), not per render. A
  // row's full data is looked up from state.catalogRenderedRows[data-idx]
  // rather than re-reading DOM attributes.
  function renderCatalogRows(rows, mode) {
    var tbody = document.getElementById("catalogTableBody");
    var cols = CATALOG_METRICS.filter(function (m) { return catalogColState.visibleCols.indexOf(m.key) !== -1; });
    var totalCols = cols.length + 3; // checkbox + symbol + actions

    var filtered = rows.filter(function (row) {
      // "Режим базы" (task #62/#96 follow-up, 2026-07-18): в mt5_only
      // показываем ТОЛЬКО карточки, для которых сервер (search_space.
      // compat_flags_from_fields - тот же канонический чек, что и /compat
      // и .set-экспорт) реально подтвердил идентичность MT5: ADX-гейт и
      // пробный режим выключены, И vol_ratio зафиксирован в 1.0. Раньше
      // здесь была отдельная, более слабая клиентская проверка (только
      // 2 поля) - убрана, т.к. она давала ложноположительные "MT5-
      // совместимые" карточки (реальный инцидент: GBPJPY, -95% от MT5 при
      // "совместимом" по старому чеку конфиге - см. CORE_LOG.md).
      // row.mt5_compatible === false (не просто falsy) - undefined/null
      // (карточка без этого поля, не индексированная в этом запуске)
      // тоже трактуется как "не MT5-совместима", молчаливого пропуска нет.
      if (state.dbMode === "mt5_only" && row.mt5_compatible !== true) return false;
      return !CATALOG_FILTER_DEFS.some(function (f) {
        return catalogFilterState.activeFilters[f.key] && f.test(row, catalogFilterState.thresholds[f.key]);
      });
    });
    state.catalogRenderedRows = filtered;

    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="' + totalCols + '" class="muted">пусто (или скрыто активными фильтрами)</td></tr>';
      return;
    }

    var rowsHtml = filtered.map(function (row, idx) {
      var note = row.run_id ? state.notesIndex[row.run_id] : null;
      var hasNote = !!note;
      // 2026-07-15, user request: notes on community-set cards (author
      // nick/date/description/links - see scripts/ pipeline that writes
      // them) shown in a different color so they're visually distinct
      // from ordinary manual notes at a glance. No schema change needed -
      // every such note is written with COMMUNITY_NOTE_MARKER as its
      // first line by convention, checked here rather than adding a
      // structured "kind" field notes.py doesn't have.
      var isCommunityNote = hasNote && note.text && note.text.indexOf(COMMUNITY_NOTE_MARKER) === 0;

      var actionsHtml = "";
      if (row.run_id) {
        actionsHtml += '<button class="btn sm act-open">Открыть</button>';
        actionsHtml += '<button class="btn sm act-note' + (isCommunityNote ? " community-note" : hasNote ? " primary" : "") + '" title="' +
          (isCommunityNote ? "Заметка (сет сообщества)" : hasNote ? "Заметка есть" : "Заметка") + '">📝</button>';
        actionsHtml += '<button class="btn sm act-detail" title="Подробности">ℹ</button>';
        var ccStatus = state.completeCardRunStatus[row.run_id];
        var ccLabel = !ccStatus ? "⭐"
          : ccStatus.state === "queued" ? "…"
            : ccStatus.state === "running" ? "⏳"
              : ccStatus.state === "failed" ? "⚠"
                : "⭐";
        var ccDisabled = ccStatus && (ccStatus.state === "queued" || ccStatus.state === "running");
        var ccTitle = !ccStatus ? "Привести карточку к эталону — запустить недостающие эталонные проходы (M1: безлимитный баланс / без копилки / с копилкой)"
          : ccStatus.state === "queued" ? "Задача в очереди"
            : ccStatus.state === "running" ? "Выполняется"
              : ccStatus.state === "failed" ? "Ошибка постановки в очередь — нажмите ещё раз"
                : "Привести карточку к эталону";
        actionsHtml += '<button class="btn sm act-complete"' + (ccDisabled ? " disabled" : "") +
          ' title="' + esc(ccTitle) + '">' + ccLabel + "</button>";
      }
      if (row.status === "not_tested") {
        actionsHtml += '<button class="btn sm primary act-gap">Создать задачу</button>';
      }

      var cellsHtml = row.run_id
        ? '<td><input type="checkbox" class="row-select-cb" data-run-id="' + esc(row.run_id) + '"' +
          (state.selectedRunIds[row.run_id] ? " checked" : "") + "></td>"
        : "<td></td>";
      cellsHtml += "<td>" + esc(row.symbol || "—") + "</td>";
      cols.forEach(function (c) {
        var cls = "num" + (c.key === "recovery_factor" || c.key === "profit" ? " pos" : c.key === "equity_dd" ? " neg" : " muted");
        var titleAttr = CATALOG_NO_SOURCE[c.key]
          ? ' title="нет источника данных в query_catalog() сегодня"'
          : (c.key === "mt5_compatible" && row.mt5_compat_reasons
              ? ' title="' + esc(row.mt5_compat_reasons) + '"'
              : "");
        cellsHtml += '<td class="' + cls + '"' + titleAttr + ">" + catalogFmt(c.key, row, mode) + "</td>";
      });
      var trAttr = 'data-idx="' + idx + '"' + (row.is_pareto  // #27: Pareto-optimal badge
        ? ' style="background:rgba(80,180,90,0.12);" title="★ Парето-оптимальный (недоминируемый) конфиг"' : "");
      return "<tr " + trAttr + ">" + cellsHtml + '<td><div class="actions-cell">' + actionsHtml + "</div></td></tr>";
    }).join("");
    tbody.innerHTML = rowsHtml;
  }

  function catalogRowFromEvent(e) {
    var tr = e.target.closest("tr[data-idx]");
    if (!tr) return null;
    var idx = parseInt(tr.getAttribute("data-idx"), 10);
    return { row: state.catalogRenderedRows[idx], tr: tr, btn: e.target.closest("button") };
  }

  function wireCatalogRowActions() {
    var tbody = document.getElementById("catalogTableBody");
    if (!tbody || tbody.dataset.delegated) return;
    tbody.dataset.delegated = "1";

    // Картотека multi-select (2026-07-16, "+ Создать корзину из отмеченных"):
    // one delegated "change" listener, same one-listener-per-table
    // convention the click handler below already uses for row actions -
    // NOT re-attached per checkbox per render (would repeat the exact
    // per-row-listener perf bug documented above renderCatalogRows()).
    tbody.addEventListener("change", function (e) {
      var cb = e.target.closest(".row-select-cb");
      if (!cb) return;
      var runId = cb.getAttribute("data-run-id");
      if (cb.checked) state.selectedRunIds[runId] = true; else delete state.selectedRunIds[runId];
      updateCreateBasketBtn();
    });

    tbody.addEventListener("click", function (e) {
      var hit = catalogRowFromEvent(e);
      if (!hit || !hit.row || !hit.btn) return;
      var row = hit.row, btn = hit.btn;
      // "Отобразить все" (2026-07-15): every row action below reads
      // state.catalog directly (openReport/openCardDrawer/enqueueCompleteCard/
      // exports all resolve their target catalog this way) - narrowing it to
      // THIS row's real catalog right before dispatch makes every one of
      // those call sites correct with zero further changes, instead of
      // threading a catalog parameter through ~10 functions. Deliberately
      // left narrowed afterward (not restored to the "все" sentinel) - once
      // a user has clicked into one card, follow-up actions (export from the
      // drawer, etc.) should keep targeting that same real catalog.
      if (row._catalog && row._catalog !== state.catalog) state.catalog = row._catalog;

      if (btn.classList.contains("act-open")) {
        openReport(row.run_id);
      } else if (btn.classList.contains("act-note")) {
        openNoteFor(row.run_id);
      } else if (btn.classList.contains("act-detail")) {
        openCardDrawer(row.run_id);
      } else if (btn.classList.contains("act-complete")) {
        var runId = row.run_id;
        enqueueCompleteCard(runId, row.symbol).then(function (ticket) {
          state.completeCardRunStatus[runId] = { ticketId: ticket.id, state: "queued" };
          applyCatalogSortAndRender();
          refreshQueue();
        }).catch(function (err) {
          state.completeCardRunStatus[runId] = { ticketId: null, state: "failed" };
          applyCatalogSortAndRender();
          alert("ошибка постановки в очередь: " + err.message);
        });
      } else if (btn.classList.contains("act-gap")) {
        btn.disabled = true;
        btn.textContent = "ставим в очередь…";
        api("/api/catalog/" + encodeURIComponent(state.catalog) + "/gap_to_ticket", {
          method: "POST",
          body: JSON.stringify({ row: row, n_trials: 30 }),
        }).then(function (tickets) {
          btn.textContent = "в очереди (" + tickets.length + ")";
          refreshQueue();
        }).catch(function (err) {
          btn.disabled = false;
          btn.textContent = "ошибка: " + err.message;
        });
      }
    });

    tbody.addEventListener("contextmenu", function (e) {
      if (!catalogRowFromEvent(e)) return;
      e.preventDefault();
      openCatalogFilterMenu(e.clientX, e.clientY);
    });
  }

  function refreshNotesIndex() {
    return api("/api/notes").then(function (index) {
      state.notesIndex = index || {};
      applyCatalogSortAndRender(); // re-render so the 📝 highlight picks up
    }).catch(function () { /* notes are a nice-to-have highlight, not fatal */ });
  }

  function openNoteFor(runId) {
    var notesInput = document.getElementById("notesRunId");
    if (notesInput) {
      notesInput.value = runId;
      var scWin = notesInput.closest(".win");
      if (scWin) {
        // Found 2026-07-12 (user: "при нажатии на заметка ничего не
        // происходит"): the tab switched and the note loaded correctly
        // even before this fix - but if the window was minimized/closed/
        // scrolled off, none of that was ever VISIBLE. Every other
        // "open X" action (openReport/openCardDrawer/focusVerifyWindow)
        // already shows+fronts+scrolls its target window; this one didn't.
        if (window.NevodWM) {
          scWin.classList.remove("minimized", "closed");
          NevodWM.front(scWin);
        }
        scWin.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
        var notesTab = scWin.querySelector('.tab[data-tab="sc-notes"]');
        if (notesTab) notesTab.click();
      }
      document.getElementById("notesLoadBtn").click();
    }
  }

  // -------------------------------------------------------------- verify --
  // Верификация результата в MT5 (explicit user request, 2026-07-12): a
  // REAL verify_mt5 queue ticket (scripts/verify_catalog_run.py - already
  // real, extended this session to persist its MT5 result as a new
  // engine="mt5" test_run instead of only printing it, so a comparison
  // becomes buildable at all). EA name/tester path are remembered
  // (localStorage) but NOT actually consumed by the backend script today -
  // it has no such CLI flags (confirmed reading manager/task_types.py::
  // _verify_mt5()) - disclosed in the UI, not silently implied to work.
  // Default export filename pattern (ticker_daterange_dd_sharpe) is
  // hardcoded per the user's own instruction to defer making it
  // configurable - see ROADMAP.md.

  var VERIFY_LS_EA = "nevod_verify_ea_name";
  var VERIFY_LS_PATH = "nevod_verify_tester_path";
  var verifyState = { ticketId: null };

  function suggestExportFilename(doc, ext) {
    var runs = doc.test_runs || [];
    var latest = runs.filter(function (t) { return t.engine === "python"; }).slice(-1)[0] || runs[0] || {};
    var period = latest.period || [];
    var dd = latest.equity_max_drawdown != null ? Math.round(latest.equity_max_drawdown)
      : (latest.equity_dd != null ? Math.round(latest.equity_dd) : "na");
    var sharpe = latest.sharpe_ratio != null ? Number(latest.sharpe_ratio).toFixed(2) : "na";
    var range = (period[0] || "").replace(/-/g, "") + "-" + (period[1] || "").replace(/-/g, "");
    return (doc.symbol || "symbol") + "_" + range + "_dd" + dd + "_sharpe" + sharpe + "." + ext;
  }

  function downloadWithSuggestedName(url, filename) {
    // Best-effort native save dialog - Chrome remembers the last folder on
    // its own across showSaveFilePicker calls, no need to track "path"
    // ourselves for this to feel "remembered". Falls back to a plain <a
    // download> click (browser's default download folder) where the API
    // isn't available.
    fetch(url).then(function (r) {
      if (!r.ok) return r.json().then(function (e) { throw new Error(e.error || r.statusText); });
      return r.blob();
    }).then(function (blob) {
      if (window.showSaveFilePicker) {
        window.showSaveFilePicker({ suggestedName: filename }).then(function (handle) {
          return handle.createWritable().then(function (w) { return w.write(blob).then(function () { return w.close(); }); });
        }).catch(function () { /* user cancelled - not an error */ });
      } else {
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(a.href);
      }
    }).catch(function (err) { alert(err.message); });
  }

  function focusVerifyWindow(runId) {
    var w = Array.prototype.slice.call(document.querySelectorAll(".win"))
      .find(function (x) { return x.getAttribute("data-title") === "Верификация результата в MT5"; });
    if (!w || !window.NevodWM) return;
    w.classList.remove("minimized", "closed");
    NevodWM.front(w);
    w.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
    var input = document.getElementById("verifyRunId");
    if (input && runId) input.value = runId;
  }

  function wireVerify() {
    var eaInput = document.getElementById("verifyEaName");
    var pathInput = document.getElementById("verifyTesterPath");
    try {
      eaInput.value = localStorage.getItem(VERIFY_LS_EA) || eaInput.value;
      pathInput.value = localStorage.getItem(VERIFY_LS_PATH) || "";
    } catch (e) { /* localStorage unavailable (private mode etc) - not fatal */ }
    eaInput.addEventListener("change", function () {
      try { localStorage.setItem(VERIFY_LS_EA, eaInput.value); } catch (e) { /* ignore */ }
    });
    pathInput.addEventListener("change", function () {
      try { localStorage.setItem(VERIFY_LS_PATH, pathInput.value); } catch (e) { /* ignore */ }
    });

    document.getElementById("verifyBrowseBtn").addEventListener("click", function () {
      if (window.showDirectoryPicker) {
        window.showDirectoryPicker().then(function (handle) {
          pathInput.value = handle.name;
          try { localStorage.setItem(VERIFY_LS_PATH, pathInput.value); } catch (e) { /* ignore */ }
        }).catch(function () { /* user cancelled */ });
      } else {
        alert("Браузер не поддерживает нативный выбор папки — введите путь вручную.");
        pathInput.focus();
      }
    });

    document.getElementById("verifyRunBtn").addEventListener("click", function () {
      var runId = document.getElementById("verifyRunId").value.trim();
      var status = document.getElementById("verifyStatus");
      if (!runId) { status.textContent = "укажите run_id"; return; }
      if (!state.catalog) { status.textContent = "нет выбранного каталога"; return; }
      // W5 (ROADMAP.md, user-drafted wording) - the real MT5 terminal
      // window is unhidden and MUST stay visible+unminimized for the
      // WHOLE pass (tester_control reads the Start/Stop button's pixel
      // color - see scripts/verify_catalog_run.py's _show_terminal_window()/
      // _hide_terminal_window() calls, which this ticket triggers once the
      // daemon actually runs it - could be a while from now if the queue is
      // busy, hence warning HERE, at the moment of queueing, not trying to
      // time a live OS notification to the pass's actual (unpredictable)
      // start).
      if (!confirm(
        "Пока идёт проверка в MT5, не сворачивайте окно терминала (кнопку «_» не нажимайте) — " +
        "это остановит проверку. Переключаться на другие окна и программы можно свободно. " +
        "Дождитесь сообщения о завершении.\n\nПоставить сверку в очередь?"
      )) return;
      status.textContent = "ставим в очередь…";
      api("/api/queue", {
        method: "POST",
        body: JSON.stringify({
          type: "verify_mt5",
          args: { run_id: runId, catalog_dir: "run_catalog/" + state.catalog },
          note: "gui-verify:" + runId,
        }),
      }).then(function (ticket) {
        verifyState.ticketId = ticket.id;
        status.textContent = "тикет " + ticket.id + " в очереди — см. «Очередь задач»";
        document.getElementById("verifyReport").innerHTML = "";
        refreshQueue();
      }).catch(function (err) { status.textContent = "ошибка: " + err.message; });
    });
  }

  function checkCompleteCardTicketsCompletion(tickets) {
    // "проброс в статусы и таски" (explicit user request, 2026-07-12):
    // Картотека's row-level "К эталону" button - the button label/disabled
    // state (see renderCatalogRows) reflects live ticket status via
    // state.completeCardRunStatus, updated here on every 5s queue poll.
    //
    // REAL BUG fixed 2026-07-12 (user report: "тормозит... кнопки
    // реагируют с задержкой"): the `else` branch below used to call
    // applyCatalogSortAndRender() UNCONDITIONALLY on every single call -
    // i.e. every 5s, forever, for the entire session, rebuilding the
    // WHOLE (possibly 2560-row) table even when NOTHING had changed
    // (state.completeCardRunStatus empty or every tracked ticket still
    // "queued"). That's a full-table rebuild competing for the main
    // thread every 5 seconds in the background - exactly what produces
    // "even the cursor lags turning into a pointer". Now only re-renders
    // when a tracked ticket's state actually changed.
    var anyDone = false;
    var anyChanged = false;
    Object.keys(state.completeCardRunStatus).forEach(function (runId) {
      var tracked = state.completeCardRunStatus[runId];
      if (!tracked.ticketId || tracked.state === "done" || tracked.state === "failed") return;
      var t = tickets.find(function (x) { return x.id === tracked.ticketId; });
      if (!t) return;
      if (t.state !== tracked.state) {
        tracked.state = t.state;
        anyChanged = true;
        if (t.state === "done") anyDone = true;
        if (t.state === "failed") {
          // show "ошибка" for a bit, then reset so the button is clickable
          // again (retry) instead of staying stuck forever
          setTimeout(function () {
            if (state.completeCardRunStatus[runId] === tracked) {
              delete state.completeCardRunStatus[runId];
              applyCatalogSortAndRender();
            }
          }, 4000);
        }
      }
    });
    if (anyDone) {
      // a "done" ticket means real new test_runs/visibility changes for
      // that card - reload the whole list so has_infinite_balance/
      // has_piggy_bank/standard_complete reflect them, not just the
      // button (the row's own updated flags ARE the confirmation, no
      // need for a lingering "done" label).
      Object.keys(state.completeCardRunStatus).forEach(function (runId) {
        if (state.completeCardRunStatus[runId].state === "done") delete state.completeCardRunStatus[runId];
      });
      refreshCatalogView();
    } else if (anyChanged) {
      applyCatalogSortAndRender();
    }
  }

  function checkVerifyTicketCompletion(tickets) {
    if (!verifyState.ticketId) return;
    var t = tickets.find(function (x) { return x.id === verifyState.ticketId; });
    if (!t) return;
    var status = document.getElementById("verifyStatus");
    if (t.state === "done") {
      status.textContent = "готово — строим сверку…";
      renderVerifyReport(t.args.run_id);
      verifyState.ticketId = null;
    } else if (t.state === "failed") {
      status.textContent = "ошибка проверки — см. лог тикета в «Очередь задач»";
      verifyState.ticketId = null;
    }
  }

  function renderVerifyReport(runId) {
    var container = document.getElementById("verifyReport");
    container.innerHTML = '<div class="muted">загрузка…</div>';
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId))
      .then(function (doc) {
        var byEngine = {};
        (doc.test_runs || []).forEach(function (tr) { byEngine[tr.engine] = tr; });
        var py = byEngine.python, mt5 = byEngine.mt5;
        var html = "";
        if (py && mt5) {
          var keys = Object.keys(py).filter(function (k) {
            return typeof py[k] === "number" && typeof mt5[k] === "number";
          }).sort();
          var rows = keys.map(function (k) {
            var gap = py[k] ? (mt5[k] - py[k]) / Math.abs(py[k]) * 100 : null;
            return "<tr><td>" + esc(k) + '</td><td class="num">' + py[k].toFixed(4) + '</td><td class="num">' + mt5[k].toFixed(4) +
              '</td><td class="num ' + (gap != null && Math.abs(gap) > 3 ? "neg" : "") + '">' + (gap != null ? gap.toFixed(2) + "%" : "—") + "</td></tr>";
          }).join("");
          html += '<div class="tablewrap"><table><thead><tr><th>метрика</th><th>Nevod</th><th>Setka MT5</th><th>расхожд.</th></tr></thead><tbody>' + rows + "</tbody></table></div>";
        } else {
          html += '<div class="muted">нет обоих движков (python и mt5) для сверки ещё</div>';
        }
        var cfgKeys = Object.keys(doc.config || {});
        var cfgSummary = cfgKeys.slice(0, 6).map(function (k) { return k + "=" + doc.config[k]; }).join(", ");
        html += '<div class="lockednote" style="margin-top:8px;">параметры: ' + esc(cfgSummary) + (cfgKeys.length > 6 ? "…" : "") + "</div>";
        html += '<div class="row" style="margin-top:10px; gap:6px; flex-wrap:wrap;">' +
          '<button class="btn sm" id="vrOpenHtml">Открыть в новой вкладке</button>' +
          '<button class="btn sm" id="vrSave">Сохранить</button>' +
          '<button class="btn sm" id="vrNote">В личные заметки</button>' +
          '<button class="btn sm" id="vrSetka">Сохранить как .set Setka</button>' +
          '<button class="btn sm" id="vrNevod">Сохранить как Nevod JSON</button>' +
          "</div>";
        container.innerHTML = html;

        var reportUrl = "/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId) + "/report.html";
        document.getElementById("vrOpenHtml").addEventListener("click", function () { window.open(reportUrl, "_blank"); });
        document.getElementById("vrSave").addEventListener("click", function () {
          downloadWithSuggestedName(reportUrl, suggestExportFilename(doc, "html"));
        });
        document.getElementById("vrNote").addEventListener("click", function () {
          var text = "Верификация MT5 " + runId + ": " + (py && mt5 ? "сверка построена, см. отчёт" : "нет данных обоих движков");
          api("/api/notes/" + encodeURIComponent(runId), { method: "POST", body: JSON.stringify({ text: text }) })
            .then(function () { alert("сохранено в заметки"); }).catch(function (err) { alert(err.message); });
        });
        document.getElementById("vrSetka").addEventListener("click", function () {
          var url = "/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId) + "/export/set";
          downloadWithSuggestedName(url, suggestExportFilename(doc, "set"));
        });
        document.getElementById("vrNevod").addEventListener("click", function () {
          var url = "/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId) + "/export/nevod";
          downloadWithSuggestedName(url, suggestExportFilename(doc, "json"));
        });
      })
      .catch(function (err) { container.innerHTML = '<div class="neg">' + esc(err.message) + "</div>"; });
  }

  // --------------------------------------------------------------- drawer --
  // Картотека card-detail drawer (explicit user request, 2026-07-12):
  // slides out to the right of the Картотека window, height-matched to it,
  // human-readable JSON + real export actions (Setka .set - blocked
  // server-side too when incompatible, Nevod config JSON, standalone HTML
  // report in a new tab).

  var drawerState = { runId: null, doc: null };

  function positionCardDrawer() {
    var drawer = document.getElementById("cardDrawer");
    var catWin = document.querySelector('.win[data-title="Картотека"]');
    if (!drawer || !catWin) return;
    var rect = catWin.getBoundingClientRect();
    drawer.style.left = (rect.right + 8) + "px";
    drawer.style.top = rect.top + "px";
    drawer.style.height = rect.height + "px";
    drawer.style.width = "300px";
  }

  function closeCardDrawer() {
    var drawer = document.getElementById("cardDrawer");
    if (drawer) drawer.classList.remove("open");
    drawerState.runId = null;
  }

  function kvRow(k, v) {
    return '<div class="k">' + esc(k) + '</div><div class="v">' + esc(v == null ? "—" : String(v)) + "</div>";
  }

  function openCardDrawer(runId) {
    if (!state.catalog) return;
    drawerState.runId = runId;
    var drawer = document.getElementById("cardDrawer");
    var titleEl = document.getElementById("cardDrawerTitle");
    var body = document.getElementById("cardDrawerBody");
    titleEl.textContent = "Карточка · " + runId;
    body.innerHTML = '<div class="muted">загрузка…</div>';
    positionCardDrawer();
    drawer.classList.add("open");

    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId))
      .then(function (doc) {
        drawerState.doc = doc; // cached for the export buttons' unified filename
        var testRuns = doc.test_runs || [];
        var basicKv = ["run_id", "symbol", "direction", "broker", "created_at", "param_hash"]
          .map(function (k) { return kvRow(k, doc[k]); }).join("");
        var scores = doc.scores || {};
        var scoresKv = ["overall", "robustness", "safety"]
          .map(function (k) { return kvRow(k, scores[k]); }).join("");
        var trHtml = testRuns.map(function (tr, i) {
          var period = tr.period || [];
          var rows = Object.keys(tr).filter(function (k) {
            return k !== "period" && k !== "cycles" && k !== "hourly_curves" && typeof tr[k] !== "object";
          }).map(function (k) { return kvRow(k, tr[k]); }).join("");
          return '<div class="muted" style="margin:8px 0 4px;">test_runs[' + i + "] · " + esc(period[0] || "") + " → " + esc(period[1] || "") + '</div><div class="kv">' + rows + "</div>";
        }).join("");
        var cfg = doc.config || {};

        body.innerHTML =
          '<div class="muted" style="margin-bottom:4px;">основное</div><div class="kv">' + basicKv + "</div>" +
          '<div class="muted" style="margin-bottom:4px;">оценки</div><div class="kv">' + scoresKv + "</div>" +
          (trHtml || '<div class="muted">test_runs пусто</div>') +
          '<div class="muted" style="margin:10px 0 4px;">подводный профиль <span class="muted" style="font-size:11px;">(хронический плавающий минус)</span></div>' +
          '<div class="kv" id="cardDrawerUnderwaterKv"><div class="v">загрузка…</div></div>' +
          '<div class="muted" style="margin:10px 0 4px;">config (' + Object.keys(cfg).length + ' полей, порядок как в Setka)</div>' +
          '<div class="kv" id="cardDrawerCfgKv"><div class="v">загрузка…</div></div>';

        // Underwater profile - chronic shallow-float metric (server computes
        // it lazily from hourly_curves; seismo only flags <-10% deposit, this
        // shows the shallow-but-constant state below that radar).
        fillUnderwaterPanel(runId);

        // Real Setka order/names (explicit user request, 2026-07-12: "при
        // раскрытии карточки прогона параметры НЕ приведены к формату
        // setka") - /api/params is already sorted with Nevod-only fields
        // (no real .set input) trailing last, so filtering it down to just
        // the fields THIS card's config actually has, in that same order,
        // satisfies "не-сеточные параметры перенеси в конце списка" for free.
        api("/api/params?symbol=" + encodeURIComponent(doc.symbol || "EURUSD"))
          .then(function (paramRows) {
            var cfgKv = paramRows
              .filter(function (r) { return Object.prototype.hasOwnProperty.call(cfg, r.field); })
              .map(function (r) { return kvRow(r.setka_name || r.field, cfg[r.field]); })
              .join("");
            var el = document.getElementById("cardDrawerCfgKv");
            if (el) el.innerHTML = cfgKv || '<div class="v">пусто</div>';
          })
          .catch(function () {
            // fall back to the raw field order rather than leaving "загрузка…" stuck
            var el = document.getElementById("cardDrawerCfgKv");
            if (el) el.innerHTML = Object.keys(cfg).sort().map(function (k) { return kvRow(k, cfg[k]); }).join("");
          });
      })
      .catch(function (err) {
        body.innerHTML = '<div class="neg">' + esc(err.message) + "</div>";
      });

    var setBtn = document.getElementById("drawerExportSetBtn");
    var note = document.getElementById("drawerSetIncompatNote");
    setBtn.disabled = true;
    note.style.display = "none";
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId) + "/compat")
      .then(function (compat) {
        setBtn.disabled = !compat.compatible;
        if (!compat.compatible) {
          note.style.display = "block";
          note.textContent = "несовместимо с setka: " + compat.reasons.join("; ");
        }
      })
      .catch(function () { setBtn.disabled = true; });
  }

  // Underwater profile metric metadata: label + tooltip + good/bad bands
  // (invert=true means LOWER is safer, same convention as the seismo tips).
  var UNDERWATER_META = {
    underwater_score: { label: "Балл (сводный)", unit: "",
      tip: "хроническая тяжесть = доля времени под водой × типичная глубина; ниже — спокойнее", good: 1, bad: 4, invert: true },
    pct_underwater: { label: "Под водой", unit: "%",
      tip: "доля часов, когда суммарный плавающий < ~0 (глубже 0.05% депо)", good: 30, bad: 70, invert: true },
    median_depth_pct: { label: "Типичная глубина", unit: "%",
      tip: "медианная глубина плавающего минуса КОГДА под водой, % депозита", good: 2, bad: 8, invert: true },
    p90_depth_pct: { label: "Глубина p90", unit: "%",
      tip: "90-й перцентиль глубины под водой, % депозита", good: 5, bad: 15, invert: true },
    worst_float_pct: { label: "Худший минус", unit: "%",
      tip: "самый глубокий внутричасовой плавающий минус (floating_min), % депозита", good: 10, bad: 30, invert: true },
    longest_spell_hours: { label: "Дольше всего под водой", unit: "ч",
      tip: "самая длинная НЕПРЕРЫВНАЯ полоса под водой, часов", good: 168, bad: 2160, invert: true },
    below_seismo_pct: { label: "Глубже -10% (seismo)", unit: "%",
      tip: "доля времени глубже -10% депо — пересечение с зоной, которую видит seismo", good: 1, bad: 10, invert: true },
  };

  function fillUnderwaterPanel(runId) {
    if (!state.catalog) return;
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId) + "/underwater")
      .then(function (res) {
        var el = document.getElementById("cardDrawerUnderwaterKv");
        if (!el) return;
        if (!res || !res.available) {
          el.innerHTML = '<div class="v muted">' + esc((res && res.reason) || "недоступно") + "</div>";
          return;
        }
        var p = res.profile || {};
        // headline first, then depth/duration detail
        var order = ["underwater_score", "pct_underwater", "median_depth_pct",
                     "p90_depth_pct", "worst_float_pct", "longest_spell_hours", "below_seismo_pct"];
        el.innerHTML = order.map(function (k) {
          var meta = UNDERWATER_META[k];
          if (!meta || p[k] == null) return "";
          var v = Number(p[k]);
          var cls = "";
          if (meta.good != null) {
            var lo = meta.invert ? meta.good : meta.bad, hi = meta.invert ? meta.bad : meta.good;
            if (v <= lo) cls = "pos"; else if (v >= hi) cls = "neg";
          }
          var shown = (Number.isInteger(v) ? v : v.toFixed(2)) + (meta.unit ? " " + meta.unit : "");
          return '<div class="k" title="' + esc(meta.tip) + '">' + esc(meta.label) + "</div>" +
                 '<div class="v ' + cls + '" title="' + esc(meta.tip) + '">' + esc(shown) + "</div>";
        }).join("") || '<div class="v muted">нет метрик</div>';
      })
      .catch(function (err) {
        var el = document.getElementById("cardDrawerUnderwaterKv");
        if (el) el.innerHTML = '<div class="v muted">ошибка: ' + esc(err.message) + "</div>";
      });
  }

  function wireCardDrawer() {
    var catWin = document.querySelector('.win[data-title="Картотека"]');
    if (catWin && window.MutationObserver) {
      // drag/resize mutate style.left/top/width/height directly (winchrome.js)
      // - reposition the drawer reactively instead of polling.
      new MutationObserver(function () {
        var drawer = document.getElementById("cardDrawer");
        if (!drawer || !drawer.classList.contains("open")) return;
        if (catWin.classList.contains("minimized") || catWin.classList.contains("closed")) closeCardDrawer();
        else positionCardDrawer();
      }).observe(catWin, { attributes: true, attributeFilter: ["style", "class"] });
    }
    document.getElementById("cardDrawerClose").addEventListener("click", closeCardDrawer);
    document.getElementById("drawerExportSetBtn").addEventListener("click", function () {
      if (!drawerState.runId || !state.catalog) return;
      var url = "/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(drawerState.runId) + "/export/set";
      // Unified naming (explicit user request, 2026-07-12: "экспорт файла
      // настроек не по ЕДИНОМУ формату наименования") - same
      // suggestExportFilename()/downloadWithSuggestedName() the
      // Верификация window's export buttons already use, not the raw
      // server Content-Disposition ({run_id}.set).
      if (drawerState.doc) downloadWithSuggestedName(url, suggestExportFilename(drawerState.doc, "set"));
      else window.open(url, "_blank");
    });
    document.getElementById("drawerExportNevodBtn").addEventListener("click", function () {
      if (!drawerState.runId || !state.catalog) return;
      var url = "/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(drawerState.runId) + "/export/nevod";
      if (drawerState.doc) downloadWithSuggestedName(url, suggestExportFilename(drawerState.doc, "json"));
      else window.open(url, "_blank");
    });
    document.getElementById("drawerOpenHtmlBtn").addEventListener("click", function () {
      if (!drawerState.runId || !state.catalog) return;
      window.open("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(drawerState.runId) + "/report.html", "_blank");
    });
  }

  // -------------------------------------------------------------- report --

  var reportState = { runId: null, kind: "balance" };

  function cssVarValue(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function fmtSignedMoney(v) {
    if (v == null) return "—";
    var s = Number(v).toLocaleString("ru-RU", { maximumFractionDigits: 2 });
    return (v > 0 ? "+" : "") + s;
  }

  // trades table (#28): render a card's cycles (persisted by a slow_verify
  // python_slow run) - direction / open-close / levels / profit / reason.
  function renderReportTrades(cycles) {
    var head = document.getElementById("reportTradesHead");
    var body = document.getElementById("reportTradesBody");
    if (!head || !body) return;
    if (!cycles || !cycles.length) {
      head.innerHTML = "";
      body.innerHTML = '<tr><td class="muted" style="font-size:11px;">нет сохранённых сделок — прогони кандидата через «Fast→slow» (медленный движок сохраняет циклы)</td></tr>';
      return;
    }
    head.innerHTML = "<tr><th>#</th><th>напр.</th><th>откр.</th><th>закр.</th><th>ур.</th><th>ч</th><th>профит</th><th>причина</th></tr>";
    body.innerHTML = cycles.map(function (c, i) {
      var p = c.profit;
      var pcls = p > 0 ? "pos" : (p < 0 ? "neg" : "");
      return "<tr><td>" + (i + 1) + "</td><td>" + esc(c.direction || "") + "</td>" +
        '<td class="num">' + esc(String(c.open_time || "").slice(0, 16)) + "</td>" +
        '<td class="num">' + esc(String(c.close_time || "—").slice(0, 16)) + "</td>" +
        '<td class="num">' + (c.levels != null ? c.levels : "—") + "</td>" +
        '<td class="num">' + (c.lifetime_hours != null ? Number(c.lifetime_hours).toFixed(1) : "—") + "</td>" +
        '<td class="num ' + pcls + '">' + (p != null ? fmtSignedMoney(p) : "—") + "</td>" +
        '<td class="muted">' + esc(c.close_reason || (c.closed ? "" : "открыт")) + "</td></tr>";
    }).join("");
  }

  function openReport(runId) {
    if (!state.catalog) return;
    reportState.runId = runId;
    var titleEl = document.getElementById("reportTitle");
    var metaEl = document.getElementById("reportMeta");
    var compatEl = document.getElementById("reportCompat");
    var metricsEl = document.getElementById("reportMetrics");
    titleEl.textContent = "Отчёт · " + runId;
    metaEl.textContent = "загрузка…";
    compatEl.textContent = "н/д";
    compatEl.className = "badge";

    var reportWin = titleEl.closest(".win");
    if (reportWin && window.NevodWM) {
      reportWin.classList.remove("minimized", "closed");
      NevodWM.front(reportWin);
    }

    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(runId))
      .then(function (doc) {
        var testRuns = doc.test_runs || [];
        var latest = testRuns[testRuns.length - 1];
        var period = latest ? (latest.period || []) : [];
        metaEl.textContent = (doc.symbol || "—") + " · " + (period[0] || "—") + " → " + (period[1] || "—") +
          (latest && latest.engine ? " · " + latest.engine : "");
        // W1/W2: the card-detail panel doesn't call the real per-card
        // /compat endpoint yet (task #62/#96 follow-up, 2026-07-18 wired
        // it into the BROWSE table's mt5_compatible column instead -
        // catalog_cards()/query_catalog() rows, not this doc-based detail
        // view) - still honestly "н/д" here, not fabricated, but this is
        // now a real, closeable follow-up (call GET /api/catalog/<name>/
        // card/<run_id>/compat), not a "doesn't exist anywhere" gap.
        compatEl.textContent = "MT5-совместимость: н/д";

        var netProfit = latest ? (latest.net_profit != null ? latest.net_profit : null) : null;
        var recF = latest ? (latest.equity_recovery_factor != null ? latest.equity_recovery_factor : latest.recovery_factor) : null;
        var dd = latest ? (latest.equity_max_drawdown != null ? latest.equity_max_drawdown : latest.equity_dd) : null;
        var trades = latest ? latest.trades : null;

        metricsEl.innerHTML =
          '<div class="metric"><div class="k">Net Profit</div><div class="v ' + (netProfit > 0 ? "pos" : netProfit < 0 ? "neg" : "") + '">' + fmtSignedMoney(netProfit) + "</div></div>" +
          '<div class="metric"><div class="k">Recovery F.</div><div class="v ' + (recF > 0 ? "pos" : "") + '">' + (recF != null ? Number(recF).toFixed(2) : "—") + "</div></div>" +
          '<div class="metric"><div class="k">Просадка</div><div class="v ' + (dd ? "neg" : "") + '">' + (dd != null ? "−" + Number(dd).toFixed(2) : "—") + "</div></div>" +
          '<div class="metric"><div class="k">Сделок</div><div class="v">' + (trades != null ? trades : "—") + "</div></div>";

        // trades table: newest test_run that carries cycles (a python_slow run)
        var trCyc = null;
        for (var ci = testRuns.length - 1; ci >= 0; ci--) {
          if (testRuns[ci] && testRuns[ci].cycles && testRuns[ci].cycles.length) { trCyc = testRuns[ci]; break; }
        }
        renderReportTrades(trCyc ? trCyc.cycles : []);
      })
      .catch(function (err) {
        metaEl.textContent = "ошибка: " + err.message;
      });

    loadReportCurve(reportState.kind);
  }

  function loadReportCurve(kind) {
    reportState.kind = kind;
    var balBtn = document.getElementById("reportKindBalance");
    var eqBtn = document.getElementById("reportKindEquity");
    if (balBtn) balBtn.classList.toggle("primary", kind === "balance");
    if (eqBtn) eqBtn.classList.toggle("primary", kind === "equity");
    var container = document.getElementById("reportChartContainer");
    if (!container) return;
    if (!reportState.runId || !window.NevodChart) {
      container.innerHTML = '<div class="muted" style="padding:8px;">откройте карточку в Картотеке («Открыть»)</div>';
      return;
    }
    container.innerHTML = '<div class="muted" style="padding:8px;">загрузка графика…</div>';
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/card/" + encodeURIComponent(reportState.runId) + "/curve?kind=" + kind)
      .then(function (curve) {
        NevodChart.mount(container, curve.points, {
          title: (kind === "balance" ? "Баланс" : "Эквити") + " · " + reportState.runId,
          color: cssVarValue(kind === "balance" ? "--accent" : "--good"),
        });
      })
      .catch(function (err) {
        container.innerHTML = '<div class="muted" style="padding:8px;">' + esc(err.message) + "</div>";
      });
  }

  function wireReportKindToggle() {
    var balBtn = document.getElementById("reportKindBalance");
    var eqBtn = document.getElementById("reportKindEquity");
    if (balBtn) balBtn.addEventListener("click", function () { loadReportCurve("balance"); });
    if (eqBtn) eqBtn.addEventListener("click", function () { loadReportCurve("equity"); });
    var verifyBtn = document.getElementById("reportVerifyBtn");
    if (verifyBtn) verifyBtn.addEventListener("click", function () { focusVerifyWindow(reportState.runId); });
  }

  // ------------------------------------------------------- cascading filter --
  // Broker -> dates -> ticker(s), one dropdown at a time, "+ Добавить тикер"
  // for more rows - all options are REAL values pulled from the current
  // catalog's own cards (state.masterRows), not a hardcoded symbol list.

  function distinctBrokers() {
    var set = {};
    state.masterRows.forEach(function (r) { if (r.broker) set[r.broker] = true; });
    if (state.mt5Detected.broker) set[state.mt5Detected.broker] = true;
    return Object.keys(set).sort();
  }

  function distinctSymbols(broker) {
    var set = {};
    state.masterRows.forEach(function (r) {
      if (broker && (r.broker || "") !== broker) return;
      if (r.symbol) set[r.symbol] = true;
    });
    // Real tradeable symbols from a connected MT5 terminal (explicit user
    // request, 2026-07-12: "список тикеров пустой, подтяни из терминала")
    // - merged in, not a replacement, so catalog-derived symbols (which
    // might belong to a different/no-longer-connected broker) stay visible.
    if (state.mt5Detected.broker && (!broker || broker === state.mt5Detected.broker)) {
      state.mt5Detected.symbols.forEach(function (s) { set[s.symbol] = true; });
    }
    // "тикеры, тиков к которым ещё нет, отображаться не должны" (explicit
    // user request, 2026-07-14): mt5Detected.symbols above is the BROKER's
    // full tradeable list (hundreds of symbols), unrelated to whether this
    // project has ever fetched ticks for one - and even a catalog-derived
    // symbol could have had its cache entry deleted since. cachedSymbols
    // (loadCachedSymbols(), null until that first resolves) is the actual
    // "has ticks" ground truth - null means "not loaded yet", don't hide
    // everything while waiting on it.
    var cached = state.cachedSymbols;
    var names = Object.keys(set);
    if (cached) names = names.filter(function (s) { return cached.indexOf(s) !== -1; });
    return names.sort();
  }

  function loadCachedSymbols() {
    return api("/api/tick_cache/symbols").then(function (data) {
      state.cachedSymbols = data.symbols || [];
    }).catch(function () {
      state.cachedSymbols = null; // stay unfiltered rather than hide everything on a transient fetch error
    });
  }

  function symbolSpecTooltip(sym) {
    var spec = state.mt5Detected.symbols.find(function (s) { return s.symbol === sym; });
    if (!spec) return "";
    return "спред " + spec.spread + " п. · лот " + spec.volume_min + "–" + spec.volume_max +
      " (шаг " + spec.volume_step + ") · контракт " + spec.contract_size +
      " · своп L/S " + spec.swap_long + "/" + spec.swap_short +
      (spec.description ? " · " + spec.description : "");
  }

  function populateSymbolSelect(select, preferred) {
    var broker = document.getElementById("filterBroker").value;
    var symbols = distinctSymbols(broker);
    var prev = preferred || select.value;
    select.innerHTML = "";
    symbols.forEach(function (sym) {
      var opt = document.createElement("option");
      opt.value = sym; opt.textContent = sym;
      var tip = symbolSpecTooltip(sym);
      if (tip) opt.title = tip;
      select.appendChild(opt);
    });
    if (symbols.indexOf(prev) !== -1) select.value = prev;
  }

  function addSymbolRow(preferred) {
    var container = document.getElementById("filterSymbolRows");
    var row = document.createElement("div");
    row.className = "row";
    row.style.gap = "6px";
    var select = document.createElement("select");
    select.className = "filter-symbol-select";
    select.style.cssText = "flex:1; font-family:var(--font-ui); font-size:12.5px; background:var(--panel); border:1px solid var(--border-strong); border-radius:var(--radius); padding:5px 7px; color:var(--text);";
    var removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "btn sm";
    removeBtn.textContent = "✕";
    removeBtn.title = "Убрать тикер";
    removeBtn.addEventListener("click", function () {
      if (container.children.length > 1) row.remove();
    });
    row.appendChild(select);
    row.appendChild(removeBtn);
    container.appendChild(row);
    populateSymbolSelect(select, preferred);
    return select;
  }

  function refreshSymbolCounter() {
    var broker = document.getElementById("filterBroker").value;
    var el = document.getElementById("symbolAvailCount");
    if (el) el.textContent = "доступно тикеров в базе: " + distinctSymbols(broker).length;
  }

  function resetFilterUI() {
    var brokerSelect = document.getElementById("filterBroker");
    // A profile-restored broker (state.pendingBroker, see applyUserSettings())
    // takes priority over whatever's currently selected, applied once then
    // cleared - otherwise falls back to preserving the current selection
    // across a catalog switch, same as before.
    var prevBroker = state.pendingBroker || brokerSelect.value;
    state.pendingBroker = null;
    brokerSelect.innerHTML = '<option value="">Все брокеры</option>';
    distinctBrokers().forEach(function (b) {
      var opt = document.createElement("option");
      opt.value = b; opt.textContent = b;
      brokerSelect.appendChild(opt);
    });
    if (distinctBrokers().indexOf(prevBroker) !== -1) brokerSelect.value = prevBroker;

    document.getElementById("filterSymbolRows").innerHTML = "";
    addSymbolRow();
    refreshSymbolCounter();
  }

  function wireCascadingFilter() {
    var brokerSelect = document.getElementById("filterBroker");
    var addBtn = document.getElementById("addTickerBtn");
    if (!brokerSelect || !addBtn) return;
    brokerSelect.addEventListener("change", function () {
      document.querySelectorAll(".filter-symbol-select").forEach(function (sel) { populateSymbolSelect(sel); });
      refreshSymbolCounter();
      saveCurrentProfile(); // explicit user request: "запоминаем последнего выбранного брокера"
    });
    addBtn.addEventListener("click", function () { addSymbolRow(); });
  }

  function populateLaunchSymbolSelect() {
    var sel = document.getElementById("launchSymbol");
    if (!sel) return;
    var prev = sel.value;
    var symbols = distinctSymbols(null);
    if (!symbols.length) return; // keep the hardcoded EURUSD/XAUUSD/GBPUSD fallback until something real exists
    sel.innerHTML = "";
    symbols.forEach(function (sym) {
      var opt = document.createElement("option");
      opt.value = sym; opt.textContent = sym;
      var tip = symbolSpecTooltip(sym);
      if (tip) opt.title = tip;
      sel.appendChild(opt);
    });
    if (symbols.indexOf(prev) !== -1) sel.value = prev;
  }

  function wireDetectBroker() {
    var btn = document.getElementById("detectBrokerBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var status = document.getElementById("detectBrokerStatus");
      status.textContent = "подключение к терминалу…";
      btn.disabled = true;
      api("/api/mt5/detect").then(function (data) {
        state.mt5Detected = { broker: data.broker, symbols: data.symbols };
        status.textContent = "найдено: " + data.broker + " · " + data.symbols.length + " тикеров";
        var brokerSelect = document.getElementById("filterBroker");
        var hadOption = Array.prototype.some.call(brokerSelect.options, function (o) { return o.value === data.broker; });
        if (!hadOption) {
          var opt = document.createElement("option");
          opt.value = data.broker; opt.textContent = data.broker;
          brokerSelect.appendChild(opt);
        }
        brokerSelect.value = data.broker;
        document.querySelectorAll(".filter-symbol-select").forEach(function (sel) { populateSymbolSelect(sel); });
        refreshSymbolCounter();
        populateLaunchSymbolSelect();
        btn.disabled = false;
      }).catch(function (err) {
        status.textContent = "не удалось подключиться: " + err.message;
        btn.disabled = false;
      });
    });
  }

  function wireFilter() {
    var btn = document.getElementById("applyFilterBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var broker = document.getElementById("filterBroker").value;
      var symbols = Array.prototype.slice.call(document.querySelectorAll(".filter-symbol-select"))
        .map(function (s) { return s.value; })
        .filter(function (v, i, arr) { return v && arr.indexOf(v) === i; });
      var from = document.getElementById("filterFrom").value;
      var to = document.getElementById("filterTo").value;
      var status = document.getElementById("filterStatus");
      if (!symbols.length || !from || !to) {
        status.textContent = "укажите хотя бы один тикер и обе даты";
        status.className = "neg";
        return;
      }
      var requests = symbols.map(function (sym) { return { symbol: sym, date_from: from, date_to: to }; });
      status.textContent = "запрос…";
      status.className = "muted";
      api("/api/catalog/" + encodeURIComponent(state.catalog) + "/query", {
        method: "POST",
        body: JSON.stringify({ requests: requests, sort_by: "recovery_factor", descending: true }),
      }).then(function (rows) {
        if (broker) {
          // query_catalog() has no broker dimension (broker lives on the
          // top-level doc, not inside `config`, so it never reaches a
          // query row) - enforced here client-side via the run_id->broker
          // map from the already-fetched browse listing. Gap rows have no
          // run_id yet, so a broker filter can't apply to them - kept as-is.
          var brokerOf = {};
          state.masterRows.forEach(function (r) { brokerOf[r.run_id] = r.broker; });
          rows = rows.filter(function (r) { return r.status === "not_tested" || brokerOf[r.run_id] === broker; });
        }
        state.displayRows = rows;
        state.displayMode = "query";
        status.textContent = rows.length + " строк (счётчик доступных)";
        status.className = "muted";
        applyCatalogSortAndRender();
        var win = btn.closest(".win");
        var listTab = win.querySelector('.tab[data-tab="cat-list"]');
        if (listTab) listTab.click();
      }).catch(function (err) {
        status.textContent = "ошибка: " + err.message;
        status.className = "neg";
      });
    });
  }

  // -------------------------------------------------------------------- queue --

  var STATE_BADGE = {
    running: "good", queued: "warn", paused: "", done: "good", failed: "bad", cancelled: "",
  };
  var STATE_LABEL = {
    running: "идёт", queued: "в очереди", paused: "пауза", done: "готово", failed: "ошибка", cancelled: "отменено",
  };
  var QUEUE_ACCESSORS = {
    type: function (t) { return t.type || ""; },
    priority: function (t) { return t.priority; },
    state: function (t) { return STATE_LABEL[t.state] || t.state || ""; },
    machine: function (t) { return (t.machines && t.machines[0]) || ""; },
  };

  function applyQueueSortAndRender() {
    var tickets = state.queueTickets || [];
    if (window.NevodSort && state.queueSort && state.queueSort.key) {
      var s = state.queueSort;
      tickets = NevodSort.sort(tickets, function (t) { return QUEUE_ACCESSORS[s.key](t); }, s.dir, s.type);
    }
    renderQueue(tickets);
  }

  function renderQueue(tickets) {
    var tbody = document.getElementById("queueTableBody");
    if (!tickets.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="muted">очередь пуста</td></tr>';
      return;
    }
    tbody.innerHTML = "";
    tickets.forEach(function (t) {
      var tr = document.createElement("tr");
      var badgeClass = STATE_BADGE[t.state] || "";
      var label = STATE_LABEL[t.state] || t.state;
      var machine = (t.machines && t.machines[0]) || "локально";
      var actions = "";
      if (t.state === "queued" || t.state === "running") {
        actions += '<button class="btn sm act-q" data-action="cancel">✕</button>';
      }
      if (t.state === "queued") {
        actions += '<button class="btn sm act-q" data-action="pause">⏸</button>';
      }
      if (t.state === "paused") {
        actions += '<button class="btn sm act-q" data-action="resume">▶</button>';
      }
      if (t.state === "failed") {
        actions += '<button class="btn sm act-q" data-action="requeue">↻</button>';
      }
      tr.innerHTML =
        "<td>" + esc(t.type) + (t.note ? '<span class="muted"> · ' + esc(t.note) + "</span>" : "") + "</td>" +
        '<td class="num">' + esc(t.priority) + "</td>" +
        '<td><span class="badge ' + badgeClass + '">' + esc(label) + "</span></td>" +
        '<td class="muted">' + esc(machine) + "</td>" +
        '<td><div class="actions-cell">' + actions + "</div></td>";
      tr.querySelectorAll(".act-q").forEach(function (b) {
        b.addEventListener("click", function () {
          b.disabled = true;
          api("/api/queue/" + t.id + "/" + b.getAttribute("data-action"), { method: "POST" })
            .then(refreshQueue)
            .catch(function (err) { alert(err.message); b.disabled = false; });
        });
      });
      tbody.appendChild(tr);
    });
  }

  // Taskbar chip -> pulsing dot when that window's kind of work is
  // currently RUNNING (real queue state, not decorative) - a ticket type
  // not listed here still lights up "Очередь задач" itself, so nothing
  // running is ever silently invisible.
  var TICKET_TYPE_TO_WINDOWS = {
    campaign: ["Тестер стратегий"],
    bench: ["Тестер стратегий"],
    verify_mt5: ["Верификация результата в MT5"],
  };

  function updateActivityIndicators(tickets) {
    if (!window.NevodWM || !NevodWM.setActivity || !NevodWM.wins) return;
    var active = {};
    tickets.forEach(function (t) {
      if (t.state !== "running") return;
      (TICKET_TYPE_TO_WINDOWS[t.type] || ["Очередь задач"]).forEach(function (title) {
        active[title] = true;
      });
    });
    NevodWM.wins.forEach(function (w) {
      var title = w.getAttribute("data-title");
      NevodWM.setActivity(title, !!active[title]);
    });
  }

  function refreshQueue() {
    api("/api/queue/list").then(function (tickets) {
      state.queueTickets = tickets;
      applyQueueSortAndRender();
      updateActivityIndicators(tickets);
      renderInformer(state.catalogStats, tickets);
      checkVerifyTicketCompletion(tickets);
      checkCompleteCardTicketsCompletion(tickets);
      checkBasketAnalyzeTicketCompletion(tickets);
    }).catch(function (err) {
      var tbody = document.getElementById("queueTableBody");
      if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="neg">' + esc(err.message) + "</td></tr>";
    });
  }

  // -------------------------------------------------------------- monitor --
  // Мониторинг прогона (explicit user request, 2026-07-12): right-click
  // header for column show/hide, right-click the list for quick filters +
  // a threshold-configurable filter panel. The window has NO real data
  // source yet (G5 - live per-tick push from a running campaign - is still
  // open in ROADMAP.md), so this operates on illustrative mock trial rows;
  // the metric vocabulary itself is real (report.py::compute_metrics()'s
  // actual scalar output keys, not invented names), and the whole
  // mechanism (column set, filter set, thresholds) carries over unchanged
  // once G5 wires a real trial stream in - only the row SOURCE changes.

  var MONITOR_METRICS = [
    { key: "trial", label: "#",
      tip: "Номер пробы (trial) в кампании оптимизации" },
    { key: "grid_step", label: "grid_step",
      tip: "Шаг сетки (grid_step_base) в пунктах" },
    { key: "take_profit", label: "take_profit",
      tip: "Take Profit сетки в пунктах" },
    { key: "mult_stop", label: "mult_stop",
      tip: "Множитель объёма между уровнями сетки (mult_stop)" },
    { key: "net_profit", label: "Net Profit",
      tip: "Чистая прибыль за период" },
    { key: "recovery_factor", label: "RecF (баланс)",
      tip: "Recovery Factor по закрытым сделкам (баланс) — без учёта плавающей просадки открытых позиций" },
    { key: "equity_recovery_factor", label: "RecF (эквити)",
      tip: "Recovery Factor по эквити — учитывает реальную плавающую просадку, не только закрытые сделки" },
    { key: "max_drawdown", label: "Просадка (баланс)",
      tip: "Максимальная просадка по закрытым сделкам (баланс)" },
    { key: "equity_max_drawdown", label: "Просадка (эквити)",
      tip: "Максимальная просадка по эквити — учитывает плавающий убыток открытых позиций" },
    { key: "profit_factor", label: "Profit Factor",
      tip: "Отношение суммы прибыльных сделок к сумме убыточных (по модулю)" },
    { key: "expected_payoff", label: "Expected Payoff",
      tip: "Средняя прибыль на одну сделку" },
    { key: "trades", label: "Сеток",
      tip: "Число закрытых СЕТОК (циклов) — одна сетка может содержать много ордеров" },
    { key: "orders_total", label: "Ордеров",
      tip: "Суммарное число ордеров во всех закрытых сетках (сумма уровней) — то, что MT5 показал бы как сделки" },
    { key: "win_loss", label: "Приб/убыт",
      tip: "Сетки, закрытые в плюс / в минус (поордерного P&L в карточках нет — у сетки убыток живёт в цикле целиком)" },
    { key: "sharpe_ratio", label: "Sharpe",
      tip: "Коэффициент Шарпа — средняя доходность сделки к её разбросу (риску)" },
    { key: "balance_ulcer_index", label: "Ulcer (баланс)",
      tip: "Ulcer Index по балансу — глубина и длительность просадок закрытых сделок" },
    { key: "equity_ulcer_index", label: "Ulcer (эквити)",
      tip: "Ulcer Index по эквити — учитывает плавающие просадки открытых позиций" },
    { key: "balance_martin_ratio", label: "Martin (баланс)",
      tip: "Martin Ratio (Ulcer Performance Index) по балансу — прибыль на единицу Ulcer Index" },
    { key: "equity_martin_ratio", label: "Martin (эквити)",
      tip: "Martin Ratio по эквити — прибыль на единицу Ulcer Index, с учётом плавающих просадок" },
    { key: "z_score", label: "Z-score",
      tip: "Статистическая проверка независимости последовательности выигрышей/проигрышей друг от друга" },
    { key: "seismo_score", label: "Seismo",
      tip: "Сейсмо-балл опасности конфига (0-100): интегральная оценка хрупкости по глубине/кластеризации просадочных эпизодов — ниже лучше" },
    { key: "stopped_out", label: "Stop-out",
      tip: "Признак реального стоп-аута (принудительного закрытия по марже) в этой пробе" },
    { key: "status", label: "Статус",
      tip: "Статус пробы: считается / готово" },
  ];
  // default columns. grid_step/take_profit/mult_stop are config geometry read
  // per-trial from the JSON card (2026-07-25 enrichment, cached server-side);
  // the rest come from the RunCatalog SQL. All others still toggleable via
  // right-click on the header.
  var MONITOR_DEFAULT_COLS = ["trial", "grid_step", "take_profit", "mult_stop", "net_profit", "equity_recovery_factor", "trades", "seismo_score", "status"];

  // Threshold bands for the colour indication (user 2026-07-27): green =
  // good, orange = borderline, red = bad; the band's rule text rides in the
  // cell tooltip. Only metrics with an established lab reading get bands -
  // an uncoloured metric means "no agreed threshold", not "fine".
  // invert:true = lower is better. Drawdown bands assume the standard $10k
  // lab deposit (stated in the tooltip).
  var METRIC_BANDS = {
    net_profit: { good: 0, bad: 0, tip: ">0 профит · <0 убыток" },
    expected_payoff: { good: 0, bad: 0, tip: ">0 положительное матожидание на сделку" },
    equity_recovery_factor: { good: 2, bad: 1, tip: "≥2 хорошо · 1–2 погранично · <1 плохо (профит меньше пережитой просадки)" },
    recovery_factor: { good: 2, bad: 1, tip: "≥2 хорошо · 1–2 погранично · <1 плохо" },
    profit_factor: { good: 1.5, bad: 1, tip: "≥1.5 хорошо · 1–1.5 погранично · <1 система убыточна" },
    sharpe_ratio: { good: 0.5, bad: 0, tip: "≥0.5 хорошо · 0–0.5 слабо · <0 плохо" },
    max_drawdown: { good: 1500, bad: 3000, invert: true, tip: "при депо $10k: ≤$1500 (15%) хорошо · >$3000 (30%) опасно" },
    equity_max_drawdown: { good: 1500, bad: 3000, invert: true, tip: "при депо $10k: ≤$1500 (15%) хорошо · >$3000 (30%) опасно (эквити, с плавающими)" },
    balance_ulcer_index: { good: 1.4, bad: 2.3, invert: true, tip: "RMS-глубина просадок баланса, %: ≤1.4 (медиана кампании EURUSD-2022-26) хорошо · >2.3 (худший дециль) плохо" },
    equity_ulcer_index: { good: 27, bad: 78, invert: true, tip: "RMS-глубина просадок эквити, %: ≤27 (медиана кампании EURUSD-2022-26) хорошо · >78 (худший дециль) плохо" },
    seismo_score: { good: 30, bad: 60, invert: true, tip: "балл опасности 0-100: ≤30 спокойный · 30-60 настороженно · ≥60 хрупкий" },
  };
  var BAND_COLORS = { good: "rgba(80,180,90,1)", mid: "rgba(220,160,40,1)", bad: "rgba(210,70,60,1)" };
  function metricBand(key, v) {
    var b = METRIC_BANDS[key];
    if (!b || v == null || typeof v !== "number") return null;
    var cls;
    if (b.invert) cls = v <= b.good ? "good" : (v > b.bad ? "bad" : "mid");
    else cls = v >= b.good ? "good" : (v < b.bad ? "bad" : "mid");
    return { cls: cls, color: BAND_COLORS[cls], tip: b.tip };
  }

  // live monitor data, filled by refreshMonitor() from /api/monitor/current
  // (2026-07-25, replaces the old MOCK_TRIALS demo rows).
  var monitorData = { trials: [], info: null };
  var monitorSelectedTicket = null; // null = auto (running/most-recent); else a specific campaign ticket id
  var monitorSelected = {};         // run_id -> true: trials ticked for a manual fast->slow run

  var FILTER_DEFS = [
    { key: "no_trades", label: "Нет трейдов", hasThreshold: false,
      test: function (r) { return (r.trades || 0) === 0; } },
    { key: "few_trades", label: "Мало сделок (ниже порога)", hasThreshold: true, defaultThreshold: 50, unit: "шт",
      test: function (r, t) { return r.trades != null && r.trades < t; } },
    { key: "unprofitable", label: "Убыточные", hasThreshold: false,
      test: function (r) { return (r.net_profit || 0) < 0; } },
    { key: "high_dd", label: "Просадка выше порога", hasThreshold: true, defaultThreshold: 5000, unit: "$",
      test: function (r, t) { return r.equity_max_drawdown != null && r.equity_max_drawdown > t; } },
    { key: "low_sharpe", label: "Низкий коэффициент Шарпа", hasThreshold: true, defaultThreshold: 0.5, unit: "",
      test: function (r, t) { return r.sharpe_ratio != null && r.sharpe_ratio < t; } },
  ];

  var monitorState = {
    visibleCols: MONITOR_DEFAULT_COLS.slice(),
    activeFilters: {}, // key -> true when the filter HIDES matching rows
    thresholds: {},
    // 2026-07-27 (user): click-to-sort + drag-to-reorder table columns.
    sortKey: null,   // null = feed order (newest trial first)
    sortDir: -1,     // -1 desc, 1 asc
    colOrder: MONITOR_METRICS.map(function (m) { return m.key; }),
    colWidths: {},   // key -> px, set by the header resize grips (2026-07-27)
  };
  var monitorColResizing = false; // swallow the sort click that follows a grip drag
  FILTER_DEFS.forEach(function (f) { if (f.hasThreshold) monitorState.thresholds[f.key] = f.defaultThreshold; });

  // Degenerate-denominator guard (user catch, 2026-07-28, trial #257: PF и
  // RecF-баланс = 224843 при ЕДИНСТВЕННОМ убыточном цикле на -$0.03 за 4
  // года): у выживающей сетки в копилке балансовая кривая - лесенка вверх,
  // и все метрики вида X/просадка_баланса взрываются на копеечном
  // знаменателе. Арифметика верна, смысл - нет; показываем ∞* и отсылаем к
  // эквити-метрикам.
  var DEGENERATE_CAP = { recovery_factor: 1000, profit_factor: 1000, balance_martin_ratio: 10000 };
  function monitorFmt(key, v) {
    if (v == null) return "—";
    if (DEGENERATE_CAP[key] && typeof v === "number" && v > DEGENERATE_CAP[key]) {
      return '<span class="muted" title="вырожденный знаменатель: у сетки почти нет убыточных ЗАКРЫТИЙ (боль живёт в плавающем минусе) - смотрите эквити-метрики (RecF/просадка/Ulcer по эквити)">∞*</span>';
    }
    if (key === "status") return '<span class="badge ' + (v === "done" ? "good" : "warn") + '">' + (v === "done" ? "готово" : "считается") + "</span>";
    if (key === "stopped_out") return v ? '<span class="neg">да</span>' : "нет";
    if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(2);
    return esc(String(v));
  }

  function renderMonitorTable() {
    var thead = document.getElementById("monitorTableHead");
    var tbody = document.getElementById("monitorTableBody");
    if (!thead || !tbody) return;
    // column order follows monitorState.colOrder (drag-to-reorder), not the
    // static MONITOR_METRICS order (2026-07-27)
    var byKey = {};
    MONITOR_METRICS.forEach(function (m) { byKey[m.key] = m; });
    var cols = monitorState.colOrder
      .filter(function (k) { return byKey[k] && monitorState.visibleCols.indexOf(k) !== -1; })
      .map(function (k) { return byKey[k]; });

    // Sticky header + visible column separators (user 2026-07-27 night):
    // the header must survive vertical scroll, and the resize grip needs a
    // VISIBLE boundary to grab instead of a blind 7px zone.
    var thBase = "position:sticky; top:0; z-index:3; background:var(--panel); " +
                 "border-right:1px solid var(--border-strong); box-shadow:0 1px 0 var(--border-strong);";
    thead.innerHTML = '<tr><th title="отметить для fast→slow" style="' + thBase + '"></th>' + cols.map(function (c) {
      var arrow = monitorState.sortKey === c.key ? (monitorState.sortDir < 0 ? " ▼" : " ▲") : "";
      var tip = (c.tip ? c.tip + " · " : "") + "клик — сортировка, перетаскивание — порядок колонок, за разделитель справа — ширина";
      var w = monitorState.colWidths[c.key];
      var wStyle = w ? " width:" + w + "px; min-width:" + w + "px; max-width:" + w + "px; overflow:hidden;" : "";
      return '<th draggable="true" data-col="' + esc(c.key) + '" title="' + esc(tip) +
        '" style="' + thBase + ' cursor:pointer; user-select:none;' + wStyle + '">' + esc(c.label) + arrow +
        '<span class="col-grip" data-grip="' + esc(c.key) + '" style="position:absolute; right:-4px; top:0; bottom:0; width:9px; cursor:col-resize; z-index:4;"></span></th>';
    }).join("") + "</tr>";
    thead.querySelector("tr").addEventListener("contextmenu", function (e) {
      e.preventDefault();
      var items = MONITOR_METRICS.map(function (m) {
        return {
          label: m.label, checked: monitorState.visibleCols.indexOf(m.key) !== -1,
          onClick: function () {
            var i = monitorState.visibleCols.indexOf(m.key);
            if (i === -1) monitorState.visibleCols.push(m.key); else monitorState.visibleCols.splice(i, 1);
            renderMonitorTable();
            return true; // keep the menu open - it's a checklist
          },
        };
      });
      NevodWM.contextMenu(e.clientX, e.clientY, items);
    });
    // click = sort toggle; HTML5 drag&drop = reorder (2026-07-27, user request)
    // width grips (2026-07-27): drag the right edge of a header to resize;
    // must not trigger the sort click or the column-reorder DnD
    thead.querySelectorAll(".col-grip").forEach(function (g) {
      g.addEventListener("click", function (e) { e.stopPropagation(); });
      g.addEventListener("dragstart", function (e) { e.preventDefault(); e.stopPropagation(); });
      g.addEventListener("mousedown", function (e) {
        e.preventDefault(); e.stopPropagation();
        var key = g.getAttribute("data-grip");
        var th = g.parentElement;
        var startX = e.clientX, startW = th.offsetWidth;
        monitorColResizing = true;
        function mv(ev) {
          var w = Math.max(46, startW + ev.clientX - startX);
          monitorState.colWidths[key] = w;
          th.style.width = w + "px"; th.style.minWidth = w + "px"; th.style.maxWidth = w + "px";
        }
        function up() {
          document.removeEventListener("mousemove", mv);
          document.removeEventListener("mouseup", up);
          setTimeout(function () { monitorColResizing = false; }, 0);
        }
        document.addEventListener("mousemove", mv);
        document.addEventListener("mouseup", up);
      });
    });
    thead.querySelectorAll("th[data-col]").forEach(function (th) {
      var key = th.getAttribute("data-col");
      th.addEventListener("click", function () {
        if (monitorColResizing) return;
        if (monitorState.sortKey === key) {
          if (monitorState.sortDir < 0) monitorState.sortDir = 1;
          else { monitorState.sortKey = null; monitorState.sortDir = -1; } // third click = back to feed order
        } else { monitorState.sortKey = key; monitorState.sortDir = -1; }
        renderMonitorTable();
      });
      th.addEventListener("dragstart", function (e) {
        e.dataTransfer.setData("text/nevod-col", key);
        e.dataTransfer.effectAllowed = "move";
      });
      th.addEventListener("dragover", function (e) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; });
      th.addEventListener("drop", function (e) {
        e.preventDefault();
        var src = e.dataTransfer.getData("text/nevod-col");
        if (!src || src === key) return;
        var order = monitorState.colOrder;
        var from = order.indexOf(src), to = order.indexOf(key);
        if (from === -1 || to === -1) return;
        order.splice(from, 1);
        order.splice(to, 0, src);
        renderMonitorTable();
      });
    });

    var rows = monitorData.trials.filter(function (r) {
      return !FILTER_DEFS.some(function (f) {
        return monitorState.activeFilters[f.key] && f.test(r, monitorState.thresholds[f.key]);
      });
    });
    if (monitorState.sortKey) {
      var sk = monitorState.sortKey, sd = monitorState.sortDir;
      rows = rows.slice().sort(function (a, b) {
        var av = a[sk], bv = b[sk];
        var an = (av == null), bn = (bv == null);
        if (an && bn) return 0;
        if (an) return 1;  // nulls always sink to the bottom
        if (bn) return -1;
        if (typeof av === "number" && typeof bv === "number") return sd * (av - bv);
        return sd * String(av).localeCompare(String(bv), "ru");
      });
    }

    tbody.innerHTML = "";
    rows.forEach(function (r) {
      var tr = document.createElement("tr");
      var selCell = '<td><input type="checkbox" class="mon-sel" data-run-id="' + esc(r.run_id || "") + '"' +
        (monitorSelected[r.run_id] ? " checked" : "") + "></td>";
      tr.innerHTML = selCell + cols.map(function (c) {
        var band = metricBand(c.key, r[c.key]);
        return '<td class="num"' + (band ? ' style="color:' + band.color + ';" title="' + esc(band.tip) + '"' : "") +
          ">" + monitorFmt(c.key, r[c.key]) + "</td>";
      }).join("");
      var selCb = tr.querySelector(".mon-sel");
      if (selCb) selCb.addEventListener("change", function () {
        if (selCb.checked && r.run_id) monitorSelected[r.run_id] = true; else delete monitorSelected[r.run_id];
      });
      if (r.is_pareto) {  // #27: highlight Pareto-optimal (non-dominated) trials
        tr.style.background = "rgba(80,180,90,0.14)";
        tr.title = "★ Парето-оптимальный (недоминируемый) конфиг";
      }
      tr.addEventListener("contextmenu", function (e) {
        e.preventDefault();
        openMonitorFilterMenu(e.clientX, e.clientY);
      });
      // 2026-07-27 (user): double-click a row -> equity-curve chart + full
      // per-trial report in a modal
      tr.style.cursor = "pointer";
      tr.title = (tr.title ? tr.title + " · " : "") + "двойной клик — отчёт по прогону";
      tr.addEventListener("dblclick", function () { openTrialReport(r); });
      tbody.appendChild(tr);
    });
    if (!rows.length) {
      var msg = monitorData.trials.length
        ? "все прогоны скрыты активными фильтрами"
        : (monitorData.info && monitorData.info.ticket_id
            ? "прогон запущен, результатов трайлов ещё нет…"
            : "нет активного прогона оптимизации");
      tbody.innerHTML = '<tr><td colspan="' + (cols.length + 1) + '" class="muted">' + msg + "</td></tr>";
    }
  }

  // Live monitor feed (2026-07-25): poll /api/monitor/current for the active/
  // most-recent campaign's progress (optuna journal) + per-trial metrics
  // (RunCatalog SQL) and refresh the badge/progress/coverage + trials table.
  function refreshMonitor() {
    var url = "/api/monitor/current" + (monitorSelectedTicket ? "?ticket=" + encodeURIComponent(monitorSelectedTicket) : "");
    api(url).then(function (d) {
      monitorData.trials = (d && d.trials) || [];
      monitorData.info = d || null;
      var badge = document.getElementById("monitorStatusBadge");
      var prog = document.getElementById("monitorProgress");
      var cov = document.getElementById("monitorCoverage");
      if (badge) {
        if (!d || !d.ticket_id) { badge.className = "badge"; badge.textContent = "нет активного прогона"; }
        else if (d.active) { badge.className = "badge good"; badge.textContent = "выполняется · " + (d.symbol || ""); }
        else { badge.className = "badge"; badge.textContent = (d.state || "готово") + " · " + (d.symbol || ""); }
      }
      if (prog) {
        if (d && d.n_total) {
          var done = (d.n_done != null ? d.n_done : 0);
          var best = (d.best != null ? " · best " + Number(d.best).toFixed(2) : "");
          var eta = "";
          if (d.active && d.started_at && done > 0 && done < d.n_total) {
            var elapsed = (Date.now() / 1000) - d.started_at;
            if (elapsed > 0) eta = " · ETA " + fmtEta((d.n_total - done) * (elapsed / done));
          }
          // pre-flight rejects: Модель = deposit-sufficiency (margin_check),
          // прунер = validate(). Shown UNCONDITIONALLY while a campaign is
          // live (user 2026-07-28: a zero counter disappearing read as the
          // counter being REMOVED - after the sampler repairs validate-prunes
          // genuinely went to zero and the line vanished).
          var brk = " · отсеяно Моделью(депозит) " + (d.n_pruned_model || 0) +
                    " · прунером(валид.) " + (d.n_pruned_validate || 0);
          if (d.n_failed) brk += " · упало(ошибка воркера) " + d.n_failed;
          if (d.n_pareto) brk += " · ★ фронт Парето " + d.n_pareto;
          prog.textContent = done + " / " + d.n_total + (d.n_running ? " (" + d.n_running + " в работе)" : "") + best + eta + brk;
        } else { prog.textContent = ""; }
      }
      renderMonitorProgressBar(d);
      refreshSlowMonitor(d && d.catalog_dir);
      if (cov) {
        if (d && d.coverage && d.coverage.bad_data_percent != null) {
          var bd = Number(d.coverage.bad_data_percent);
          cov.textContent = "покрытие тиками: без реальных тиков " + bd.toFixed(2) + "% окна" +
            (d.coverage.gaps ? ", дыр: " + d.coverage.gaps : "");
          cov.className = "num " + (bd > 1 ? "neg" : "muted");
        } else { cov.textContent = ""; }
      }
      renderMonitorTable();
      renderMonitorHeatmap();
    }).catch(function () { /* transient error: keep the last rendered data */ });
  }

  // Window-wide campaign progress bar (2026-07-27, user: «надо очевидный
  // прогресс-бар... не очень понятно отслеживается процесс»). Stacked
  // segments over the trial budget: green = completed trials, gray = model
  // (deposit) prune, orange = validate prune, red = failed; text overlay.
  function renderMonitorProgressBar(d) {
    var wrap = document.getElementById("monitorProgressBar");
    if (!wrap) return;
    if (!d || !d.n_total) { wrap.style.display = "none"; return; }
    var total = d.n_total;
    var doneAll = (d.n_done != null) ? d.n_done
      : (d.n_complete || 0) + (d.n_pruned_model || 0) + (d.n_pruned_validate || 0) + (d.n_failed || 0);
    var segs = [
      ["mpbComplete", d.n_complete || 0],
      ["mpbModel", d.n_pruned_model || 0],
      ["mpbValidate", d.n_pruned_validate || 0],
      ["mpbFailed", d.n_failed || 0],
    ];
    var left = 0;
    segs.forEach(function (s) {
      var el = document.getElementById(s[0]);
      if (!el) return;
      var w = Math.max(0, Math.min(100 - left, 100 * s[1] / total));
      el.style.left = left + "%";
      el.style.width = w + "%";
      left += w;
    });
    var txt = document.getElementById("mpbText");
    if (txt) txt.textContent = doneAll + " / " + total + " · " + Math.min(100, 100 * doneAll / total).toFixed(1) + "%";
    wrap.style.display = "";
  }

  // Slow-engine (fast->slow) tracking (2026-07-27, user: «не понятно как
  // отслеживать его работу»): /api/monitor/slow reads the newest slow_verify
  // ticket for the monitored catalog + parses its queue log for per-candidate
  // OK/ОШИБКА lines. Hidden entirely while no slow_verify ticket exists.
  function refreshSlowMonitor(catalog) {
    var wrap = document.getElementById("slowMonitorWrap");
    if (!wrap) return;
    var url = "/api/monitor/slow" + (catalog ? "?catalog=" + encodeURIComponent(catalog) : "");
    api(url).then(function (d) {
      if (!d || !d.ticket_id) { wrap.style.display = "none"; return; }
      wrap.style.display = "";
      var badge = document.getElementById("slowMonitorBadge");
      if (badge) {
        var st = d.state || "?";
        badge.className = "badge" + (st === "running" ? " good" : "");
        badge.textContent = "медленный движок · " + st + " · " + (d.ticket_id || "");
      }
      var total = d.n_total || 0, ok = d.n_ok || 0, fail = d.n_fail || 0;
      var txt = document.getElementById("slowMonitorText");
      if (txt) {
        txt.textContent = total
          ? (ok + fail) + " / " + total + " кандидатов · ok " + ok + (fail ? " · ошибок " + fail : "")
          : (d.state === "queued" ? "в очереди за кампанией…" : "");
      }
      var okEl = document.getElementById("spbOk");
      var failEl = document.getElementById("spbFail");
      var okW = total ? Math.min(100, 100 * ok / total) : 0;
      var failW = total ? Math.min(100 - okW, 100 * fail / total) : 0;
      if (okEl) okEl.style.width = okW + "%";
      if (failEl) { failEl.style.left = okW + "%"; failEl.style.width = failW + "%"; }
      var last = document.getElementById("slowMonitorLast");
      if (last) last.textContent = d.last_line || "";
    }).catch(function () { /* transient */ });
  }

  // Per-trial report modal (2026-07-27, user): double-click a monitor row ->
  // equity/balance chart (inline SVG, no libs) + the key numbers incl. the
  // kopilka totals, + full config under <details>.
  function _fmtMoney(v) { return v == null ? "—" : Number(v).toFixed(2); }
  function _trialChartSvg(curve, stopOut) {
    var t = curve.t || [], eq = curve.equity || [], bal = curve.balance || [];
    if (t.length < 2) return '<div class="muted">кривая недоступна (нет hourly_curves в карточке)</div>';
    var W = 820, H = 300, padL = 62, padR = 12, padT = 10, padB = 24;
    var all = eq.concat(bal);
    var vmin = Math.min.apply(null, all), vmax = Math.max.apply(null, all);
    if (vmax === vmin) { vmax += 1; vmin -= 1; }
    var t0 = t[0], t1 = t[t.length - 1];
    function X(ts) { return padL + (W - padL - padR) * (ts - t0) / (t1 - t0); }
    function Y(v) { return padT + (H - padT - padB) * (1 - (v - vmin) / (vmax - vmin)); }
    function path(arr) {
      var d = "";
      for (var i = 0; i < arr.length; i++) d += (i ? "L" : "M") + X(t[i]).toFixed(1) + " " + Y(arr[i]).toFixed(1);
      return d;
    }
    var svg = '<svg width="' + W + '" height="' + H + '" style="max-width:100%; background:var(--panel); border:1px solid var(--border); border-radius:var(--radius);">';
    // horizontal grid: 5 lines + labels
    for (var g = 0; g <= 4; g++) {
      var gv = vmin + (vmax - vmin) * g / 4, gy = Y(gv).toFixed(1);
      svg += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy + '" stroke="var(--border)" stroke-width="1"/>' +
             '<text x="' + (padL - 6) + '" y="' + (Number(gy) + 4) + '" text-anchor="end" font-size="10" fill="var(--text-muted)">' + Math.round(gv) + "</text>";
    }
    // year ticks on X
    var y0 = new Date(t0 * 1000).getUTCFullYear(), y1 = new Date(t1 * 1000).getUTCFullYear();
    for (var yr = y0; yr <= y1; yr++) {
      var ts = Date.UTC(yr, 0, 1) / 1000;
      if (ts < t0 || ts > t1) continue;
      svg += '<line x1="' + X(ts).toFixed(1) + '" y1="' + padT + '" x2="' + X(ts).toFixed(1) + '" y2="' + (H - padB) + '" stroke="var(--border)" stroke-width="1" stroke-dasharray="2,3"/>' +
             '<text x="' + X(ts).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" font-size="10" fill="var(--text-muted)">' + yr + "</text>";
    }
    if (stopOut && stopOut.time) {
      var st = Date.parse(stopOut.time) / 1000;
      if (st >= t0 && st <= t1) {
        svg += '<line x1="' + X(st).toFixed(1) + '" y1="' + padT + '" x2="' + X(st).toFixed(1) + '" y2="' + (H - padB) +
               '" stroke="rgba(210,70,60,0.9)" stroke-width="2"/><text x="' + (X(st) + 4).toFixed(1) +
               '" y="' + (padT + 12) + '" font-size="10" fill="rgba(210,70,60,1)">stop-out</text>';
      }
    }
    svg += '<path d="' + path(bal) + '" fill="none" stroke="rgba(90,140,220,0.85)" stroke-width="1.3"/>';
    svg += '<path d="' + path(eq) + '" fill="none" stroke="rgba(80,180,90,0.95)" stroke-width="1.3"/>';
    svg += "</svg>";
    return svg + '<div class="muted" style="font-size:10px; margin-top:2px;">' +
      '<span style="color:rgba(80,180,90,1);">—</span> эквити (баланс + плавающий) · ' +
      '<span style="color:rgba(90,140,220,1);">—</span> накопленный результат циклов (активный баланс + копилка) · при стоп-ауте график обрезан в точке слива (truncate)</div>';
  }

  function openTrialReport(row) {
    var d = monitorData.info || {};
    if (!row.run_id || !d.catalog_dir) return;
    api("/api/monitor/trial/" + encodeURIComponent(row.run_id) + "?catalog=" + encodeURIComponent(d.catalog_dir))
      .then(function (rep) {
        if (!window.NevodWM || !NevodWM.openModal) return;
        var m = rep.metrics || {};
        var soOut = ((rep.stop_out || {}).outcome) || {};
        NevodWM.openModal("Отчёт по пробе №" + (row.trial != null ? row.trial : "?") + " · " + (rep.run_id || ""), function (body) {
          var rows = [
            ["Net Profit", _fmtMoney(m.net_profit)],
            ["Выведено в копилку", _fmtMoney(m.withdrawn_profit)],
            ["Активный баланс (финал)", _fmtMoney(m.active_balance)],
            ["Плавающий незакрытых (финал)", _fmtMoney(m.open_cycle_floating)],
            ["RecF (эквити)", _fmtMoney(m.equity_recovery_factor)],
            ["Просадка (эквити)", _fmtMoney(m.equity_max_drawdown)],
            ["Просадка (баланс)", _fmtMoney(m.max_drawdown)],
            ["Profit Factor", _fmtMoney(m.profit_factor)],
            ["Expected Payoff", _fmtMoney(m.expected_payoff)],
            ["Сеток (циклов)", m.trades != null ? m.trades : "—"],
            ["Win rate", m.win_rate != null ? (100 * m.win_rate).toFixed(1) + "%" : "—"],
            ["Sharpe", _fmtMoney(m.sharpe_ratio)],
            ["Z-score", _fmtMoney(m.z_score)],
            ["Цикл: среднее/макс, ч", (m.holding_hours_mean != null ? Number(m.holding_hours_mean).toFixed(1) : "—") + " / " +
                                       (m.holding_hours_max != null ? Number(m.holding_hours_max).toFixed(0) : "—")],
            ["Stop-out", rep.stop_out ? ('<span class="neg">ДА · ' + String(rep.stop_out.time || "").slice(0, 16) +
              " · уцелело в копилке " + _fmtMoney(soOut.total_safe_wealth) + "</span>") : "нет"],
          ];
          var grid = rows.map(function (r2) {
            return '<div style="display:flex; justify-content:space-between; gap:12px; border-bottom:1px dotted var(--border); padding:2px 0;">' +
              '<span class="muted">' + r2[0] + '</span><span class="num">' + r2[1] + "</span></div>";
          }).join("");
          var cfgRows = Object.keys(rep.config || {}).sort().map(function (k) {
            return '<div style="display:flex; justify-content:space-between; gap:12px;"><span class="muted num">' + esc(k) +
              '</span><span class="num">' + esc(String(rep.config[k])) + "</span></div>";
          }).join("");
          body.innerHTML =
            _trialChartSvg(rep.curve || {}, rep.stop_out) +
            '<div style="display:grid; grid-template-columns:1fr 1fr; gap:4px 28px; margin-top:10px;">' + grid + "</div>" +
            '<details style="margin-top:10px;"><summary class="muted" style="cursor:pointer;">Полная конфигурация (' +
            Object.keys(rep.config || {}).length + ' полей)</summary>' +
            '<div style="columns:2; font-size:11px; margin-top:6px;">' + cfgRows + "</div></details>";
        });
      })
      .catch(function (e) { alert("Отчёт по пробе: " + (e.message || e)); });
  }

  // grid_step x take_profit heatmap coloured by best equity RecF (2026-07-25):
  // bin both axes into N buckets over the observed range, cell = best objective
  // among the trials in that bucket. Built from the same live trials as the
  // table; needs the params the enrichment now provides. 2026-07-27 (user):
  // each tile now shows the trial # of its best config so a table row can be
  // located on the map (and vice versa) at a glance - tiles grew to fit.
  function heatColor(t) { // t in [0,1]: 0=worst(red) .. 1=best(green)
    var r = Math.round(210 * (1 - t)) + 30, g = Math.round(170 * t) + 30;
    return "rgb(" + r + "," + g + ",45)";
  }
  function renderMonitorHeatmap() {
    var el = document.getElementById("monitorHeatmap");
    if (!el) return;
    var pts = (monitorData.trials || []).filter(function (p) {
      return p.grid_step != null && p.take_profit != null && p.equity_recovery_factor != null;
    });
    if (pts.length < 4) { el.innerHTML = '<span class="muted" style="font-size:11px;">недостаточно данных для карты</span>'; return; }
    var xs = pts.map(function (p) { return p.grid_step; });
    var ys = pts.map(function (p) { return p.take_profit; });
    var vs = pts.map(function (p) { return p.equity_recovery_factor; });
    var xmin = Math.min.apply(null, xs), xmax = Math.max.apply(null, xs);
    var ymin = Math.min.apply(null, ys), ymax = Math.max.apply(null, ys);
    var vmin = Math.min.apply(null, vs), vmax = Math.max.apply(null, vs);
    var N = 12;
    function bin(v, mn, mx) { return mx <= mn ? 0 : Math.min(N - 1, Math.floor((v - mn) / (mx - mn) * N)); }
    var cells = {};  // "ix,iy" -> the best trial point in that bucket
    pts.forEach(function (p) {
      var k = bin(p.grid_step, xmin, xmax) + "," + bin(p.take_profit, ymin, ymax);
      if (cells[k] == null || p.equity_recovery_factor > cells[k].equity_recovery_factor) cells[k] = p;
    });
    var html = '<table style="border-collapse:collapse;">';
    for (var iy = N - 1; iy >= 0; iy--) {
      html += "<tr>";
      for (var ix = 0; ix < N; ix++) {
        var p = cells[ix + "," + iy];
        if (p == null) {
          html += '<td style="width:26px;height:20px;border:1px solid var(--border);"></td>';
        } else {
          var v = p.equity_recovery_factor;
          var t = vmax > vmin ? (v - vmin) / (vmax - vmin) : 0.5;
          var gs = (xmin + (xmax - xmin) * (ix + 0.5) / N).toFixed(1);
          var tp = (ymin + (ymax - ymin) * (iy + 0.5) / N).toFixed(1);
          var num = (p.trial != null) ? String(p.trial) : "";
          html += '<td title="проба №' + num + " · grid_step~" + gs + " take_profit~" + tp + " · recF=" + v.toFixed(2) +
            '" style="width:26px;height:20px;border:1px solid var(--border);background:' + heatColor(t) +
            ';text-align:center;font-size:9px;line-height:20px;color:#111;font-family:var(--font-mono,monospace);cursor:default;">' +
            num + "</td>";
        }
      }
      html += "</tr>";
    }
    html += "</table>";
    el.innerHTML = html + '<div class="muted" style="font-size:10px;margin-top:3px;">X: grid_step ' +
      xmin.toFixed(1) + "→" + xmax.toFixed(1) + " · Y: take_profit " + ymin.toFixed(1) + "→" + ymax.toFixed(1) +
      " · зелёный = выше equity RecF · число на плитке = № лучшей пробы в ячейке (колонка «#» таблицы)</div>";
  }

  // campaign selector (2026-07-25): populate the dropdown from the campaign
  // ticket list; empty value = auto (running/most-recent). Preserves selection
  // across the periodic refresh; wires onchange once.
  function refreshCampaignList() {
    var sel = document.getElementById("monitorCampaign");
    if (!sel) return;
    api("/api/monitor/campaigns").then(function (list) {
      list = list || [];
      var prev = sel.value;
      var opts = ['<option value="">авто (текущая / последняя)</option>'];
      list.forEach(function (c) {
        var label = (c.symbol || "?") + " · " + (c.state || "") + " · " + (c.n_trials || "?") + "тр · " + (c.id || "");
        opts.push('<option value="' + esc(String(c.id)) + '">' + esc(label) + "</option>");
      });
      sel.innerHTML = opts.join("");
      sel.value = prev;  // keep the user's pick across refreshes
      if (!sel.dataset.wired) {
        sel.dataset.wired = "1";
        sel.addEventListener("change", function () {
          monitorSelectedTicket = sel.value || null;
          refreshMonitor();
        });
      }
    }).catch(function () { /* transient */ });
  }

  // fast->slow launch (#28): queue a slow_verify ticket for the monitored
  // campaign - top-N by equity RecF, or its Pareto front. Runs the SLOW
  // reference engine in a pool; results land as python_slow cards (chart+trades).
  function wireSlowVerify() {
    function launch(mode) {
      var d = monitorData.info || {};
      var status = document.getElementById("slowRunStatus");
      if (!d.catalog_dir || !d.date_from || !d.date_to) {
        if (status) status.textContent = "нет активной кампании в мониторе";
        return;
      }
      var topEl = document.getElementById("slowTopN");
      var topN = topEl ? (parseInt(topEl.value, 10) || 10) : 10;
      var args = { catalog_dir: d.catalog_dir, date_from: d.date_from, date_to: d.date_to };
      var label;
      if (mode === "pareto") { args.pareto = true; label = "фронт Парето"; }
      else if (mode === "selected") {
        var ids = Object.keys(monitorSelected);
        if (!ids.length) { if (status) status.textContent = "не отмечено ни одного трайла"; return; }
        args.run_ids = ids; label = ids.length + " отмеченных";
      } else { args.top = topN; label = "топ-" + topN; }
      if (status) status.textContent = "ставим в очередь…";
      api("/api/queue", { method: "POST", body: JSON.stringify({
        type: "slow_verify", priority: 5, args: args, note: "gui-slow-verify" }) })
        .then(function (t) {
          if (status) status.textContent = "тикет " + t.id + " (медленный · " + label + ")";
          refreshQueue();
        })
        .catch(function (e) { if (status) status.textContent = "ошибка: " + (e.message || e); });
    }
    var bt = document.getElementById("slowRunTop");
    if (bt) bt.addEventListener("click", function () { launch("top"); });
    var bp = document.getElementById("slowRunPareto");
    if (bp) bp.addEventListener("click", function () { launch("pareto"); });
    var bs = document.getElementById("slowRunSelected");
    if (bs) bs.addEventListener("click", function () { launch("selected"); });
  }

  function openMonitorFilterMenu(x, y) {
    var items = FILTER_DEFS.map(function (f) {
      var label = f.label + (f.hasThreshold ? " (" + f.unit + monitorState.thresholds[f.key] + ")" : "");
      return {
        label: label, checked: !!monitorState.activeFilters[f.key],
        onClick: function () {
          monitorState.activeFilters[f.key] = !monitorState.activeFilters[f.key];
          renderMonitorTable();
          return true;
        },
      };
    });
    items.push({ sep: true });
    items.push({
      label: "Настроить фильтры…",
      onClick: function () { openMonitorFilterSettings(); },
    });
    NevodWM.contextMenu(x, y, items);
  }

  function openMonitorFilterSettings() {
    NevodWM.openModal("Настройка фильтров прогона", function (body, close) {
      var rowsHtml = FILTER_DEFS.map(function (f) {
        return '<div class="row" style="align-items:center; gap:10px; margin-bottom:8px;">' +
          '<label class="check" style="min-width:260px;"><input type="checkbox" class="mf-enable" data-key="' + f.key + '"' +
          (monitorState.activeFilters[f.key] ? " checked" : "") + ">" + esc(f.label) + "</label>" +
          (f.hasThreshold
            ? '<span class="muted">порог</span><input type="number" class="mf-threshold" data-key="' + f.key + '" value="' + monitorState.thresholds[f.key] + '" style="width:90px;"><span class="muted">' + esc(f.unit) + "</span>"
            : "") +
          "</div>";
      }).join("");
      body.innerHTML = rowsHtml + '<div class="row" style="margin-top:12px; justify-content:flex-end;"><button class="btn primary" id="mfApplyBtn">Применить</button></div>';
      body.querySelector("#mfApplyBtn").addEventListener("click", function () {
        body.querySelectorAll(".mf-enable").forEach(function (cb) {
          monitorState.activeFilters[cb.getAttribute("data-key")] = cb.checked;
        });
        body.querySelectorAll(".mf-threshold").forEach(function (inp) {
          monitorState.thresholds[inp.getAttribute("data-key")] = parseFloat(inp.value) || 0;
        });
        renderMonitorTable();
        close();
      });
    });
  }

  // ------------------------------------------------------------ informer --
  // Summary dashboard (explicit user request, 2026-07-12): catalog/queue
  // counts, tile visibility configurable via the checkboxes in the window
  // itself (per-tile, not a separate menu submenu - discoverable right
  // where the data lives). Refreshed on the same cadence as the queue poll.

  function renderInformer(stats, tickets) {
    var body = document.getElementById("informerBody");
    if (!body) return;
    var show = {};
    document.querySelectorAll(".informer-toggle").forEach(function (cb) {
      show[cb.getAttribute("data-tile")] = cb.checked;
    });

    var tiles = [];
    if (show.catalog) {
      tiles.push('<div class="metric"><div class="k">Карточек в картотеке</div><div class="v">' +
        (stats ? stats.total_cards : "—") + "</div></div>");
    }
    if (show.redocean) {
      var ro = stats ? stats.red_ocean_approx : null;
      tiles.push('<div class="metric"><div class="k">Red ocean (recF≤0, оценка)</div><div class="v ' +
        (ro > 0 ? "neg" : "") + '">' + (ro != null ? ro : "—") + "</div></div>");
    }
    if (show.stale) {
      tiles.push('<div class="metric"><div class="k">Требуют дополнения (>30 дн.)</div><div class="v">' +
        (stats ? stats.stale_over_30d : "—") + "</div></div>");
      tiles.push('<div class="lockednote">копилка / безлимитный депозит: ' +
        (stats ? esc(stats.note) : "") + "</div>");
    }
    if (show.queue) {
      var running = tickets.filter(function (t) { return t.state === "running"; }).length;
      var queued = tickets.filter(function (t) { return t.state === "queued"; }).length;
      var done = tickets.filter(function (t) { return t.state === "done"; }).length;
      tiles.push('<div class="metric"><div class="k">Идёт / в очереди</div><div class="v ' +
        (running ? "pos" : "") + '">' + running + " / " + queued + "</div></div>");
      tiles.push('<div class="metric"><div class="k">Завершено (в очереди)</div><div class="v">' + done + "</div></div>");
    }
    body.innerHTML = tiles.length
      ? '<div class="row" style="flex-direction:column; gap:6px;">' + tiles.join("") + "</div>"
      : '<div class="muted">ничего не выбрано</div>';
  }

  function refreshInformer() {
    if (!state.catalog || state.catalog === ALL_CATALOGS_SENTINEL) return;
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/stats")
      .then(function (stats) {
        state.catalogStats = stats;
        renderInformer(stats, state.queueTickets || []);
      })
      .catch(function (err) {
        var body = document.getElementById("informerBody");
        if (body) body.innerHTML = '<div class="neg">' + esc(err.message) + "</div>";
      });
  }

  function wireInformer() {
    document.querySelectorAll(".informer-toggle").forEach(function (cb) {
      cb.addEventListener("change", function () {
        renderInformer(state.catalogStats, state.queueTickets || []);
        var personalToggle = document.querySelector('.informer-toggle[data-tile="personal"]');
        var section = document.getElementById("informerPersonalSection");
        if (section && personalToggle) section.style.display = personalToggle.checked ? "" : "none";
      });
    });
  }

  // ------------------------------------------------- личные прогоны (M1) --
  // "Личный прогон" (2026-07-12, confirmed with the user - covers both a
  // single manual trial and a multi-trial personal search): trials launched
  // with personal:true default to visibility="personal" (RunCatalog) unless
  // red-ocean, held OUT of the shared картотека until completed+sent. This
  // section is the Информер's real accumulator (GET .../personal_pending)
  // plus the "сделать проходы завершенными" automation.

  var AUTOMATION_SETTINGS_KEY = "nevod_automation_settings_v1";
  var completeCardEnqueued = {}; // run_id -> true, this-session dedupe for auto-complete

  function loadAutomationSettings() {
    try {
      var raw = localStorage.getItem(AUTOMATION_SETTINGS_KEY);
      var parsed = raw ? JSON.parse(raw) : {};
      return {
        autoComplete: !!parsed.autoComplete,
        adaptivePriority: parsed.adaptivePriority !== false, // default true
        manualPriority: !!parsed.manualPriority,
        manualPriorityValue: typeof parsed.manualPriorityValue === "number" ? parsed.manualPriorityValue : 0,
      };
    } catch (e) {
      return { autoComplete: false, adaptivePriority: true, manualPriority: false, manualPriorityValue: 0 };
    }
  }

  function saveAutomationSettings(settings) {
    localStorage.setItem(AUTOMATION_SETTINGS_KEY, JSON.stringify(settings));
  }

  function computeAutomationPriority() {
    var settings = loadAutomationSettings();
    if (settings.manualPriority) return settings.manualPriorityValue;
    if (!settings.adaptivePriority) return 0;
    // "адаптивный приоритет" (простое правило при создании задачи): если в
    // очереди уже ЕСТЬ другие задачи прямо сейчас - авто-задача по доделке
    // карточки не должна их подвинуть, приоритет понижается сам.
    var tickets = state.queueTickets || [];
    var othersPending = tickets.some(function (t) { return t.state === "queued" || t.state === "running"; });
    return othersPending ? -5 : 0;
  }

  function enqueueCompleteCard(runId, symbol, computeHost) {
    // computeHost: TEMPORARY (2026-07-13, see python_bridge/remote/
    // ssh_jobs.py's KNOWN_WORKERS) - "farmnode" runs the missing passes on
    // FARMNODE over ssh instead of this machine, catalog access stays local.
    // No real load-aware routing yet - callers just pick a host directly.
    var args = { run_id: runId, catalog_dir: "run_catalog/" + state.catalog, symbol: symbol };
    if (computeHost) args.compute_host = computeHost;
    return api("/api/queue", {
      method: "POST",
      body: JSON.stringify({
        type: "complete_card",
        priority: computeAutomationPriority(),
        args: args,
        note: "gui-complete-card:" + runId,
      }),
    });
  }

  function renderPersonalPending() {
    var el = document.getElementById("informerPersonalList");
    if (!el) return;
    var rows = state.personalPending || [];
    if (!rows.length) { el.innerHTML = "нет личных прогонов в ожидании"; return; }
    el.innerHTML = rows.map(function (r) {
      return '<div class="row" style="justify-content:space-between; padding:3px 0; border-bottom:1px solid var(--border);">' +
        '<span>' + esc(r.symbol || "?") + " · " + esc((r.run_id || "").slice(0, 8)) + '</span>' +
        '<span class="' + (r.complete ? "pos" : "muted") + '">' + (r.complete ? "завершена" : "неполная") + "</span></div>";
    }).join("");
  }

  function refreshPersonalPending() {
    if (!state.catalog || state.catalog === ALL_CATALOGS_SENTINEL) return;
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/personal_pending")
      .then(function (rows) {
        state.personalPending = rows || [];
        renderPersonalPending();
        var settings = loadAutomationSettings();
        if (settings.autoComplete) {
          state.personalPending.forEach(function (r) {
            if (!completeCardEnqueued[r.run_id]) {
              completeCardEnqueued[r.run_id] = true;
              enqueueCompleteCard(r.run_id, r.symbol).then(refreshQueue).catch(function () {
                completeCardEnqueued[r.run_id] = false; // let a failed enqueue retry next poll
              });
            }
          });
        }
      })
      .catch(function () { /* no catalog selected yet, or transient - next poll retries */ });
  }

  function wireCompleteCardsBtn() {
    var btn = document.getElementById("completeCardsBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var rows = state.personalPending || [];
      if (!rows.length) return;
      btn.disabled = true;
      Promise.all(rows.map(function (r) {
        completeCardEnqueued[r.run_id] = true;
        return enqueueCompleteCard(r.run_id, r.symbol);
      })).then(function () {
        refreshQueue();
        btn.disabled = false;
      }).catch(function (err) {
        alert("ошибка постановки в очередь: " + err.message);
        btn.disabled = false;
      });
    });
  }

  function openAutomationSettings() {
    if (!window.NevodWM || !NevodWM.openModal) return;
    var settings = loadAutomationSettings();
    NevodWM.openModal("Настройки автоматизации", function (body, close) {
      body.innerHTML =
        '<label class="check" style="display:block; margin-bottom:10px;" title="Личные прогоны, попавшие в Информер, автоматически ставятся в очередь на доделку (без нажатия кнопки) по мере появления.">' +
        '<input type="checkbox" id="asAutoComplete"' + (settings.autoComplete ? " checked" : "") + '>Автоматически доделывать карточки</label>' +
        '<label class="check" style="display:block; margin-bottom:6px;" title="Если включено — приоритет авто-задач по доделке карточек снижается сам, когда в очереди уже есть другие задачи (простое правило: есть другие — «низкий», очередь пуста — «обычный»).">' +
        '<input type="checkbox" id="asAdaptive"' + (settings.adaptivePriority ? " checked" : "") + '>Адаптивный приоритет</label>' +
        '<label class="check" style="display:block; margin-bottom:6px;">' +
        '<input type="checkbox" id="asManual"' + (settings.manualPriority ? " checked" : "") + '>Задать приоритет вручную</label>' +
        '<div class="field" style="margin:6px 0 14px 22px;"><select id="asManualValue">' +
        ["-5:Низкий", "0:Обычный", "5:Высокий", "10:Высший"].map(function (opt) {
          var parts = opt.split(":");
          return '<option value="' + parts[0] + '"' + (settings.manualPriorityValue === parseInt(parts[0], 10) ? " selected" : "") + '>' + parts[1] + "</option>";
        }).join("") + "</select></div>" +
        '<div class="row" style="justify-content:flex-end;"><button class="btn primary" id="asSaveBtn">Сохранить</button></div>';

      var autoCb = body.querySelector("#asAutoComplete");
      var adaptiveCb = body.querySelector("#asAdaptive");
      var manualCb = body.querySelector("#asManual");
      var manualSelect = body.querySelector("#asManualValue");
      function syncExclusive(justChecked) {
        if (justChecked === "adaptive" && adaptiveCb.checked) manualCb.checked = false;
        if (justChecked === "manual" && manualCb.checked) adaptiveCb.checked = false;
        manualSelect.disabled = !manualCb.checked;
      }
      adaptiveCb.addEventListener("change", function () { syncExclusive("adaptive"); });
      manualCb.addEventListener("change", function () { syncExclusive("manual"); });
      syncExclusive(null);

      body.querySelector("#asSaveBtn").addEventListener("click", function () {
        saveAutomationSettings({
          autoComplete: autoCb.checked,
          adaptivePriority: adaptiveCb.checked,
          manualPriority: manualCb.checked,
          manualPriorityValue: parseInt(manualSelect.value, 10) || 0,
        });
        close();
      });
    });
  }

  // -------------------------------------------------------- parameter picker --
  // MT5-style optimization parameter picker (explicit user requests,
  // 2026-07-12): real field list from search_space.py::param_catalog() via
  // /api/params - already sorted into real Setka .set-file order/categories
  // and carrying real Setka names (setka_name, e.g. "S_GridStep"), checkable,
  // Старт/Конец editable for numeric fields (they REALLY override AUTHOR_RANGES
  // via --field-bounds, 2026-07-25), "Значение" editable for bool/enum (baseline
  // for NON-optimized fields, sent via --field-overrides). "Готово" sets WHICH
  // fields get varied (--tune) + captures those bounds/overrides. No Шаг / grid
  // combination count (B1): the optimizer is Optuna TPE (continuous sampling),
  // so the real run size is just n_trials, shown honestly below - not a product.

  var THEORETICAL_SEC_PER_TRIAL = 3; // crude placeholder, NOT measured - ROADMAP.md §J covers a real ETA model

  function fmtEta(totalSeconds) {
    if (totalSeconds < 60) return Math.round(totalSeconds) + " сек";
    var mins = totalSeconds / 60;
    if (mins < 60) return Math.round(mins) + " мин";
    var hours = mins / 60;
    if (hours < 48) return hours.toFixed(1) + " ч";
    return (hours / 24).toFixed(1) + " дн";
  }

  function renderParamPicker(body, rows, close) {
    var selected = {};
    (state.selectedActiveFields || []).forEach(function (f) { selected[f] = true; });
    var rowsByField = {};
    rows.forEach(function (r) { rowsByField[r.field] = r; });
    var rowState = {};
    // re-seed previously-set custom bounds + baseline value overrides so
    // reopening the picker shows them (2026-07-25: both now really reach the
    // optimizer via --field-bounds / --field-overrides).
    if (state.selectedFieldBounds) {
      Object.keys(state.selectedFieldBounds).forEach(function (f) {
        rowState[f] = { lo: state.selectedFieldBounds[f].lo, hi: state.selectedFieldBounds[f].hi };
      });
    }
    if (state.selectedFieldOverrides) {
      Object.keys(state.selectedFieldOverrides).forEach(function (f) {
        rowState[f] = rowState[f] || {};
        rowState[f].current = state.selectedFieldOverrides[f];
      });
    }

    body.innerHTML =
      '<div class="row" style="margin-bottom:10px; gap:8px; align-items:center;">' +
      '<input id="paramFilterInput" placeholder="фильтр по имени поля / Setka…" style="flex:1; font-family:var(--font-ui); font-size:12.5px; background:var(--panel); border:1px solid var(--border-strong); border-radius:var(--radius); padding:5px 7px; color:var(--text);">' +
      '<span class="muted" id="paramFilterCount"></span>' +
      "</div>" +
      '<div class="tablewrap" style="max-height:calc(100% - 96px); overflow:auto;">' +
      '<table id="paramPickerTable"><thead><tr>' +
      "<th></th><th>Параметр (Setka)</th><th>Значение</th><th>Старт</th><th>Конец</th>" +
      "</tr></thead><tbody id=\"paramPickerBody\"></tbody></table>" +
      "</div>" +
      '<div class="row" style="margin-top:10px; justify-content:space-between; align-items:center;">' +
      '<span class="muted" id="paramComboSummary"></span>' +
      '<button class="btn primary" id="paramApplyBtn">Готово</button>' +
      "</div>";

    var tbody = body.querySelector("#paramPickerBody");

    function updateComboSummary() {
      // Optuna TPE samples n_trials continuous points - the honest run size is
      // just "Число прогонов", not a grid combination product (B1, 2026-07-25).
      var nEl = document.getElementById("launchNTrials");
      var n = nEl ? (parseInt(nEl.value, 10) || 0) : 0;
      var etaSec = n * THEORETICAL_SEC_PER_TRIAL;
      body.querySelector("#paramComboSummary").innerHTML =
        "Число прогонов (TPE-сэмплов): <b>" + n.toLocaleString("ru-RU") + "</b> · ETA (теоретич.) ≈ <b>" + fmtEta(etaSec) + "</b>";
    }

    function renderRows(filterText) {
      tbody.innerHTML = "";
      var ft = (filterText || "").toLowerCase();
      var shown = 0;
      var lastCategory = null;
      rows.forEach(function (row) {
        var displayName = row.setka_name || row.field;
        if (ft && row.field.toLowerCase().indexOf(ft) === -1 &&
          !(displayName && displayName.toLowerCase().indexOf(ft) !== -1)) return;
        shown++;
        if (row.category !== lastCategory) {
          lastCategory = row.category;
          var catRow = document.createElement("tr");
          catRow.innerHTML = '<td colspan="5" style="background:var(--panel-head); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.03em; color:var(--text-muted);">' + esc(lastCategory) + "</td>";
          tbody.appendChild(catRow);
        }

        var tr = document.createElement("tr");
        var isNumeric = row.lo != null && row.hi != null;
        var st = rowState[row.field] || {};
        var lo = st.lo != null ? st.lo : row.lo;
        var hi = st.hi != null ? st.hi : row.hi;
        var canOptimize = !!row.ea_name; // no checkbox at all for Nevod-only fields (no real Setka .set input)

        var valueCell;
        if (row.choices) {
          valueCell = '<select class="pp-value" style="width:110px;">' +
            row.choices.map(function (c) {
              return '<option value="' + esc(String(c)) + '"' + (String(c) === String(st.current != null ? st.current : row.current) ? " selected" : "") + ">" + esc(String(c)) + "</option>";
            }).join("") + "</select>";
        } else if (isNumeric || typeof row.current === "number") {
          // numeric baseline "Значение" is editable too (2026-07-25) - pins a
          // NON-optimized field via the same --field-overrides path
          valueCell = '<input type="number" class="pp-value-num" value="' +
            esc(String(st.current != null ? st.current : row.current)) + '" style="width:90px;">';
        } else {
          valueCell = '<span class="num">' + esc(String(row.current)) + "</span>";
        }

        var startCell, endCell;
        if (isNumeric) {
          startCell = '<input type="number" class="pp-lo" value="' + lo + '" style="width:70px;">';
          endCell = '<input type="number" class="pp-hi" value="' + hi + '" style="width:70px;">';
        } else {
          startCell = endCell = '<span class="muted">—</span>';
        }

        tr.innerHTML =
          "<td>" + (canOptimize
            ? '<input type="checkbox" class="pp-use"' + (selected[row.field] ? " checked" : "") + ">"
            : '<span class="muted" title="не подлежит оптимизации: нет соответствующего входа в Setka">—</span>') + "</td>" +
          '<td class="num" title="' + esc(row.field) + '">' + esc(displayName) + "</td>" +
          '<td class="num">' + valueCell + "</td>" +
          '<td class="num">' + startCell + "</td>" +
          '<td class="num">' + endCell + "</td>";

        if (canOptimize) {
          tr.querySelector(".pp-use").addEventListener("change", function (e) {
            if (e.target.checked) selected[row.field] = true; else delete selected[row.field];
            updateComboSummary();
          });
        }
        var valueSelect = tr.querySelector(".pp-value");
        if (valueSelect) {
          valueSelect.addEventListener("change", function (e) {
            rowState[row.field] = rowState[row.field] || {};
            rowState[row.field].current = e.target.value === "true" ? true : e.target.value === "false" ? false : e.target.value;
          });
        }
        var valueNum = tr.querySelector(".pp-value-num");
        if (valueNum) {
          valueNum.addEventListener("change", function (e) {
            rowState[row.field] = rowState[row.field] || {};
            var v = parseFloat(e.target.value);
            rowState[row.field].current = Number.isNaN(v) ? undefined : v;
          });
        }
        if (isNumeric) {
          tr.querySelector(".pp-lo").addEventListener("change", function (e) {
            rowState[row.field] = rowState[row.field] || {};
            rowState[row.field].lo = parseFloat(e.target.value);
            updateComboSummary();
          });
          tr.querySelector(".pp-hi").addEventListener("change", function (e) {
            rowState[row.field] = rowState[row.field] || {};
            rowState[row.field].hi = parseFloat(e.target.value);
            updateComboSummary();
          });
        }
        tbody.appendChild(tr);
      });
      body.querySelector("#paramFilterCount").textContent = shown + " из " + rows.length;
    }

    body.querySelector("#paramFilterInput").addEventListener("input", function (e) { renderRows(e.target.value); });
    body.querySelector("#paramApplyBtn").addEventListener("click", function () {
      state.selectedActiveFields = Object.keys(selected);
      // capture per-field custom bounds (Старт/Конец) for the SELECTED numeric
      // fields the operator actually edited - these now reach the optimizer via
      // args.field_bounds -> --field-bounds -> suggest_config (2026-07-25).
      var boundsOut = {};
      Object.keys(selected).forEach(function (f) {
        var rs = rowState[f], row = rowsByField[f];
        if (!rs || !row || row.lo == null || row.hi == null) return; // numeric only
        if (rs.lo == null && rs.hi == null) return;                  // untouched -> keep default range
        var lo = rs.lo != null ? rs.lo : row.lo;
        var hi = rs.hi != null ? rs.hi : row.hi;
        if (!(lo < hi)) return;  // skip inverted/degenerate (backend also falls back)
        boundsOut[f] = { lo: lo, hi: hi };
      });
      state.selectedFieldBounds = Object.keys(boundsOut).length ? boundsOut : null;
      // capture baseline "Значение" overrides for NON-optimized fields the
      // operator edited (bool/enum) -> args.field_overrides -> --field-overrides
      // -> suggest_config applies them to cfg after the baseline copy (2026-07-25).
      var overridesOut = {};
      Object.keys(rowState).forEach(function (f) {
        if (selected[f]) return;                        // optimized -> sampled, baseline override moot
        if (rowState[f].current === undefined) return;  // not edited
        overridesOut[f] = rowState[f].current;
      });
      state.selectedFieldOverrides = Object.keys(overridesOut).length ? overridesOut : null;
      updateParamPickerSummary();
      close();
    });

    renderRows("");
    updateComboSummary();
  }

  function openParamPicker() {
    if (!window.NevodWM || !NevodWM.openModal) return;
    var symbol = (document.getElementById("launchSymbol") || {}).value || "EURUSD";
    NevodWM.openModal("Параметры оптимизации · " + symbol, function (body, close) {
      body.innerHTML = '<div class="muted">загрузка параметров…</div>';
      api("/api/params?symbol=" + encodeURIComponent(symbol)).then(function (rows) {
        renderParamPicker(body, rows, close);
      }).catch(function (err) {
        body.innerHTML = '<div class="neg">' + esc(err.message) + "</div>";
      });
    });
  }

  function updateParamPickerSummary() {
    var el = document.getElementById("paramPickerSummary");
    if (!el) return;
    var fields = state.selectedActiveFields;
    if (!fields || !fields.length) el.textContent = "по умолчанию (campaign использует свой набор)";
    else if (fields.length <= 3) el.textContent = fields.join(", ");
    else el.textContent = fields.length + " полей выбрано";
  }

  function wireParamPicker() {
    var btn = document.getElementById("openParamPickerBtn");
    if (btn) btn.addEventListener("click", openParamPicker);
    updateParamPickerSummary();
  }

  // Критерии/Pareto (#27): cap selection at 4 objectives + live hint.
  function wireParetoObjectives() {
    var boxes = Array.prototype.slice.call(document.querySelectorAll(".pareto-obj"));
    var hint = document.getElementById("paretoHint");
    function update() {
      var sel = boxes.filter(function (b) { return b.checked; });
      if (hint) {
        hint.textContent = sel.length < 2
          ? "выбрано " + sel.length + " цел. — одноцелевая оптимизация (Парето при 2+)"
          : "Парето по " + sel.length + " целям (NSGA-II) · увеличь «Число прогонов» для внятного фронта";
      }
    }
    boxes.forEach(function (b) {
      b.addEventListener("change", function () {
        if (b.checked && boxes.filter(function (x) { return x.checked; }).length > 4) {
          b.checked = false;  // hard cap at 4
        }
        update();
      });
    });
    update();
  }

  // ------------------------------------------------------------------- launch --

  function wireLaunch() {
    var btn = document.getElementById("launchBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var status = document.getElementById("launchStatus");
      var symbol = document.getElementById("launchSymbol").value;
      var nTrials = parseInt(document.getElementById("launchNTrials").value, 10) || 30;
      var from = document.getElementById("launchFrom").value.trim();
      var to = document.getElementById("launchTo").value.trim();
      var priorityEl = document.getElementById("launchPriority");
      var priority = priorityEl ? parseInt(priorityEl.value, 10) || 0 : 0;
      var personalEl = document.getElementById("launchPersonal");
      var personal = !!(personalEl && personalEl.checked);
      // "Реализм" tab: piggy_bank -> use_ledger_sweep, adx_gate ->
      // use_adx_gate, force_max_spread -> --force-max-spread ('всегда max
      // spread' worst-case stress, 2026-07-25, engine default OFF). The rest
      // (Проскальзывание/Задержка/Реквоты/nightmare/WF) are disabled "скоро"
      // placeholders with no backend yet, see index.html.
      var piggyBankEl = document.getElementById("launchPiggyBank");
      var piggyBank = !piggyBankEl || piggyBankEl.checked; // default true, matches HTML "checked"
      // ADX archived 2026-07-25 (эффективность не доказана): removed from the
      // Реализм tab and forced OFF in GUI launches (adx_gate=false -> --no-adx-gate).
      var adxGate = false;
      var forceMaxSpreadEl = document.getElementById("launchForceMaxSpread");
      var forceMaxSpread = !!(forceMaxSpreadEl && forceMaxSpreadEl.checked); // default false, unchecked in HTML
      var skipValidate = !!(document.getElementById("launchSkipValidate") || {}).checked; // отключить прунер (валидацию)
      var spreadPadEl = document.getElementById("launchSpreadPad");
      var spreadPad = spreadPadEl ? parseFloat(spreadPadEl.value) : 0; // жёсткий спред +N пипсов (#18)
      // Критерии (#27 Pareto): 2-4 objectives -> multi-objective NSGA-II; <2 = single
      var objectives = Array.prototype.slice.call(document.querySelectorAll(".pareto-obj"))
        .filter(function (el) { return el.checked; })
        .map(function (el) { return el.getAttribute("data-objective"); }).slice(0, 4);
      // auto fast->slow (#28): queue a slow_verify at campaign end for top-N (or Pareto if MO)
      var autoSlowOn = !!(document.getElementById("launchAutoSlow") || {}).checked;
      var autoSlowN = parseInt((document.getElementById("launchAutoSlowN") || {}).value, 10) || 10;
      // Депозит / плечо (2026-07-25). "Безлимитный" -> infinite-capital regime
      // (backend: huge balance + skip margin prune). Leverage default 1:500
      // (setka-leverage-requirement).
      var unlimitedDeposit = !!(document.getElementById("launchUnlimitedDeposit") || {}).checked;
      var depositEl = document.getElementById("launchDeposit");
      var deposit = depositEl ? parseFloat(depositEl.value) : NaN;
      var leverageEl = document.getElementById("launchLeverage");
      var leverage = leverageEl ? parseInt(leverageEl.value, 10) : 500;
      if (!state.catalog) { status.textContent = "нет выбранного каталога"; return; }
      status.textContent = "ставим в очередь…";
      api("/api/queue", {
        method: "POST",
        body: JSON.stringify({
          type: "campaign",
          priority: priority,
          args: {
            symbol: symbol, date_from: from, date_to: to,
            n_trials: nTrials,
            catalog_dir: "run_catalog/" + state.catalog,
            full_recipe: true,
            active_fields: (state.selectedActiveFields && state.selectedActiveFields.length) ? state.selectedActiveFields : undefined,
            field_bounds: (state.selectedFieldBounds && Object.keys(state.selectedFieldBounds).length) ? state.selectedFieldBounds : undefined,
            field_overrides: (state.selectedFieldOverrides && Object.keys(state.selectedFieldOverrides).length) ? state.selectedFieldOverrides : undefined,
            personal: personal || undefined,
            piggy_bank: piggyBank,
            adx_gate: adxGate,
            force_max_spread: forceMaxSpread,
            skip_validate: skipValidate || undefined,
            spread_pad_pips: (spreadPad > 0) ? spreadPad : undefined,
            objectives: (objectives.length >= 2) ? objectives : undefined,
            auto_slow_verify: autoSlowOn ? autoSlowN : undefined,
            leverage: leverage || 500,
            unlimited_deposit: unlimitedDeposit || undefined,
            deposit: (!unlimitedDeposit && deposit > 0) ? deposit : undefined,
          },
          note: personal ? "gui-launch-personal" : "gui-launch",
        }),
      }).then(function (ticket) {
        status.textContent = "тикет " + ticket.id + " в очереди";
        refreshQueue();
      }).catch(function (err) {
        status.textContent = "ошибка: " + err.message;
      });
    });
  }

  // ---------------------------------------------------------------- scenarios --

  function refreshScenarios() {
    var list = document.getElementById("scenarioList");
    if (!list || !state.catalog) return;
    if (state.catalog === ALL_CATALOGS_SENTINEL) {
      list.innerHTML = '<div class="setrow muted">выберите конкретный каталог, чтобы увидеть сценарии</div>';
      return;
    }
    list.innerHTML = '<div class="setrow muted">загрузка…</div>';
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/scenarios").then(function (rows) {
      if (!rows.length) {
        list.innerHTML = '<div class="setrow muted">сценариев пока нет</div>';
        return;
      }
      list.innerHTML = "";
      rows.forEach(function (s) {
        var row = document.createElement("div");
        row.className = "setrow";
        row.innerHTML =
          '<span class="name">' + esc(s.title) + " · " + esc(s.symbol) + "</span>" +
          '<div class="actions-cell"><button class="btn sm act-launch">Запустить</button></div>';
        row.querySelector(".act-launch").addEventListener("click", function (ev) {
          ev.target.disabled = true;
          api("/api/catalog/" + encodeURIComponent(state.catalog) + "/scenarios/" + s.scenario_id + "/launch", { method: "POST" })
            .then(function (ticket) {
              ev.target.textContent = "тикет " + ticket.id;
              refreshQueue();
            })
            .catch(function (err) { ev.target.disabled = false; alert(err.message); });
        });
        list.appendChild(row);
      });
    }).catch(function (err) {
      list.innerHTML = '<div class="setrow neg">' + esc(err.message) + "</div>";
    });
  }

  function wireNewScenario() {
    var btn = document.getElementById("newScenarioBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var title = document.getElementById("newScenarioTitle").value.trim();
      var symbol = (document.getElementById("newScenarioSymbol").value.trim() || "EURUSD").toUpperCase();
      var from = document.getElementById("filterFrom").value || "2025-01-01";
      var to = document.getElementById("filterTo").value || "2025-06-01";
      if (!title) { alert("укажите название сценария"); return; }
      api("/api/catalog/" + encodeURIComponent(state.catalog) + "/scenarios", {
        method: "POST",
        body: JSON.stringify({ title: title, symbol: symbol, date_from: from, date_to: to }),
      }).then(function () {
        document.getElementById("newScenarioTitle").value = "";
        refreshScenarios();
      }).catch(function (err) { alert(err.message); });
    });
  }

  // --------------------------------------------------------------- baskets --
  // Корзины (2026-07-16): list/detail for the current catalog's baskets,
  // plus "Найти паршивую овцу" (seismo analyze, polled via the same queue
  // mechanism verifyState/checkVerifyTicketCompletion already use below)
  // and "Дооптимизировать" (fire-and-forget re-opt campaign - real tick-data
  // optimization runs long, tracked in «Очередь задач» itself, not polled
  // synchronously here).

  function refreshBaskets() {
    var list = document.getElementById("basketList");
    if (!list) return;
    if (!state.catalog || state.catalog === ALL_CATALOGS_SENTINEL) {
      list.innerHTML = '<div class="setrow muted">выберите конкретный каталог, чтобы увидеть корзины</div>';
      state.baskets = [];
      state.basketSelectedId = null;
      renderBasketDetail(null);
      return;
    }
    list.innerHTML = '<div class="setrow muted">загрузка…</div>';
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets").then(function (res) {
      state.baskets = res.baskets || [];
      renderBasketList();
      if (state.basketSelectedId && !state.baskets.some(function (b) { return b.id === state.basketSelectedId; })) {
        state.basketSelectedId = null;
        renderBasketDetail(null);
      }
    }).catch(function (err) {
      list.innerHTML = '<div class="setrow neg">' + esc(err.message) + "</div>";
    });
  }

  function renderBasketList() {
    var list = document.getElementById("basketList");
    if (!list) return;
    if (!state.baskets.length) {
      list.innerHTML = '<div class="setrow muted">корзин пока нет — отметьте карточки в Картотеке и нажмите «+ Создать корзину из отмеченных»</div>';
      return;
    }
    list.innerHTML = "";
    state.baskets.forEach(function (b) {
      var row = document.createElement("div");
      row.className = "setrow" + (b.id === state.basketSelectedId ? " selected" : "");
      var legs = b.legs || [];
      var analyzed = !!b.last_analysis;
      row.innerHTML =
        '<span class="name">' + esc(b.name) + '</span>' +
        '<span class="muted" style="font-size:11px;">' + legs.length + " ножек</span>" +
        (analyzed ? '<span class="badge good">проанализировано</span>' : '<span class="badge">не проанализировано</span>') +
        '<div class="actions-cell"><button class="btn sm bk-delete" title="Удалить корзину">🗑</button></div>';
      row.addEventListener("click", function (e) {
        if (e.target.closest(".bk-delete")) return;
        openBasketDetail(b.id);
      });
      row.querySelector(".bk-delete").addEventListener("click", function (e) {
        e.stopPropagation();
        if (!confirm("Удалить корзину «" + b.name + "»?")) return;
        api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets/" + encodeURIComponent(b.id), { method: "DELETE" })
          .then(function () {
            if (state.basketSelectedId === b.id) { state.basketSelectedId = null; renderBasketDetail(null); }
            refreshBaskets();
          }).catch(function (err) { alert(err.message); });
      });
      list.appendChild(row);
    });
  }

  function openBasketDetail(basketId) {
    state.basketSelectedId = basketId;
    renderBasketList(); // reflect the new "selected" highlight immediately
    var detail = document.getElementById("basketDetail");
    detail.innerHTML = '<div class="muted" style="font-size:12px;">загрузка…</div>';
    api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets/" + encodeURIComponent(basketId)).then(function (doc) {
      state.basketDetail = doc;
      renderBasketDetail(doc);
    }).catch(function (err) {
      detail.innerHTML = '<div class="setrow neg">' + esc(err.message) + "</div>";
    });
  }

  function renderBasketDetail(doc) {
    var detail = document.getElementById("basketDetail");
    var analyzeBtn = document.getElementById("basketAnalyzeBtn");
    var reoptBtn = document.getElementById("basketReoptBtn");
    if (!detail) return;
    if (!doc) {
      detail.innerHTML = '<div class="muted" style="font-size:12px;">выберите корзину выше</div>';
      if (analyzeBtn) analyzeBtn.disabled = true;
      if (reoptBtn) reoptBtn.disabled = true;
      return;
    }
    var analysis = doc.last_analysis;
    var byRunId = {};
    if (analysis && analysis.legs) analysis.legs.forEach(function (l) { byRunId[l.run_id] = l; });
    var worstId = analysis ? analysis.worst_leg_run_id : null;

    var rows = (doc.legs || []).map(function (leg) {
      var a = byRunId[leg.run_id];
      var scoreCell = a && a.seismo_score != null
        ? '<span class="num">' + Number(a.seismo_score).toFixed(3) + "</span>"
        : '<span class="muted">не проанализировано</span>';
      var isWorst = leg.run_id === worstId;
      return "<tr" + (isWorst ? ' class="worst-leg"' : "") + ">" +
        "<td>" + esc(leg.symbol || "—") + "</td>" +
        "<td class=\"muted\">" + esc(leg.direction || "—") + "</td>" +
        "<td>" + scoreCell + "</td>" +
        "<td>" + (isWorst ? '<span class="badge bad">паршивая овца</span>' : (a && a.harmful ? '<span class="badge warn">вредная</span>' : "")) + "</td>" +
        "</tr>";
    }).join("");

    var html = '<div class="tablewrap"><table><thead><tr><th>Тикер</th><th>Направление</th><th>Seismo</th><th></th></tr></thead><tbody>' +
      rows + "</tbody></table></div>";
    html += analysis
      ? '<div class="muted" style="font-size:11px; margin-top:6px;">анализ от ' + esc(analysis.computed_at || "—") + "</div>"
      : '<div class="muted" style="font-size:11px; margin-top:6px;">корзина ещё не анализировалась — нажмите «Найти паршивую овцу»</div>';
    detail.innerHTML = html;

    if (analyzeBtn) analyzeBtn.disabled = !!basketState.analyzeTicketId;
    if (reoptBtn) reoptBtn.disabled = false;
  }

  var basketState = { analyzeTicketId: null, analyzeBasketId: null };

  function wireBasketAnalyze() {
    var btn = document.getElementById("basketAnalyzeBtn");
    var status = document.getElementById("basketActionStatus");
    if (!btn) return;
    btn.addEventListener("click", function () {
      if (!state.basketSelectedId) { alert("сначала выберите корзину"); return; }
      btn.disabled = true;
      status.textContent = "ставим анализ в очередь…";
      api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets/" + encodeURIComponent(state.basketSelectedId) + "/analyze", {
        method: "POST",
      }).then(function (res) {
        basketState.analyzeTicketId = res.ticket_id;
        basketState.analyzeBasketId = state.basketSelectedId;
        status.textContent = "тикет " + res.ticket_id + " в очереди — см. «Очередь задач»";
        refreshQueue();
      }).catch(function (err) {
        status.textContent = "ошибка: " + err.message;
        btn.disabled = false;
      });
    });
  }

  // Polled from refreshQueue()'s 5s cadence, same pattern as
  // checkVerifyTicketCompletion() above - basketState.analyzeTicketId is
  // the ONE in-flight ticket this window tracks (a second analyze can't be
  // queued while a first is outstanding - basketAnalyzeBtn stays disabled).
  function checkBasketAnalyzeTicketCompletion(tickets) {
    if (!basketState.analyzeTicketId) return;
    var t = tickets.find(function (x) { return x.id === basketState.analyzeTicketId; });
    if (!t) return;
    var status = document.getElementById("basketActionStatus");
    if (t.state === "done") {
      if (status) status.textContent = "анализ готов — паршивая овца найдена (если есть)";
      var basketId = basketState.analyzeBasketId;
      basketState.analyzeTicketId = null;
      basketState.analyzeBasketId = null;
      if (basketId === state.basketSelectedId) openBasketDetail(basketId);
      else { var btn = document.getElementById("basketAnalyzeBtn"); if (btn) btn.disabled = false; }
      refreshBaskets();
    } else if (t.state === "failed") {
      if (status) status.textContent = "ошибка анализа — см. лог тикета в «Очередь задач»";
      basketState.analyzeTicketId = null;
      basketState.analyzeBasketId = null;
      var btn2 = document.getElementById("basketAnalyzeBtn"); if (btn2) btn2.disabled = false;
    }
  }

  function wireBasketReopt() {
    var btn = document.getElementById("basketReoptBtn");
    var status = document.getElementById("basketActionStatus");
    if (!btn) return;
    btn.addEventListener("click", function () {
      if (!state.basketSelectedId) { alert("сначала выберите корзину"); return; }
      var analysis = state.basketDetail && state.basketDetail.last_analysis;
      var worstLegRunId = analysis ? analysis.worst_leg_run_id : null;
      var nTrialsRaw = prompt("Число проб (n_trials):", "30");
      if (nTrialsRaw === null) return;
      var nTrials = parseInt(nTrialsRaw, 10);
      if (!nTrials || nTrials <= 0) nTrials = 30;
      btn.disabled = true;
      status.textContent = "ставим re-opt в очередь…";
      api("/api/catalog/" + encodeURIComponent(state.catalog) + "/baskets/" + encodeURIComponent(state.basketSelectedId) + "/reopt", {
        method: "POST",
        body: JSON.stringify({ leg_run_id: worstLegRunId || null, n_trials: nTrials }),
      }).then(function (res) {
        status.textContent = "тикет " + res.ticket_id + " в очереди — прогресс смотрите в «Очередь задач» (кампания реальная, займёт время)";
        refreshQueue();
      }).catch(function (err) {
        status.textContent = "ошибка: " + err.message;
      }).then(function () {
        btn.disabled = false;
      });
    });
  }

  // -------------------------------------------------------------------- notes --

  function wireNotes() {
    var loadBtn = document.getElementById("notesLoadBtn");
    var saveBtn = document.getElementById("notesSaveBtn");
    if (loadBtn) {
      loadBtn.addEventListener("click", function () {
        var runId = document.getElementById("notesRunId").value.trim();
        var text = document.getElementById("notesText");
        if (!runId) return;
        text.value = "загрузка…";
        api("/api/notes/" + encodeURIComponent(runId)).then(function (n) {
          text.value = n.text || "";
        }).catch(function () {
          text.value = "";
        });
      });
    }
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        var runId = document.getElementById("notesRunId").value.trim();
        var text = document.getElementById("notesText").value;
        if (!runId) { alert("укажите run_id"); return; }
        api("/api/notes/" + encodeURIComponent(runId), {
          method: "POST",
          body: JSON.stringify({ text: text }),
        }).then(function () {
          saveBtn.textContent = "сохранено ✓";
          setTimeout(function () { saveBtn.textContent = "Сохранить"; }, 1500);
          refreshNotesIndex(); // so Картотека's 📝 highlight picks up immediately
        }).catch(function (err) { alert(err.message); });
      });
    }
  }

  // ----------------------------------------------------------------- sorting --

  function initSorting() {
    if (!window.NevodSort) return;
    // Картотека's thead is built dynamically (renderCatalogTableHead(),
    // called separately at init) since its columns are now toggleable via
    // right-click - attaching sort happens there, every time the column
    // set changes, not once here against a static <tr> that no longer
    // exists in the markup.
    var queueThead = document.querySelector("#queueTable thead tr");
    if (queueThead) {
      state.queueSort = NevodSort.attach(queueThead, function () { applyQueueSortAndRender(); });
    }
  }

  // --------------------------------------------------------------------- init --

  document.addEventListener("DOMContentLoaded", function () {
    loadDbMode();
    setDbModeBadge();
    initSorting();
    wireCascadingFilter();
    wireDetectBroker();
    renderCatalogTableHead();
    wireCatalogRowActions();
    wireCompleteAllVisibleBtn();
    wireCreateBasket();
    wireBasketAnalyze();
    wireBasketReopt();
    wireFilter();
    wireLaunch();
    wireNewScenario();
    wireNotes();
    wireReportKindToggle();
    wireParamPicker();
    wireParetoObjectives();
    wireSlowVerify();
    wireInformer();
    wireCompleteCardsBtn();
    wireCardDrawer();
    wireVerify();
    renderMonitorTable();
    loadCurrentProfileOnStartup(); // explicit user request: settings auto-restore on start

    loadCatalogs().then(function (name) {
      if (!name) return;
      refreshCatalogView();
      refreshScenarios();
      refreshInformer();
      refreshPersonalPending();
      refreshBaskets();
    });
    loadCachedSymbols().then(function () {
      // re-apply now that the "has ticks" ground truth is in - dropdowns
      // above may already have rendered unfiltered (loadCatalogs() doesn't
      // wait for this), same refresh calls wireDetectBroker() uses.
      document.querySelectorAll(".filter-symbol-select").forEach(function (sel) { populateSymbolSelect(sel); });
      refreshSymbolCounter();
      populateLaunchSymbolSelect();
    });
    refreshQueue();
    setInterval(refreshQueue, 5000);
    refreshCampaignList();
    setInterval(refreshCampaignList, 15000);
    refreshMonitor();
    setInterval(refreshMonitor, 5000);
    setInterval(refreshInformer, 15000);
    setInterval(refreshPersonalPending, 15000);
    refreshMt5Status();
    setInterval(refreshMt5Status, 15000);
    // Periodic + on-close autosave of the current profile (explicit user
    // request) - deliberately NOT one save-call per checkbox/menu click
    // (too many call sites to keep in sync reliably); this catches every
    // settings change within 20s and unconditionally on tab close/reload.
    setInterval(saveCurrentProfile, 20000);
    window.addEventListener("beforeunload", saveCurrentProfile);
  });

  // ------------------------------------------------------------ profiles --
  // Файл → Профили (explicit user request, 2026-07-12): named, switchable
  // bundles of ALL interface settings (window layout, Картотека broker/
  // columns/filters, Мониторинг columns/filters) - not just window layout,
  // which winchrome.js already persisted on its own before this. One
  // profile is always "current" - it's what auto-loads on startup AND
  // what every settings change gets saved into, until the user switches.

  var PROFILES_KEY = "nevod_profiles_v1";
  var CURRENT_PROFILE_KEY = "nevod_current_profile_v1";
  var DEFAULT_PROFILE_NAME = "По умолчанию";

  function loadProfilesStore() {
    try {
      var raw = localStorage.getItem(PROFILES_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch (e) { return {}; }
  }

  function saveProfilesStore(store) {
    try { localStorage.setItem(PROFILES_KEY, JSON.stringify(store)); } catch (e) { /* ignore */ }
  }

  function currentProfileName() {
    try { return localStorage.getItem(CURRENT_PROFILE_KEY) || DEFAULT_PROFILE_NAME; } catch (e) { return DEFAULT_PROFILE_NAME; }
  }

  function setCurrentProfileName(name) {
    try { localStorage.setItem(CURRENT_PROFILE_KEY, name); } catch (e) { /* ignore */ }
  }

  function captureUserSettings() {
    return {
      layout: window.NevodWM ? NevodWM.captureLayout() : null,
      catalogBroker: (document.getElementById("filterBroker") || {}).value || "",
      catalogVisibleCols: catalogColState.visibleCols.slice(),
      catalogFilters: { activeFilters: Object.assign({}, catalogFilterState.activeFilters), thresholds: Object.assign({}, catalogFilterState.thresholds) },
      monitorVisibleCols: monitorState.visibleCols.slice(),
      monitorFilters: { activeFilters: Object.assign({}, monitorState.activeFilters), thresholds: Object.assign({}, monitorState.thresholds) },
    };
  }

  function applyUserSettings(settings) {
    if (!settings) return;
    if (settings.layout && window.NevodWM) NevodWM.applyLayout(settings.layout);
    if (settings.catalogVisibleCols) catalogColState.visibleCols = settings.catalogVisibleCols.slice();
    if (settings.catalogFilters) {
      catalogFilterState.activeFilters = settings.catalogFilters.activeFilters || {};
      catalogFilterState.thresholds = Object.assign(catalogFilterState.thresholds, settings.catalogFilters.thresholds || {});
    }
    if (settings.monitorVisibleCols) monitorState.visibleCols = settings.monitorVisibleCols.slice();
    if (settings.monitorFilters) {
      monitorState.activeFilters = settings.monitorFilters.activeFilters || {};
      monitorState.thresholds = Object.assign(monitorState.thresholds, settings.monitorFilters.thresholds || {});
    }
    state.pendingBroker = settings.catalogBroker || null; // resetFilterUI() picks this up once the broker <option> exists
    renderCatalogTableHead();
    applyCatalogSortAndRender();
    renderMonitorTable();
  }

  function saveCurrentProfile() {
    var store = loadProfilesStore();
    var name = currentProfileName();
    store[name] = store[name] || {};
    store[name].settings = captureUserSettings();
    saveProfilesStore(store);
  }

  function loadCurrentProfileOnStartup() {
    var store = loadProfilesStore();
    var name = currentProfileName();
    if (store[name] && store[name].settings) {
      applyUserSettings(store[name].settings);
    } else if (!store[name]) {
      // first run - seed the default profile from whatever winchrome.js's
      // own pre-existing layout persistence already restored, so nothing
      // is lost switching from "just layout" to "full profile".
      store[name] = { settings: captureUserSettings() };
      saveProfilesStore(store);
    }
  }

  function listProfileNames() {
    var store = loadProfilesStore();
    var names = Object.keys(store);
    if (names.indexOf(DEFAULT_PROFILE_NAME) === -1) names.unshift(DEFAULT_PROFILE_NAME);
    return names;
  }

  function switchToProfile(name) {
    var store = loadProfilesStore();
    if (!store[name]) { store[name] = { settings: captureUserSettings() }; saveProfilesStore(store); }
    setCurrentProfileName(name);
    applyUserSettings(store[name].settings);
  }

  function createProfileFromCurrent(name) {
    if (!name) return;
    var store = loadProfilesStore();
    store[name] = { settings: captureUserSettings() };
    saveProfilesStore(store);
    setCurrentProfileName(name);
  }

  function renameProfile(oldName, newName) {
    if (!newName || oldName === newName) return;
    var store = loadProfilesStore();
    if (!store[oldName] || store[newName]) return;
    store[newName] = store[oldName];
    delete store[oldName];
    saveProfilesStore(store);
    if (currentProfileName() === oldName) setCurrentProfileName(newName);
  }

  function deleteProfile(name) {
    var store = loadProfilesStore();
    delete store[name];
    saveProfilesStore(store);
    if (currentProfileName() === name) switchToProfile(DEFAULT_PROFILE_NAME);
  }

  function openProfilesFlyout(x, y) {
    if (!window.NevodWM || !NevodWM.contextMenu) return;
    var cur = currentProfileName();
    var items = listProfileNames().map(function (name) {
      return {
        label: name, checked: name === cur,
        onClick: function () { switchToProfile(name); },
      };
    });
    items.push({ sep: true });
    items.push({
      label: "+ Новый профиль из текущих настроек…",
      onClick: function () {
        var name = prompt("Название нового профиля:");
        if (name) createProfileFromCurrent(name.trim());
      },
    });
    items.push({ label: "Настроить профили…", onClick: function () { openProfilesSettings(); } });
    NevodWM.contextMenu(x, y, items);
  }

  function openProfilesSettings() {
    if (!window.NevodWM || !NevodWM.openModal) return;
    NevodWM.openModal("Настроить профили", function (body, close) {
      function render() {
        var cur = currentProfileName();
        var rows = listProfileNames().map(function (name) {
          return '<div class="row" style="align-items:center; gap:8px; margin-bottom:8px;">' +
            '<span style="min-width:18px;">' + (name === cur ? "✓" : "") + "</span>" +
            '<input class="pf-name" data-orig="' + esc(name) + '" value="' + esc(name) + '" style="flex:1; font-family:var(--font-ui); font-size:12.5px; background:var(--panel); border:1px solid var(--border-strong); border-radius:var(--radius); padding:5px 7px; color:var(--text);">' +
            '<button class="btn sm pf-default" data-name="' + esc(name) + '">По умолчанию</button>' +
            '<button class="btn sm pf-delete" data-name="' + esc(name) + '"' + (name === DEFAULT_PROFILE_NAME ? " disabled" : "") + ">Удалить</button>" +
            "</div>";
        }).join("");
        body.innerHTML = rows +
          '<div class="lockednote" style="margin-top:6px;">«По умолчанию» здесь = профиль, который загрузится при следующем запуске (это же происходит автоматически при переключении в меню «Файл → Профили»).</div>';

        body.querySelectorAll(".pf-name").forEach(function (inp) {
          inp.addEventListener("change", function () {
            renameProfile(inp.getAttribute("data-orig"), inp.value.trim());
            render();
          });
        });
        body.querySelectorAll(".pf-default").forEach(function (btn) {
          btn.addEventListener("click", function () { switchToProfile(btn.getAttribute("data-name")); render(); });
        });
        body.querySelectorAll(".pf-delete").forEach(function (btn) {
          btn.addEventListener("click", function () {
            if (confirm("Удалить профиль «" + btn.getAttribute("data-name") + "»?")) { deleteProfile(btn.getAttribute("data-name")); render(); }
          });
        });
      }
      render();
    });
  }

  // ------------------------------------------------------------ glossary --
  // Справка → Глоссарий (explicit user request, 2026-07-12): a SNAPSHOT of
  // what's real vs mock vs unbuilt per window/menu, as of this date. THIS
  // CONTENT IS DELIBERATELY STATIC - the user explicitly asked NOT to have
  // it rewritten on every future edit ("не надо глоссарий переписывать с
  // каждой правкой, только по моей команде — экономим токены"). Update it
  // only when asked to, not automatically alongside unrelated changes.
  var GLOSSARY_HTML = [
    "<p class=\"muted\">Снимок на 2026-07-12 — что реально работает, что макет, что ещё не подключено. Обновляется только по команде.</p>",

    "<h3>Окна</h3>",
    "<div class=\"kv\">",
    "<div class=\"k\">Картотека</div><div class=\"v prose\">✅ реально: список/фильтр (брокер→даты→тикеры)/сортировка колонок/gap→задача/детали (ℹ)/экспорт Setka·Nevod·HTML.</div>",
    "<div class=\"k\">Тестер стратегий</div><div class=\"v prose\">✅ объединяет запуск оптимизации и мониторинг · вкладки «Основное»/«Реализм»/«Критерии»/«Мониторинг» · ✅ запуск в очередь и выбор параметров реальны · ◐ «Критерии» — пока макет.</div>",
    "<div class=\"k\">Очередь задач</div><div class=\"v prose\">✅ реально: список/сортировка/отмена·пауза·возобновление·повтор.</div>",
    "<div class=\"k\">Корзины</div><div class=\"v prose\">✅ реально: создание из отмеченных карточек Картотеки, список/детали, «Найти паршивую овцу» (seismo-анализ через очередь) и «Дооптимизировать» (кампания re-opt через очередь).</div>",
    "<div class=\"k\">Отчёт</div><div class=\"v prose\">✅ реально: метрики и график баланса/эквити по открытой карточке, переход к верификации в MT5 · ○ кнопки PDF/HTML в этом окне пока декоративны (реальный HTML-экспорт — через карточку в Картотеке или окно верификации).</div>",
    "<div class=\"k\">Сценарии и заметки</div><div class=\"v prose\">✅ реально · ○ «Запросить у агента сценариев» (U6) не реализовано.</div>",
    "<div class=\"k\">Верификация результата в MT5</div><div class=\"v prose\">✅ реально: запуск тикета verify_mt5, сверка Nevod/Setka после завершения, экспорт результата · ○ поля «Советник»/«Путь к тестеру» запоминаются, но НЕ передаются в сам скрипт проверки (у него таких флагов нет).</div>",
    "<div class=\"k\">Информер</div><div class=\"v prose\">✅ реально: карточки/red ocean (оценка)/устаревшие/очередь · ○ «копилка»/«безлимитный депозит» не отслеживаются (нет такого понятия в схеме, ROADMAP §M1).</div>",
    "<div class=\"k\">Комьюнити</div><div class=\"v prose\">○ Фаза 2, намеренно заблокировано.</div>",
    "</div>",

    "<h3>Меню</h3>",
    "<div class=\"kv\">",
    "<div class=\"k\">Файл</div><div class=\"v prose\">✅ сохранить/экспорт/импорт расположения окон, обновить каталоги.</div>",
    "<div class=\"k\">Правка</div><div class=\"v prose\">○ пока нечего подключать (нет функций поиска/настроек).</div>",
    "<div class=\"k\">Вид</div><div class=\"v prose\">✅ показать/скрыть любое окно (список — по факту открытых окон).</div>",
    "<div class=\"k\">Вставка</div><div class=\"v prose\">✅ новый сценарий/новая заметка · ○ новая гипотеза (нет отдельной панели).</div>",
    "<div class=\"k\">Окно</div><div class=\"v prose\">✅ каскадом/мозаикой/восстановить исходное расположение.</div>",
    "<div class=\"k\">Справка</div><div class=\"v prose\">✅ о программе, этот глоссарий · ○ документация (LAB_MANUAL) не подключена.</div>",
    "</div>",

    "<h3>Общие механизмы</h3>",
    "<div class=\"kv\">",
    "<div class=\"k\">Окна</div><div class=\"v prose\">✅ перетаскивание, примагничивание друг к другу и к краям, изменение размера, свернуть/развернуть/закрыть (закрыть = полностью скрыть, не то же самое, что свернуть), двойной клик по заголовку — развернуть.</div>",
    "<div class=\"k\">Индикатор активности</div><div class=\"v prose\">✅ пульсирующая точка на кнопке окна в таскбаре, если по нему реально идёт задача в очереди.</div>",
    "<div class=\"k\">Совместимость с MT5</div><div class=\"v prose\">✅ есть реальная проверка для экспорта в .set (ADX-гейт/пробный режим + volatility-adaptive масштабирование сетки/TP зафиксировано в 1.0) и режим базы «Файл → Только MT5-совместимость», показывающий ТОЛЬКО карточки, структурно гарантированно идентичные реальному MT5 (никакого расписания/policy.py вообще).</div>",
    "</div>",
  ].join("");

  function openGlossary() {
    if (!window.NevodWM || !NevodWM.openModal) return;
    NevodWM.openModal("Глоссарий", function (body) {
      body.innerHTML = GLOSSARY_HTML;
    });
  }

  window.NevodApp = {
    reloadCatalogs: function () {
      loadCachedSymbols().then(function () {
        document.querySelectorAll(".filter-symbol-select").forEach(function (sel) { populateSymbolSelect(sel); });
        refreshSymbolCounter();
        populateLaunchSymbolSelect();
      });
      return loadCatalogs().then(function (name) {
        if (name) { refreshCatalogView(); refreshScenarios(); refreshInformer(); refreshPersonalPending(); }
      });
    },
    openGlossary: openGlossary,
    openProfilesFlyout: openProfilesFlyout,
    openAutomationSettings: openAutomationSettings,
    openMt5Panel: openMt5Panel,
    setDbMode: setDbMode,
  };
})();

/* ===================== Менеджер тиков (docs/TICK_MANAGER_SPEC.md) =========
   Список пар активного брокера: строка статуса (вердикт-иконка, покрытие
   first..last, возраст), ПОЛОСА ЦЕЛОСТНОСТИ (зелёная база; дыры красным,
   заплатки жёлтым - в масштабе, с подсказкой длительности и % массы) и
   ПОД каждой строкой - однострочное сообщение хода работ (OK / загрузка
   через MT5 / исправление тиков / ...). Пуллинг раз в 5с пока окно
   открыто. */
(function () {
  var VERDICT = {
    green: ["✓", "var(--good)", "в порядке"],
    stale: ["⏳", "#c90", "устарели"],
    defects: ["!", "#c90", "дефекты"],
    red_cross: ["✕", "#c33", "не соответствует стандарту"],
    updating: ["…", "var(--accent)", "обновление"],
    no_data: ["∅", "var(--muted)", "нет данных"],
    unknown: ["?", "var(--muted)", ""]
  };

  function bar(st) {
    var segs = (st.segments || []).map(function (s) {
      var color = s.kind === "hole" ? "#c33" : "#d4a017";
      var w = Math.max(s.pct, 0.4); // даже часовая дыра должна быть видима
      return '<div title="' + s.kind + ': ' + s.start + ' … ' + s.end +
        ' (' + s.hours + 'ч, ' + s.pct + '% массы)" style="position:absolute;' +
        'left:' + s.offset_pct + '%;width:' + w + '%;top:0;bottom:0;background:' + color + ';"></div>';
    }).join("");
    return '<div style="position:relative;height:10px;border-radius:3px;overflow:hidden;' +
      'background:var(--good);opacity:.9;margin:3px 0 2px 0;">' + segs + "</div>";
  }

  function row(st) {
    var v = VERDICT[st.verdict] || VERDICT.unknown;
    var cover = st.covered_from ? (st.covered_from + " … " + st.covered_to +
      " (возраст " + st.age_days + " дн)") : "—";
    // density badge (2026-07-26 thin-data gate): thin = the §5.9 thinning
    // class the workers now refuse; ok = matches the broker-truth registry;
    // no registry truth yet -> no badge at all.
    var dens = "";
    if (st.density && st.density.status === "thin") {
      dens = ' <span style="color:#c33;font-weight:bold;font-size:11px;" title="Тики прорежены против брокерской правды (реестр плотности): худший месяц ' +
        st.density.worst_month + " — " + Math.round((st.density.worst_ratio || 0) * 100) +
        '% от ' + (st.density.worst_truth || 0).toLocaleString() +
        ' тиков. Воркеры откажутся считать на этом окне — перекачайте свежим.">ТОНКИЕ ' +
        Math.round((st.density.worst_ratio || 0) * 100) + "%</span>";
    } else if (st.density && st.density.status === "ok") {
      dens = ' <span class="muted" style="font-size:11px;" title="Плотность совпадает с брокерской правдой (реестр, ' +
        st.density.months_checked + ' мес проверено)">плотн.✓</span>';
    }
    // resolution badge (2026-07-27 ms standard): s/mixed = legacy files the
    // worker gate refuses; redownloading = entries set aside, transient
    if (st.redownloading) {
      dens += ' <span style="color:#c90;font-weight:bold;font-size:11px;" title="Файлы отложены в .legacy_s — идёт перекачка в ms-разрешении (redownload_ms). Это не потеря данных.">перекачка→ms</span>';
    } else if (st.resolution === "s" || st.resolution === "mixed") {
      dens += ' <span style="color:#c33;font-weight:bold;font-size:11px;" title="Легаси-файл в ' +
        (st.resolution === "s" ? "секундном" : "смешанном") +
        ' разрешении — стандарт кэша теперь настоящие ms-тики (time_msc). Воркеры откажутся считать: перекачайте (redownload_ms.py --only ' + st.symbol + ').">' +
        (st.resolution === "s" ? "СЕК" : "СМЕШ") + "</span>";
    } else if (st.resolution === "ms") {
      dens += ' <span class="muted" style="font-size:11px;" title="Настоящие миллисекундные тики (time_msc)">ms✓</span>';
    }
    var busy = st.verdict === "updating";
    var bs = 'style="font-size:11px;padding:1px 8px;" ';
    var buttons =
      '<button class="btn" ' + bs +
      (busy ? "disabled" : "") + ' data-tickman-update="' + st.symbol + '">Обновить</button>' +
      // Stop is available only while an op is running; decoy backfill only
      // when it is NOT (they'd fight over the terminal otherwise).
      (busy
        ? ' <button class="btn" style="font-size:11px;padding:1px 8px;color:#c33;" ' +
          'data-tickman-stop="' + st.symbol + '">Остановить</button>'
        : ' <button class="btn" ' + bs + 'data-tickman-decoy="' + st.symbol +
          '" title="Запустить EA-обманку в MT5 для докачки дыр + обязательная верификация участка">Докачать псевдоботом</button>') +
      (st.verdict === "red_cross" && !busy
        ? ' <button class="btn" ' + bs + ' data-tickman-recheck="' +
          st.symbol + '">Проверить тики ещё раз</button>'
        : "") +
      // backward history pull to the date in the window's «история с» field -
      // heavy full fetch, only when no op is already holding the terminal.
      (!busy
        ? ' <button class="btn" ' + bs + 'data-tickman-backfill="' + st.symbol +
          '" title="Докачать историю тиков с даты из поля «история с» вверху окна (у брокера реальные тики с 2022, часть баз начинается с 2025). Тяжёлая полная закачка, нужен свободный терминал.">⤓ история</button>'
        : "");
    var progress = st.progress || (st.verdict === "green" ? "OK" : "");
    return '<div class="setrow" style="display:block;padding:6px 8px;">' +
      '<div style="display:flex;gap:8px;align-items:center;">' +
      '<span style="color:' + v[1] + ';font-weight:bold;width:16px;text-align:center;">' + v[0] + "</span>" +
      "<b>" + st.symbol + "</b>" +
      '<span class="muted" style="font-size:11px;">' + cover + "</span>" + dens +
      '<span style="margin-left:auto;">' + buttons + "</span></div>" +
      bar(st) +
      '<div class="muted" style="font-size:11px;" title="' +
      (st.reason || "") + '">' + (progress || v[2]) +
      (st.reason && st.verdict !== "green" ? " — " + st.reason : "") + "</div></div>";
  }

  function render(data) {
    var el = document.getElementById("tickmanList");
    if (!el) return;
    document.getElementById("tickmanBroker").textContent = data.broker || "?";
    var cfg = (data.config && data.config.brokers && data.config.brokers[data.broker]) || {};
    document.getElementById("tickmanFreshDays").textContent = cfg.freshness_days || 21;
    var w = document.getElementById("tickmanWatcher");
    if (w && document.activeElement !== w) w.checked = !!data.watcher;
    el.innerHTML = (data.pairs || []).map(row).join("") ||
      '<div class="muted">нет пар в конфиге менеджера</div>';
  }

  function refresh() {
    fetch("/api/tickman/status").then(function (r) { return r.json(); })
      .then(render).catch(function () {});
  }

  document.addEventListener("click", function (e) {
    var g = e.target.getAttribute ? e.target.getAttribute.bind(e.target) : function () { return null; };
    var s = g("data-tickman-update");
    var r = g("data-tickman-recheck");
    var stop = g("data-tickman-stop");
    var decoy = g("data-tickman-decoy");
    var back = g("data-tickman-backfill");
    if (s) fetch("/api/tickman/update/" + s, { method: "POST" }).then(refresh);
    if (r) fetch("/api/tickman/recheck/" + r, { method: "POST" }).then(refresh);
    if (stop) fetch("/api/tickman/stop/" + stop, { method: "POST" }).then(refresh);
    if (decoy) fetch("/api/tickman/decoy/" + decoy, { method: "POST" }).then(refresh);
    if (back) {
      var fromEl = document.getElementById("tickmanBackfillFrom");
      var from = fromEl && fromEl.value;
      if (!from) { alert("Укажите дату в поле «история с» вверху окна"); return; }
      if (!confirm("Докачать историю " + back + " с " + from + "?\n\nЭто полная закачка окна (может занять часы) и требует свободного терминала.")) return;
      fetch("/api/tickman/backfill/" + back, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ from: from })
      }).then(function (r2) { return r2.json(); })
        .then(function (j) { if (j && j.error) alert("Докачка истории: " + j.error); refresh(); })
        .catch(function () { refresh(); });
    }
  });
  var wcb = document.getElementById("tickmanWatcher");
  if (wcb) wcb.addEventListener("change", function () {
    fetch("/api/tickman/watcher", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: wcb.checked })
    });
  });

  refresh();
  setInterval(refresh, 5000);
})();
