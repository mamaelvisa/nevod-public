# -*- coding: utf-8 -*-
"""T-027: ворота скрининга Т41 обязательны на ВСЕХ путях запуска.

Приёмка задачи дословно: «Кандидат без свежего скрининга не запускается
НИКАКИМ путём». До 2026-08-15 ворота стояли только на приёмке тикета
менеджера (`python -m python_bridge.manager add campaign`), да и там по
умолчанию ТОЛЬКО ПРЕДУПРЕЖДАЛИ, а прямые пути - драйвер walk_forward,
этап launch оркестратора, --enqueue-gaps каталога - проходили мимо.

Здесь проверяются три вещи и в таком порядке:
  1. правило свежести (чистые функции, рукописные входы);
  2. пересчёт на месте: несвежий вердикт - повод потратить секунду, а не
     повод остановить лабораторию; сломанный пересчёт НЕ становится «всё
     хорошо» (закрытый отказ);
  3. сами пути запуска, подпроцессом: раньше проходили - теперь
     отвергаются, а с легальным обходом проходят и печатают причину.
"""

from conftest import requires_data          # noqa: E402  (T-174)

pytestmark = requires_data("ticks")
import json
import os
import subprocess
import sys

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.manager import launch_gates as G  # noqa: E402
from scripts import launch_guard as LG  # noqa: E402

NOW = 1_755_000_000.0
DAY = LG.DAY
PY = sys.executable

#: золото - мотивирующий провал Т41: медиана 12.75 при пороге 6.63
GOLD = "XAUUSD"
#: символа нет в кэше H1 - скрининг не считается вообще («нет данных»)
ABSENT = "ZZZFAKE"


def _verdict(ok=True, ts=NOW, median=4.30, threshold=6.63, why=None):
    return {"symbol": "AUDCAD", "ts": ts, "ok": ok, "median_run": median,
            "worst_run": 7.26, "threshold": threshold, "baseline": 5.10,
            "ceiling": 1.3, "why": why, "source": "leg_pipeline.stage_screen"}


@pytest.fixture()
def store(tmp_path):
    """Хранилище вердиктов - КЭШ, а не улика: тесты не имеют права
    трогать боевое run_catalog/_screening/verdicts.json."""
    return str(tmp_path / "verdicts.json")


@pytest.fixture()
def cache(tmp_path):
    """Пустой «кэш H1»: без файлов правило mtime не срабатывает."""
    d = tmp_path / "tick_cache"
    d.mkdir()
    return str(d)


# ---------------------------------------------------------------------------
# 1. правило свежести
# ---------------------------------------------------------------------------

def test_no_verdict_is_stale(cache):
    assert LG.stale_reason("AUDCAD", None, now=NOW, max_age_days=30,
                           cache=cache) == "вердикта нет"


def test_verdict_without_timestamp_is_stale(cache):
    v = _verdict()
    v["ts"] = None
    assert "метки времени" in LG.stale_reason("AUDCAD", v, now=NOW,
                                              max_age_days=30, cache=cache)


def test_age_ceiling_is_the_measured_one(cache):
    """30 дней - не «месяц на глаз», а число из scripts/screen_freshness.py:
    вердикт, пролежавший 30 дней, расходится с сегодняшним пересчётом в
    3.15% случаев против 6.12% на 91 дне (шаг квартального окна)."""
    fresh = _verdict(ts=NOW - 29 * DAY)
    stale = _verdict(ts=NOW - 31 * DAY)
    assert LG.stale_reason("AUDCAD", fresh, now=NOW, max_age_days=30,
                           cache=cache) is None
    why = LG.stale_reason("AUDCAD", stale, now=NOW, max_age_days=30, cache=cache)
    assert "31.0 дн." in why and "30 дн." in why


def test_verdict_without_its_own_threshold_is_stale(cache):
    """Записи leg_pipeline до 15.08.2026 хранили median_run без порога, и
    отказ печатался как «>= порога None (BASELINE_RUN None x None)» -
    число, с которым сравнивали, терялось ровно там, где его предъявляют."""
    v = _verdict(threshold=None)
    assert "не помнит порога" in LG.stale_reason("AUDCAD", v, now=NOW,
                                                 max_age_days=30, cache=cache)


def test_new_h1_bars_make_a_young_verdict_stale(cache):
    """Точный триггер: скрининг - функция ОТ ЭТИХ БАРОВ, поэтому дозакачка
    H1 старит вердикт мгновенно, а всё остальное время не старит зря."""
    p = os.path.join(cache, "AUDCAD_H1_2022-05-15_2026-07-15_deadbeef_rates.parquet")
    open(p, "wb").close()
    os.utime(p, (NOW - 1 * DAY, NOW - 1 * DAY))
    v = _verdict(ts=NOW - 2 * DAY)
    assert "кэш H1 обновлялся" in LG.stale_reason("AUDCAD", v, now=NOW,
                                                  max_age_days=30, cache=cache)
    # тот же вердикт, записанный ПОСЛЕ дозакачки, свежий
    assert LG.stale_reason("AUDCAD", _verdict(ts=NOW), now=NOW,
                           max_age_days=30, cache=cache) is None


# ---------------------------------------------------------------------------
# 2. пересчёт на месте
# ---------------------------------------------------------------------------

def test_stale_verdict_is_recomputed_not_refused(monkeypatch, store, cache):
    calls = []

    def fake_screen(symbol, now=None, store_path=None):
        calls.append(symbol)
        return _verdict(ts=now)

    monkeypatch.setattr(G, "screen_symbol", fake_screen)
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: _verdict(ts=NOW - 90 * DAY))
    v, note = LG.fresh_verdict("AUDCAD", now=NOW, max_age_days=30,
                               store_path=store, cache=cache)
    assert calls == ["AUDCAD"]
    assert v["ts"] == NOW and "пересчитан на месте" in note


def test_fresh_verdict_is_not_recomputed(monkeypatch, store, cache):
    def boom(*a, **k):
        raise AssertionError("свежий вердикт пересчитывать незачем")

    monkeypatch.setattr(G, "screen_symbol", boom)
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: _verdict(ts=NOW - 1 * DAY))
    v, note = LG.fresh_verdict("AUDCAD", now=NOW, max_age_days=30,
                               store_path=store, cache=cache)
    assert note is None and v["median_run"] == 4.30


def test_broken_recompute_fails_CLOSED(monkeypatch, store, cache):
    """Сломанный пересчёт - не разрешение. Ворота Т38/Т41 фейлятся ОТКРЫТО
    на СВОЕЙ поломке, но «нечем судить» всегда закрыто, и просроченный
    вердикт после неудачного пересчёта - именно этот случай."""
    def boom(*a, **k):
        raise RuntimeError("битый parquet")

    monkeypatch.setattr(G, "screen_symbol", boom)
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: _verdict(ts=NOW - 90 * DAY))
    gv, note = LG.check("AUDCAD", now=NOW, max_age_days=30, store_path=store,
                        cache=cache)
    assert "пересчёт СЛОМАЛСЯ" in note and "битый parquet" in note
    assert gv.blocks and gv.kind == G.NO_DATA


# ---------------------------------------------------------------------------
# 3. сам отказ и легальный обход
# ---------------------------------------------------------------------------

def test_guard_refuses_failed_screen_and_names_the_numbers(monkeypatch, store, cache):
    import io
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: dict(
        _verdict(ok=False, median=12.75), symbol=GOLD))
    buf = io.StringIO()
    with pytest.raises(LG.LaunchRefused) as e:
        LG.guard(GOLD, now=NOW, store_path=store, cache=cache, stream=buf)
    assert "12.75" in e.value.lines[-1] and "6.63" in e.value.lines[-1]
    assert "--skip-screen" in buf.getvalue()


def test_guard_bypass_with_reason_passes_and_prints_it(monkeypatch, store, cache):
    import io
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: dict(
        _verdict(ok=False, median=12.75), symbol=GOLD))
    buf = io.StringIO()
    gv = LG.guard(GOLD, skip_screen="Т42: золото гоняем сознательно", now=NOW,
                  store_path=store, cache=cache, stream=buf)
    assert gv.kind == G.ACK and not gv.blocks
    out = buf.getvalue()
    assert "ОБХОД" in out and "золото гоняем сознательно" in out
    assert "12.75" in out                      # причина не прячет число


def test_guard_bypass_without_reason_is_not_a_bypass(monkeypatch, store, cache):
    import io
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: dict(
        _verdict(ok=False, median=12.75), symbol=GOLD))
    for empty in ("", "   "):
        with pytest.raises(LG.LaunchRefused):
            LG.guard(GOLD, skip_screen=empty, now=NOW, store_path=store,
                     cache=cache, stream=io.StringIO())


def test_guard_or_exit_uses_code_2(monkeypatch, store, cache):
    import io
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: None)
    monkeypatch.setattr(G, "screen_symbol", lambda s, now=None, store_path=None: None)
    with pytest.raises(SystemExit) as e:
        LG.guard_or_exit(ABSENT, now=NOW, store_path=store, cache=cache,
                         stream=io.StringIO())
    assert e.value.code == LG.GATE_EXIT_CODE


# ---------------------------------------------------------------------------
# 3b. форма тикета - вход для будущей заплаты в QueueStore.add
# ---------------------------------------------------------------------------

def test_ticket_bypass_reason_read_from_both_spellings():
    """Ручной тикет пишет skip_screen прямо в args, CLI менеджера - в
    запись ворот. Обе дороги ведут к одной причине, и знать об этом должен
    один этот код, а не каждый вызывающий."""
    assert LG.ticket_skip_reason({"skip_screen": "Т42 осознанно"}) == "Т42 осознанно"
    assert LG.ticket_skip_reason(
        {"launch_gates": {"skip_screen": "Т42 из CLI"}}) == "Т42 из CLI"
    assert LG.ticket_skip_reason({"skip_screen": "  "}) is None   # без причины
    assert LG.ticket_skip_reason({}) is None
    assert LG.ticket_skip_reason(None) is None


def test_guard_ticket_refuses_gold_and_honours_the_reason(monkeypatch, store, cache):
    import io
    monkeypatch.setattr(G, "load_verdict", lambda s, p=None: dict(
        _verdict(ok=False, median=12.75), symbol=GOLD))
    args = {"symbol": GOLD, "n_trials": 35}
    with pytest.raises(LG.LaunchRefused):
        LG.guard_ticket(args, now=NOW, store_path=store, cache=cache,
                        stream=io.StringIO())
    buf = io.StringIO()
    gv = LG.guard_ticket(dict(args, skip_screen="Т42: золото сознательно"),
                         now=NOW, store_path=store, cache=cache, stream=buf)
    assert gv.kind == G.ACK and "золото сознательно" in buf.getvalue()


def test_ticket_without_symbol_is_not_the_gates_business(monkeypatch, store, cache):
    monkeypatch.setattr(G, "load_verdict",
                        lambda *a, **k: pytest.fail("ворота считали тикет без символа"))
    assert LG.guard_ticket({"n_trials": 35}, now=NOW, store_path=store,
                           cache=cache) is None


# ---------------------------------------------------------------------------
# 4. ПУТИ ЗАПУСКА (подпроцессом, на настоящем скрининге по H1 из кэша)
# ---------------------------------------------------------------------------

def _run(argv, store_path, cwd=ROOT):
    env = dict(os.environ, PYTHONIOENCODING="utf-8",
               NEVOD_SCREEN_STORE=str(store_path))
    return subprocess.run([PY, "-X", "utf8", *argv], capture_output=True,
                          text=True, cwd=cwd, env=env, timeout=300,
                          encoding="utf-8")


@requires_data("glob:tick_cache/XAUUSD_H1_*_rates.parquet")
def test_cli_refuses_gold_and_passes_with_a_reason(store):
    r = _run(["scripts/launch_guard.py", GOLD], store)
    assert r.returncode == LG.GATE_EXIT_CODE
    assert "12.75" in r.stderr and "6.63" in r.stderr

    ok = _run(["scripts/launch_guard.py", GOLD, "--skip-screen",
               "Т42: золото гоняем сознательно"], store)
    assert ok.returncode == 0
    assert "ОБХОД" in ok.stderr and "сознательно" in ok.stderr
    # вердикт лёг в ХРАНИЛИЩЕ теста, а не в боевое
    assert GOLD in json.load(open(store, encoding="utf-8"))


@requires_data("glob:tick_cache/XAUUSD_H1_*_rates.parquet")
def test_walk_forward_driver_is_gated(store, tmp_path):
    """РАНЬШЕ ПРОХОДИЛ. Драйвер полагался на ворота приёмки тикета, а те по
    умолчанию только предупреждают - непроскринённый символ уезжал на
    ферму на сутки."""
    out = tmp_path / "wf_gold"
    r = _run(["scripts/walk_forward.py", GOLD, "2025-01-01", "2025-03-01",
              "--out-dir", str(out)], store)
    assert r.returncode == LG.GATE_EXIT_CODE
    assert "ОТКАЗ" in r.stderr and "12.75" in r.stderr
    # отказ обязан не оставить следов: ни каталога, ни файла состояния
    assert not out.exists()


@requires_data("glob:tick_cache/XAUUSD_H1_*_rates.parquet")
def test_walk_forward_bypass_runs(store, tmp_path):
    """С легальным обходом драйвер идёт дальше и печатает причину. Окно
    взято такое, что фолдов НОЛЬ - проверяются ворота, а не ферма."""
    out = tmp_path / "wf_gold_ack"
    r = _run(["scripts/walk_forward.py", GOLD, "2025-01-01", "2025-03-01",
              "--out-dir", str(out), "--skip-screen",
              "Т42: золото гоняем сознательно"], store)
    assert r.returncode == 0, r.stderr
    assert "ОБХОД" in r.stderr and "сознательно" in r.stderr
    assert "0 folds" in r.stdout


def test_leg_pipeline_launch_stage_is_gated(store):
    """РАНЬШЕ ПРОХОДИЛ. `--stage launch` в одиночку минует собственный этап
    screen конвейера - и обещанные ворота на этом пути не стояли."""
    r = _run(["scripts/leg_pipeline.py", GOLD, "--stage", "launch"], store)
    assert r.returncode == LG.GATE_EXIT_CODE
    assert "would_run" not in r.stdout
    assert "ворота Т41 отклонили" in r.stdout

    ok = _run(["scripts/leg_pipeline.py", GOLD, "--stage", "launch",
               "--skip-screen", "Т42: осознанно"], store)
    assert ok.returncode == 0, ok.stderr
    assert "would_run" in ok.stdout and "ОБХОД" in ok.stderr


def test_query_catalog_enqueue_gaps_is_gated(store, tmp_path):
    """РАНЬШЕ ПРОХОДИЛ. --enqueue-gaps пишет тикеты кампаний ПРЯМО в
    очередь (QueueStore.add), мимо CLI менеджера: пустая картотека даёт
    строку not_tested на каждый запрошенный диапазон, и целый каталог
    дырок мог уехать в очередь по осуждённому символу."""
    cat, queue = tmp_path / "cat", tmp_path / "queue"
    cat.mkdir()
    queue.mkdir()
    argv = ["scripts/query_catalog.py", str(cat), "--symbol",
            f"{GOLD}:2025-01-01:2025-06-01", "--enqueue-gaps",
            "--queue-dir", str(queue)]
    r = _run(argv, store)
    assert r.returncode == LG.GATE_EXIT_CODE
    assert "0 ticket(s)" in r.stdout and "ворота Т41 отклонили" in r.stdout
    assert not list(queue.glob("*.json"))

    ok = _run([*argv, "--skip-screen", "Т42: осознанная кампания"], store)
    assert ok.returncode == 0, ok.stderr
    assert "ОБХОД" in ok.stderr and "осознанная кампания" in ok.stderr
    # обход ставит ОБА тикета пары (докачка тиков + кампания)
    assert len(list(queue.glob("*.json"))) == 2
