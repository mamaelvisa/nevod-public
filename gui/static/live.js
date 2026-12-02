/* NEVOD-LIVE control room (T-541): the page of the live-bots window. Talks only to gui/live_api.py. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var ST = { running: "работает", starting: "стартует", stale: "молчит", down: "лежит", stopped: "остановлен", fatal: "FATAL", disabled: "выключен", error: "ошибка" };
  var LIVE = ["running", "starting", "stale"];
  var S = { ov: null, tab: "monitor", sel: {}, job: null, jobTimer: null, cands: null, pick: "", logTimer: null, busy: false };

  function fmtAge(sec) {
    if (sec == null) return "-";
    if (sec < 90) return Math.round(sec) + " с";
    if (sec < 5400) return Math.round(sec / 60) + " мин";
    return (sec / 3600).toFixed(1) + " ч";
  }
  function fmtMoney(x) { return x == null ? "-" : Number(x).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function toast(msg, err) {
    var d = document.createElement("div");
    if (err) d.className = "err";
    d.textContent = msg;
    $("#toast").appendChild(d);
    setTimeout(function () { d.remove(); }, err ? 14000 : 7000);
  }
  function api(path, body) {
    var opt = { cache: "no-store" };
    if (body !== undefined) {
      opt = { method: "POST", headers: { "Content-Type": "application/json", "X-Nevod-Live": "1" }, body: JSON.stringify(Object.assign({ confirm: true }, body)) };
    }
    return fetch(path, opt).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "ответ не JSON (" + r.status + ")" }; }).then(function (j) { j._status = r.status; return j; });
    }).catch(function (e) { return { ok: false, error: "сервер не отвечает: " + e }; });
  }
  function failText(r) { return r.refusal || r.error || "неизвестная ошибка"; }

  /* ------------------------------------------------------------------ monitor */
  function chip(cls, html) { return '<span class="chip ' + cls + '">' + html + "</span>"; }
  function renderStrip(ov) {
    var h = [];
    h.push(chip(ov.watchdog.alive ? "ok" : "bad", "сторож <b>" + (ov.watchdog.alive ? "работает (pid " + ov.watchdog.pid + ")" : "НЕ РАБОТАЕТ") + "</b>"));
    ov.gateways.forEach(function (g) {
      h.push(chip(g.alive ? "ok" : (g.stop_flag ? "warn" : "bad"), "шлюз " + esc(g.label) + " <b>" + (g.alive ? "pid " + g.pids.join(",") : (g.stop_flag ? "закрыт оператором" : "ЛЕЖИТ")) + "</b>" + (g.seen_min != null ? ' <span class="muted">видели ' + g.seen_min + " мин назад</span>" : "")));
    });
    ov.accounts.forEach(function (a) {
      h.push(chip("info", esc(a.broker) + ": баланс <b>" + fmtMoney(a.balance) + "</b> эквити <b>" + fmtMoney(a.equity) + "</b> плавающий <b>" + fmtMoney(a.floating) + "</b> своб. маржа " + fmtMoney(a.margin_free) + " позиций <b>" + a.open + "</b>"));
    });
    var c = ov.counts, parts = [];
    Object.keys(ST).forEach(function (k) { if (c[k]) parts.push(ST[k] + " " + c[k]); });
    h.push(chip((c.down || c.fatal || c.stale || c.error) ? "bad" : "ok", "боты: <b>" + (parts.join(", ") || "нет") + "</b>"));
    if (ov.pause) h.push(chip("warn", "ПАУЗА: <b>" + esc(ov.pause.paused.join(", ")) + "</b>" + (ov.pause.age_min != null ? " (" + Math.round(ov.pause.age_min) + " мин)" : "")));
    if (ov.recovery && ov.recovery.locked) h.push(chip("info", "идёт подъём ботов (live_recovery, " + Math.round(ov.recovery.age_min) + " мин)"));
    var run = (ov.jobs || []).filter(function (j) { return j.state === "running"; })[0];
    if (run) h.push(chip("info", "операция: <b>" + esc(run.title) + "</b> " + Math.round(run.elapsed_s) + " с"));
    $("#strip").innerHTML = h.join("");
  }
  function tagFor(b) { return b.demo ? "" : ' <span class="tag real">РЕАЛЬНЫЙ - только просмотр</span>'; }
  function btn(act, name, label, cls) { return '<button class="sm ' + (cls || "") + '" data-do="' + act + '" data-name="' + esc(name) + '">' + label + "</button> "; }
  function actionsFor(b) {
    var a = [];
    if (b.demo && b.enabled) {
      if (LIVE.indexOf(b.status) >= 0) { a.push(btn("stop", b.name, "стоп", "stop")); a.push(btn("restart", b.name, "рестарт")); }
      else if (b.status === "down" || b.status === "stopped" || b.status === "fatal") a.push(btn("start", b.name, "старт", "go"));
    }
    if (b.demo) a.push(btn("sets", b.name, "сет"));
    a.push(btn("log", b.name, "журнал"));
    return a.join("");
  }
  function renderBots(ov) {
    var h = "<tr><th>статус</th><th>бот</th><th>символ</th><th>брокер</th><th>magic</th><th>pid</th><th>пульс</th><th>поз. L / S</th><th>реализ.</th><th>карточка</th><th>лот</th><th></th></tr>";
    ov.bots.forEach(function (b) {
      var pend = b.pending ? ' <span class="muted">+' + b.pending + " отл.</span>" : "";
      var ev = b.status === "fatal" ? '<div class="sub">' + esc(b.fatal) + "</div>" : "";
      h += '<tr class="st-' + b.status + '"><td><span class="dot"></span>' + (ST[b.status] || b.status) + '</td>' +
        '<td><a class="link" data-do="detail" data-name="' + esc(b.name) + '">' + esc(b.name) + "</a>" + tagFor(b) + ev + "</td>" +
        "<td>" + esc(b.symbol || "") + "</td><td>" + esc(b.broker || "") + "</td><td>" + esc(b.magic || "") + "</td><td>" + esc(b.pid || "-") + "</td>" +
        '<td title="' + esc(b.hb ? b.hb.ts : "") + '">' + fmtAge(b.hb_age_s) + '</td><td class="num">' + (b.open_long == null ? "-" : b.open_long + " / " + b.open_short) + pend + "</td>" +
        '<td class="num">' + (b.hb ? fmtMoney(b.hb.realized) : "-") + "</td><td>" + esc(b.card_run || "-") + "</td><td>" + esc(b.lots_buy == null ? "-" : b.lots_buy + "/" + b.lots_sell) + "</td>" +
        "<td>" + actionsFor(b) + "</td></tr>";
    });
    $("#bots").innerHTML = h;
  }
  function renderControl(ov) {
    var h = "<tr><th></th><th>статус</th><th>бот</th><th>символ</th><th>вкл. в манифесте</th><th>pid</th><th>поз.</th><th></th></tr>";
    ov.bots.forEach(function (b) {
      var ck = S.sel[b.name] ? "checked" : "";
      h += '<tr class="st-' + b.status + (S.sel[b.name] ? " sel" : "") + '"><td><input type="checkbox" data-sel="' + esc(b.name) + '" ' + ck + (b.demo ? "" : " disabled") + "></td>" +
        '<td><span class="dot"></span>' + (ST[b.status] || b.status) + "</td><td>" + esc(b.name) + tagFor(b) + "</td><td>" + esc(b.symbol || "") + "</td>" +
        "<td>" + (b.enabled ? "да" : "нет") + "</td><td>" + esc(b.pid || "-") + '</td><td class="num">' + (b.open_long == null ? "-" : (b.open_long + b.open_short)) + "</td>" +
        "<td>" + (b.demo ? btn("enable", b.name, b.enabled ? "выключить" : "включить") : "") + "</td></tr>";
    });
    $("#ctl").innerHTML = h;
    var jh = (ov.jobs || []).map(function (j) {
      return '<div><a class="link" data-do="job" data-name="' + esc(j.id) + '">' + esc(j.started) + "</a> " + esc(j.title) + ' - <b>' + esc(j.state) + "</b> " + Math.round(j.elapsed_s) + " с</div>";
    }).join("");
    $("#jobs").innerHTML = jh || '<span class="muted">операций в этой сессии окна ещё не было</span>';
  }
  function fillSelects(ov) {
    ["#setBot", "#logBot"].forEach(function (sel) {
      var el = $(sel), cur = el.value, names = ov.bots.filter(function (b) { return sel === "#logBot" || b.demo; }).sort(function (a, b) { return (b.enabled ? 1 : 0) - (a.enabled ? 1 : 0); }).map(function (b) { return b.name; });
      if (el.dataset.names === names.join("|")) return;
      el.dataset.names = names.join("|");
      el.innerHTML = names.map(function (n) { return "<option>" + esc(n) + "</option>"; }).join("");
      if (names.indexOf(cur) >= 0) el.value = cur;
    });
  }
  function refresh() {
    return api("/api/live/overview").then(function (ov) {
      if (ov.error || !ov.bots) { $("#strip").innerHTML = chip("bad", "<b>" + esc(ov.error || "нет данных") + "</b>"); return; }
      S.ov = ov;
      $("#clock").textContent = ov.now;
      renderStrip(ov); renderBots(ov); fillSelects(ov);
      if (S.tab === "control") renderControl(ov);
      if (S.tab === "sets" && !S.cands) loadSets();
      var run = (ov.jobs || []).filter(function (j) { return j.state === "running"; })[0];
      if (run && !S.job) watchJob(run.id);
    });
  }

  /* ------------------------------------------------------------------ jobs */
  function watchJob(id) {
    S.job = id;
    clearInterval(S.jobTimer);
    var bar = $("#jobbar");
    bar.classList.remove("hidden");
    function tick() {
      api("/api/live/jobs/" + id).then(function (r) {
        if (!r.job) { bar.innerHTML = esc(failText(r)); return; }
        var j = r.job, done = j.state !== "running";
        bar.innerHTML = '<b>' + esc(j.title) + "</b> - " + esc(j.state) + (done ? " (код " + j.rc + ")" : "...") + " " + Math.round(j.elapsed_s) + ' с <button class="sm" id="jobx">закрыть</button><pre>' + esc((r.log || []).slice(-16).join("\n")) + "</pre>";
        $("#jobx").onclick = function () { bar.classList.add("hidden"); S.job = null; };
        if (done) { clearInterval(S.jobTimer); refresh(); }
      });
    }
    tick();
    S.jobTimer = setInterval(tick, 2000);
  }
  function after(r, okText) {
    if (r.refusal || r.error) { toast(failText(r), true); return; }
    if (r.job) { toast("операция запущена: " + r.job.title); watchJob(r.job.id); }
    else toast(r.message || okText || "готово");
    refresh();
  }
  function byName(n) { return (S.ov ? S.ov.bots : []).filter(function (b) { return b.name === n; })[0]; }
  function openCount(b) { return (b.open_long || 0) + (b.open_short || 0); }
  function selected() { return Object.keys(S.sel).filter(function (k) { return S.sel[k]; }); }

  function doStart(names, all) {
    var bots = names.map(byName).filter(Boolean), fatal = bots.filter(function (b) { return b.status === "fatal"; });
    var msg = all ? "Запустить ВСЕХ включённых ботов?\nЭто live_recovery.ps1: упавшие поднимаются по очереди (около 45 с на бота), работающие и остановленные намеренно пропускаются." : "Запустить: " + names.join(", ") + "?";
    if (fatal.length) msg += "\n\nУ " + fatal.map(function (b) { return b.name; }).join(", ") + " последний запуск кончился FATAL:\n" + fatal.map(function (b) { return b.fatal; }).join("\n") + "\n\nЗапускать можно, только если причина разобрана.";
    if (!confirm(msg)) return;
    api("/api/live/start", { names: names, all: !!all, ack_fatal: fatal.length > 0 || $("#ackFatal").checked, force_flag: $("#forceFlag").checked }).then(function (r) { after(r); });
  }
  function doStop(names, all) {
    var bots = names.map(byName).filter(Boolean), pos = bots.reduce(function (s, b) { return s + openCount(b); }, 0);
    var msg = (all ? "Остановить ВСЕХ включённых ботов?" : "Остановить: " + names.join(", ") + "?") + "\nСтоп - пауза проекта (stop.flag): бот дойдёт до конца итерации и выйдет, сторож его не поднимет." + (pos ? "\nОткрытые позиции (" + pos + ") остаются у брокера и без бота не управляются." : "");
    if (!confirm(msg)) return;
    api("/api/live/stop", { names: names, all: !!all }).then(function (r) { after(r); });
  }
  function doRestart(name) {
    var b = byName(name);
    if (!confirm("Перезапустить " + name + "?\nПауза, затем возобновление (live_recovery поднимет бота; позиции у брокера: " + (b ? openCount(b) : "?") + ").")) return;
    api("/api/live/restart", { name: name }).then(function (r) { after(r); });
  }
  function doEnable(name) {
    var b = byName(name), on = !b.enabled;
    if (!confirm((on ? "Включить " : "Выключить ") + name + " в манифесте?\n" + (on ? "Сторож начнёт поднимать его при падении." : "Сторож перестанет его поднимать."))) return;
    api("/api/live/enable", { name: name, enabled: on }).then(function (r) { after(r); });
  }

  /* ------------------------------------------------------------------ drawer */
  function kv(pairs) { return '<div class="kv">' + pairs.map(function (p) { return "<div>" + esc(p[0]) + "</div><div>" + p[1] + "</div>"; }).join("") + "</div>"; }
  function settingsTable(a, b) {
    var keys = Object.keys(Object.assign({}, a, b)).sort(), h = "<table class='grid'><tr><th>поле</th><th>buy</th><th>sell</th></tr>";
    keys.forEach(function (k) { var d = JSON.stringify(a[k]) !== JSON.stringify(b[k]); h += "<tr><td>" + esc(k) + "</td><td>" + esc(JSON.stringify(a[k])) + "</td><td" + (d ? ' style="color:#d29922"' : "") + ">" + esc(JSON.stringify(b[k])) + "</td></tr>"; });
    return h + "</table>";
  }
  function openDetail(name) {
    var d = $("#drawer");
    d.classList.remove("hidden");
    d.innerHTML = "загрузка...";
    api("/api/live/bot/" + encodeURIComponent(name)).then(function (r) {
      if (!r.view) { d.innerHTML = esc(failText(r)); return; }
      var v = r.view, h = '<button class="sm x" id="dx">закрыть</button><h2>' + esc(v.name) + tagFor(v) + " - " + (ST[v.status] || v.status) + "</h2>";
      h += kv([["символ / magic", esc(v.symbol) + " / " + esc(v.magic)], ["брокер / логин", esc(v.broker) + " / " + esc(v.login)], ["pid / запущен", esc(v.pid || "-") + " / " + esc(v.started || "-")],
        ["последний 'live driver up'", esc(v.last_up || "-")], ["карточка", esc(v.card_run || "-") + ' <span class="muted">' + esc(v.card_path || "") + "</span>"],
        ["лот buy/sell, max_grid_lot", esc(v.lots_buy) + " / " + esc(v.lots_sell) + ", " + esc(v.max_grid_lot)], ["папка состояния", esc(v.state_dir)],
        ["stop.flag", v.flag.exists ? "стоит (" + (v.flag.ours ? "наш" : "ЧУЖОЙ") + (v.flag.recorded ? ", в записи паузы" : "") + ")" : "нет"], ["FATAL", esc(v.fatal || "нет")], ["конфиг", esc(v.config)]]);
      h += "<h3>События (без сердцебиений)</h3><pre class='log'>" + esc((r.events || []).slice(-30).join("\n")) + "</pre>";
      h += "<h3>Последние сердцебиения</h3><pre class='log'>" + esc((r.alerts || []).slice(-4).join("\n")) + "</pre>";
      h += "<h3>Последние исполнения</h3>";
      h += (r.fills && r.fills.length) ? "<table class='grid'><tr><th>сделка</th><th>цена заявки</th><th>цена исполнения</th></tr>" + r.fills.map(function (f) { return "<tr><td>" + esc(f.deal) + "</td><td>" + esc(f.intent_price) + "</td><td>" + esc(f.fill_price) + "</td></tr>"; }).join("") + "</table>" : "<span class='muted'>в копилке исполнений по боту записей нет</span>";
      h += "<h3>Настройки сета (settings_buy / settings_sell)</h3>" + settingsTable(r.settings_buy, r.settings_sell);
      h += "<h3>expected_spec</h3><pre class='log'>" + esc(JSON.stringify(r.expected_spec, null, 1)) + "</pre>";
      d.innerHTML = h;
      $("#dx").onclick = function () { d.classList.add("hidden"); };
    });
  }

  /* ------------------------------------------------------------------ sets */
  function loadSets() {
    var name = $("#setBot").value;
    if (!name) return;
    S.cands = { loading: true };
    api("/api/live/sets/" + encodeURIComponent(name)).then(function (r) {
      if (!r.candidates) { $("#cands").innerHTML = "<tr><td>" + esc(failText(r)) + "</td></tr>"; S.cands = null; return; }
      S.cands = r; S.pick = "";
      var cur = r.current || {};
      $("#setCur").textContent = "сейчас: карточка " + (cur.run_id || "-") + ", символ " + r.base_symbol + ", брокер " + r.broker;
      var h = "<tr><th></th><th>карточка</th><th>теги</th><th>оценка</th><th>ликвидация</th><th>пол</th><th>сделок</th><th>файл</th></tr>";
      r.candidates.forEach(function (c, i) {
        h += '<tr class="' + (c.current ? "cur " : "") + '" data-cand="' + i + '"><td><input type="radio" name="cand" ' + (c.current ? "" : "") + "></td><td>" + esc(c.run_id || "-") + (c.current ? " <b>(сейчас)</b>" : "") + '<div class="sub">' + esc(c.path) + "</div></td><td>" +
          (c.tags || []).map(function (t) { return '<span class="tag">' + esc(t) + "</span>"; }).join("") + '</td><td class="num">' + esc(c.score == null ? "-" : c.score) + '</td><td class="num">' + esc(c.liquidation == null ? "-" : c.liquidation) + '</td><td class="num">' + esc(c.floor == null ? "-" : c.floor) + '</td><td class="num">' + esc(c.trades == null ? "-" : c.trades) + "</td><td>" + (c.exists ? "есть" : '<span style="color:#f85149">нет</span>') + "</td></tr>";
      });
      $("#cands").innerHTML = h;
    });
  }
  function pickedCard() {
    var typed = $("#setPath").value.trim();
    if (typed) return typed;
    return S.pick;
  }
  function setBody() { return { bot: $("#setBot").value, card: pickedCard(), keep_lots: $("#keepLots").checked, keep_switches: $("#keepSw").checked, probe: $("#probe").checked }; }
  function setAction(kind) {
    var b = setBody();
    if (!b.bot) return toast("выберите бота", true);
    if (!b.card) return toast("выберите карточку в таблице или впишите путь", true);
    var out = $("#setOut");
    if (kind === "preview") {
      out.innerHTML = "<h3>Отличия</h3>собираю...";
      api("/api/live/sets/preview", b).then(function (r) {
        if (r.refusal || r.error) { out.innerHTML = "<h3>Отказ</h3>" + esc(failText(r)); return; }
        var h = "<h3>Отличия: " + r.n_changed + " полей" + (r.same_card ? " (карточка та же)" : "") + ", max_grid_lot " + esc(r.max_grid_lot) + "</h3>";
        h += "<ul>" + (r.notes || []).map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + "</ul>";
        h += "<table class='grid diff'><tr><th>поле</th><th>было</th><th>станет</th></tr>" + r.diff.slice(0, 250).map(function (d) { return "<tr><td>" + esc(d.field) + '</td><td class="old">' + esc(JSON.stringify(d.old)) + '</td><td class="new">' + esc(JSON.stringify(d.new)) + "</td></tr>"; }).join("") + "</table>";
        out.innerHTML = h;
      });
    } else if (kind === "check") {
      out.innerHTML = "<h3>Проверка принятия</h3>идёт (до 2.5 минут: снимок книги бота сохраняется раз в 30 с)...";
      api("/api/live/sets/check", b).then(function (r) {
        if (r.refusal && !r.report) { out.innerHTML = "<h3>Отказ</h3>" + esc(failText(r)); return; }
        out.innerHTML = "<h3>Проверка принятия: " + (r.ok ? '<span style="color:#3fb950">ПРОШЛА</span>' : '<span style="color:#f85149">ОТКАЗ ИНСТРУМЕНТА</span>') + "</h3><pre class='log'>" + esc(r.report || failText(r)) + "</pre>";
      });
    } else if (kind === "dry") {
      api("/api/live/sets/apply", Object.assign(b, { restart: false, dry: true })).then(function (r) { after(r); });
    } else {
      var bot = byName(b.bot), n = bot ? openCount(bot) : 0;
      if (!confirm("Заменить сет у " + b.bot + " на карточку из выбора?\n\nБудет: копия конфига, пауза бота, новая папка состояния (старая отложена), запуск, первое сердцебиение; при сбое откат." + (n ? "\nОткрыто позиций: " + n + " - сначала проверка принятия, без неё замена не начнётся." : "") + "\n\nЭто настоящая замена на живом демо-боте.")) return;
      api("/api/live/sets/apply", Object.assign(b, { restart: true, dry: false })).then(function (r) { after(r); });
    }
  }

  /* ------------------------------------------------------------------ log */
  function loadLog() {
    var name = $("#logBot").value;
    if (!name) return;
    api("/api/live/log/" + encodeURIComponent(name) + "?kind=" + $("#logKind").value + "&n=" + $("#logN").value).then(function (r) {
      var lines = r.lines || [], f = $("#logFilter").value.trim();
      if (f) { try { var re = new RegExp(f, "i"); lines = lines.filter(function (l) { return re.test(l); }); } catch (e) { /* a half-typed regexp */ } }
      var pre = $("#logView"), stick = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
      pre.textContent = r.exists === false ? "файла нет: " + r.path : lines.join("\n");
      if ($("#logFollow").checked && stick) pre.scrollTop = pre.scrollHeight;
    });
  }
  function showTab(t) {
    S.tab = t;
    $$("#tabs button").forEach(function (b) { b.classList.toggle("on", b.dataset.tab === t); });
    $$(".tab").forEach(function (d) { d.classList.toggle("hidden", d.id !== "tab-" + t); });
    clearInterval(S.logTimer);
    if (t === "control" && S.ov) renderControl(S.ov);
    if (t === "sets" && !S.cands) loadSets();
    if (t === "log") { loadLog(); S.logTimer = setInterval(function () { if ($("#logFollow").checked) loadLog(); }, 4000); }
  }

  /* ------------------------------------------------------------------ wiring */
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-do]");
    if (t) {
      var n = t.dataset.name;
      ({ start: function () { doStart([n], false); }, stop: function () { doStop([n], false); }, restart: function () { doRestart(n); }, enable: function () { doEnable(n); },
        detail: function () { openDetail(n); }, job: function () { watchJob(n); },
        sets: function () { showTab("sets"); $("#setBot").value = n; S.cands = null; loadSets(); },
        log: function () { showTab("log"); $("#logBot").value = n; loadLog(); } }[t.dataset.do] || function () {})();
      return;
    }
    var a = e.target.closest("[data-act]");
    if (a) {
      var act = a.dataset.act, sel = selected();
      if (act === "start-all") doStart([], true);
      else if (act === "stop-all") doStop([], true);
      else if (!sel.length) toast("отметьте ботов в таблице", true);
      else if (act === "start-sel") doStart(sel, false);
      else if (act === "stop-sel") doStop(sel, false);
      else if (act === "restart-sel") { if (sel.length !== 1) toast("перезапуск - по одному боту", true); else doRestart(sel[0]); }
      return;
    }
    var sa = e.target.closest("[data-sact]");
    if (sa) { setAction(sa.dataset.sact); return; }
    var tab = e.target.closest("#tabs button");
    if (tab) { showTab(tab.dataset.tab); return; }
    var row = e.target.closest("tr[data-cand]");
    if (row && S.cands && S.cands.candidates) {
      var c = S.cands.candidates[+row.dataset.cand];
      S.pick = c.path;
      $("#setPath").value = "";
      $$("#cands tr").forEach(function (r) { r.classList.remove("sel"); });
      row.classList.add("sel");
      var rb = row.querySelector("input"); if (rb) rb.checked = true;
    }
  });
  document.addEventListener("change", function (e) {
    var s = e.target.getAttribute && e.target.getAttribute("data-sel");
    if (s) { S.sel[s] = e.target.checked; if (S.ov) renderControl(S.ov); }
    if (e.target.id === "setBot") { S.cands = null; loadSets(); }
    if (e.target.id === "logBot" || e.target.id === "logKind" || e.target.id === "logN") loadLog();
  });
  $("#logFilter").addEventListener("input", loadLog);
  $("#refresh").onclick = refresh;
  setInterval(function () { if ($("#auto").checked && !document.hidden) refresh(); }, 5000);
  refresh();
})();
