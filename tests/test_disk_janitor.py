# -*- coding: utf-8 -*-
"""disk_janitor: the escalation policy, and the promises around it.

The policy is the part worth pinning: cheap tiers always, the expensive
one (rebuildable derived layer) only when the cheap ones plainly cannot
cover the gap, and a stop as soon as the target is met - every tier below
the first costs rebuild time later.
"""

import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    path = os.path.join(ROOT, "scripts", "disk_janitor.py")
    spec = importlib.util.spec_from_file_location("disk_janitor_ut", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dj = _load()
FLOOR, TARGET = 30.0, 60.0


@pytest.fixture(autouse=True)
def _alert_memory_in_a_temp_file(monkeypatch, tmp_path):
    """06.10.2026: the memory of the last alert is NEVER the real logs/disk_janitor_alert.json - a test that alerts there would silence the real janitor for six hours."""
    monkeypatch.setattr(dj, "ALERT_STATE", str(tmp_path / "alert_state.json"))


# --- the plan --------------------------------------------------------------

def test_healthy_disk_is_left_alone():
    assert dj.plan(45.0, FLOOR, TARGET) == []
    assert dj.plan(FLOOR, FLOOR, TARGET) == []      # at the floor = not below


def test_mild_shortage_uses_only_free_tiers():
    # ЯРУС locks ИДЁТ ПЕРВЫМ И ОСВОБОЖДАЕТ НОЛЬ БАЙТ (T-263, 08.09): брошенный лок
    # сборки стоит не места, а ЧАСОВ - каждый воркер, наткнувшийся на него, спит до
    # таймаута. Тест перечислял ярусы жёстким списком и после T-263 остался красным,
    # а preflight гоняет guard-набор и этого не видел (найдено 15.09 полным прогоном).
    tiers = dj.plan(25.0, FLOOR, TARGET)
    assert tiers == ["locks", "tmp", "optuna-tmp", "vintages", "covered"]
    assert "sidecars" not in tiers, "rebuild cost is not paid on a mild dip"


def test_severe_shortage_adds_the_expensive_tier():
    assert "sidecars" in dj.plan(10.0, FLOOR, TARGET)     # below floor/2
    assert "sidecars" in dj.plan(3.0, FLOOR, TARGET)      # the real incident


def test_quarter_target_rule_also_triggers_the_lever():
    # floor/2 = 25 would not fire at 20 if the target were huge; target/4
    # is the second trigger, so a big target cannot mask an empty disk
    assert "sidecars" in dj.plan(20.0, 50.0, 200.0)


def test_cheapest_first_ordering_is_stable():
    tiers = dj.plan(1.0, FLOOR, TARGET)
    assert tiers.index("tmp") < tiers.index("vintages") < tiers.index("covered")
    assert tiers[-1] == "sidecars", "the rebuildable layer goes last"


def test_every_planned_tier_is_a_known_tier():
    known = {name for name, _argv, _cost in dj.TIERS}
    assert set(dj.plan(1.0, FLOOR, TARGET)) <= known


def test_only_the_sidecar_tier_is_marked_as_costing_a_rebuild():
    costs = {name for name, _argv, c in dj.TIERS if c}
    assert costs == {"sidecars"}


# --- defaults are tied to the fleet policy, not invented -------------------

def test_floor_defaults_above_the_workers_own_disk_floor():
    from python_bridge.fleet_policy import DISK_FLOOR_GB
    assert dj.DEFAULT_FLOOR_GB >= DISK_FLOOR_GB * 2
    assert dj.DEFAULT_TARGET_GB > dj.DEFAULT_FLOOR_GB


# --- sweep orchestration (no real deletion) -------------------------------

def test_sweep_stops_as_soon_as_the_target_is_reached(monkeypatch, tmp_path):
    calls = []
    frees = iter([5.0, 50.0, 61.0, 61.0, 61.0, 61.0])

    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: next(frees))
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': (
        calls.append(name) or {"tier": name, "rc": 0, "seconds": 0.1,
                               "locked_skipped": 0, "tail": ""}))
    entry = dj.sweep(FLOOR, TARGET)
    # ПЕРВЫМ ИДЁТ locks (T-263): он освобождает ноль байт, но снимает часы ожидания
    # воркеров на брошенном локе. Проверяется здесь ОСТАНОВКА по достижении цели,
    # а не состав ярусов - поэтому важно, что вызовов ровно два, а не какие они.
    assert calls == ["locks", "tmp"], "must not keep sweeping past target"
    assert entry["verdict"] == "ок"


def test_free_tiers_falling_short_escalate_before_alerting(monkeypatch, tmp_path):
    """The plan is computed once; a shortage that looked mild must still be
    able to reach for the paid tier rather than wake a human (production
    finding, first run at a raised floor)."""
    calls, alerts = [], []
    # mild at entry (no sidecars in the plan), still short after the four
    # free tiers, restored only by the escalation: 1 reading before, one
    # per tier, one after the loop, two inside the escalation
    # по одному показанию на ЯРУС, а их пять с T-263 (locks идёт первым): если
    # показаний меньше, "после цикла" читается уже восстановленное место и
    # эскалация не срабатывает - тест краснел именно так, а не по существу
    frees = iter([32.0] + [37.0] * 6 + [65.0] * 4)
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: next(frees))
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': (
        calls.append(name) or {"tier": name, "rc": 0, "seconds": 0.1,
                               "locked_skipped": 0, "tail": ""}))
    monkeypatch.setattr(dj, "_alert", lambda text: alerts.append(text))
    entry = dj.sweep(60.0, 80.0)
    assert "sidecars" not in dj.plan(32.0, 60.0, 80.0), "premise: mild at entry"
    assert calls[-1] == "sidecars", "the paid lever must be tried"
    assert entry["tiers"][-1].get("escalated") is True
    assert not alerts, "a human is woken only after every lever failed"


def test_sweep_alerts_when_the_floor_cannot_be_restored(monkeypatch, tmp_path):
    alerts = []
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 2.0)   # never recovers
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': {
        "tier": name, "rc": 0, "seconds": 0.1, "locked_skipped": 0, "tail": ""})
    monkeypatch.setattr(dj, "_alert", lambda text: alerts.append(text))
    entry = dj.sweep(FLOOR, TARGET)
    assert entry["verdict"] == "ПОЛ НЕ ВОССТАНОВЛЕН"
    assert alerts and "уборка" in alerts[0].lower()


def test_sweep_journals_every_run_including_the_no_op(monkeypatch, tmp_path):
    j = tmp_path / "j.jsonl"
    monkeypatch.setattr(dj, "JOURNAL", str(j))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 99.0)
    dj.sweep(FLOOR, TARGET)
    rows = [json.loads(x) for x in j.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["verdict"] == "уборка не нужна"
    assert rows[-1]["free_before"] == 99.0


def test_dry_run_never_stops_early_and_deletes_nothing(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 5.0)
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': (
        calls.append((name, dry)) or {"tier": name, "rc": 0, "seconds": 0.0,
                                      "locked_skipped": 0, "tail": ""}))
    monkeypatch.setattr(dj, "_alert", lambda text: None)
    dj.sweep(FLOOR, TARGET, dry=True)
    assert [c[0] for c in calls] == dj.plan(5.0, FLOOR, TARGET)
    assert all(c[1] is True for c in calls), "dry run must stay dry"


def test_journal_failure_does_not_stop_the_cleanup(monkeypatch, tmp_path):
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "nodir" / "x" / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 99.0)
    monkeypatch.setattr(os, "makedirs", lambda *a, **k: (_ for _ in ()).throw(
        OSError("disk full")))
    dj.sweep(FLOOR, TARGET)      # must not raise


# --- second volume: the farm (added 2026-08-11 after /data hit 150 of 158 GB)

def test_farm_is_a_managed_host():
    assert "farm" in dj.HOSTS and "local" in dj.HOSTS


def test_optuna_tier_is_local_only():
    """setka_optuna_* dirs live in the TEMP of the box that LAUNCHED the
    campaign - always this one. Asking the farm to sweep them is noise."""
    assert dj.plan(1.0, 30.0, 60.0, "farm").count("optuna-tmp") == 0
    assert "optuna-tmp" in dj.plan(1.0, 30.0, 60.0, "local")


def test_unreachable_farm_is_not_read_as_empty_or_full(monkeypatch, tmp_path):
    """NaN means "unknown": the janitor must neither sweep nor alert -
    connectivity is the fleet monitor's job, not the janitor's."""
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda host="local": float("nan"))
    alerts = []
    monkeypatch.setattr(dj, "_alert", lambda t: alerts.append(t))
    entry = dj.sweep(30.0, 60.0, host="farm")
    assert entry["verdict"] == "недоступен"
    assert not alerts
    assert dj.plan(float("nan"), 30.0, 60.0, "farm") == []


def test_tier_runs_remotely_on_the_farm(monkeypatch):
    seen = {}
    class R:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(dj.subprocess, "run",
                        lambda argv, **k: seen.update(argv=argv) or R())
    dj._run_tier("tmp", dry=True, target=60.0, host="farm")
    assert "--remote" in seen["argv"]
    dj._run_tier("tmp", dry=True, target=60.0, host="local")
    assert "--remote" not in seen["argv"]


def test_farm_floor_shortage_is_log_only(monkeypatch, tmp_path):
    """Operator, 2026-08-18 («прибей голосовой ворнинг про нехватку места
    на FARMNODE»). /data sat 1-2 GB under the 30 GB action boundary with every
    window human-pinned - the janitor had no lever left, and the voice
    repeated every 15 minutes carrying no possible action. The journal
    entry stays (an unauditable janitor is the older bug); a REAL fill-up
    still wakes a human via farmnode_watchdog at >= 90% used. The LOCAL voice
    is untouched - see test_sweep_alerts_when_the_floor_cannot_be_restored."""
    said = []
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda host="local": 2.0)
    monkeypatch.setattr(dj, "_run_tier",
                        lambda name, dry, target, host="local": {
                            "tier": name, "host": host, "rc": 0, "seconds": 0.0,
                            "locked_skipped": 0, "tail": ""})
    monkeypatch.setattr(dj, "_alert", lambda t: said.append(t))
    entry = dj.sweep(30.0, 60.0, host="farm")
    assert entry["verdict"] == "ПОЛ НЕ ВОССТАНОВЛЕН", "журнал остаётся честным"
    assert not said, "голос про ферму отключён по просьбе оператора"


# ---------------------------------------------------------------------------
# T-299 (15.09): том с карточками. Уборщик вёл ленту и ферму - ни один из этих
# томов не был тем, который кончался. Карточки, сор кампаний и рабочие деревья
# лежат на C: вместе с репозиторием и системой; там осталось 15.2 ГБ из 238.5
# при дисковом поле флота 15.0, а уборщик докладывал "уборка не нужна",
# потому что смотрел на D: с его 57 ГБ.

def test_cards_is_a_managed_volume():
    assert "cards" in dj.HOSTS
    assert dj.CARDS.endswith("run_catalog")


def test_card_volume_has_no_expensive_tier_even_when_desperate():
    """Сайдкары лежат на ленте, а карточки не удаляются никогда: придумать
    себе рычаг, которого нет, значит соврать вызывающему."""
    todo = dj.plan(free=1.0, floor=30.0, target=60.0, host="cards")
    assert todo and "sidecars" not in todo
    assert set(todo) <= {n for n, _a, _c in dj.CARD_TIERS}


def test_tape_tiers_are_not_offered_for_the_card_volume():
    """Ярус ленты на томе карточек не 'неуместен' - его там просто нет."""
    tape = {n for n, _a, _c in dj.TIERS}
    cards = {n for n, _a, _c in dj.CARD_TIERS}
    assert "studies" in cards and "studies" not in tape
    assert "covered" in tape and "covered" not in cards
    assert dj.tiers_for("cards") is dj.CARD_TIERS
    assert dj.tiers_for("local") is dj.TIERS


def test_healthy_card_volume_is_left_alone():
    assert dj.plan(free=100.0, floor=30.0, target=60.0, host="cards") == []


def test_card_families_group_by_symbol(tmp_path):
    """Кампания - это семейство: один профиль, одно окно, все ноги."""
    for sym in ("AUDCAD", "EURUSD"):
        d = tmp_path / ("T260_CENT_%s_M24" % sym)
        d.mkdir()
        (d / "d20240101.json").write_text("x" * 1000, encoding="utf-8")
        (d / "d20240108.json").write_text("x" * 1000, encoding="utf-8")
    solo = tmp_path / "XAU_PHASE1B"
    solo.mkdir()
    (solo / "a.json").write_text("y" * 10, encoding="utf-8")
    fams = dj.card_families(str(tmp_path))
    names = dict((k, (n, b)) for k, n, b, _m in fams)
    assert names["T260_CENT_<SYM>_M24"][0] == 4, fams
    assert names["T260_CENT_<SYM>_M24"][1] == 4000, fams
    assert names["XAU_PHASE1B"][0] == 1, fams
    assert fams[0][0] == "T260_CENT_<SYM>_M24", "самая дорогая идёт первой"


def test_card_report_names_the_reserve_in_campaigns():
    fams = [("T260_CENT_<SYM>_M24", 1332, int(2.0 * 2**30), 100.0)]
    lines = dj.card_report(free=10.0, fams=fams, floor=30.0)
    text = "\n".join(lines)
    assert "1332" in text
    assert "5.0 таких" in text, text


def test_card_report_shows_three_families_not_only_the_biggest():
    """Самая дорогая семья может быть древним свипом: запас, посчитанный по
    ней одной, отвечает не на тот вопрос (T-299)."""
    fams = [("V6_<SYM>_V2", 42574, int(3.1 * 2**30), 100.0),
            ("V9_<SYM>_CONS", 37762, int(2.8 * 2**30), 90.0),
            ("TAPE_TRANSFORMS", 32, int(2.3 * 2**30), 80.0),
            ("T260_ALFA_<SYM>_M24", 1110, int(0.2 * 2**30), 999.0),
            ("СТАРЬЁ", 1, 1, 1.0)]
    text = chr(10).join(dj.card_report(free=38.0, fams=fams, floor=30.0))
    assert "V6_<SYM>_V2" in text and "TAPE_TRANSFORMS" in text
    assert "СТАРЬЁ" not in text
    # САМАЯ СВЕЖАЯ обязана попасть в доклад, даже не входя в тройку крупных:
    # спрашивают про кампанию, которую гоняют сейчас, а не про древний свип
    assert "T260_ALFA_<SYM>_M24" in text, text
    assert "последняя" in text


def test_card_report_survives_an_empty_catalog():
    lines = dj.card_report(free=10.0, fams=[], floor=30.0)
    assert any("пуст" in ln for ln in lines)


# --- the alert is told once, again after the cooldown, or at once when it got worse (06.10.2026) --------------------------------------------------------------------------
# The cards volume sat under its floor for days; nothing the janitor can do about it; the same crit text went to assistant on every 15-minute run - 270 times in one week.

H = 3600.0


def test_a_shortage_is_told_at_first_and_not_on_the_next_runs():
    assert dj._alert_due("cards", 29.0, now=1000.0) is True
    assert dj._alert_due("cards", 29.0, now=1000.0 + 900) is False             # fifteen minutes later
    assert dj._alert_due("cards", 28.5, now=1000.0 + 1800) is False            # half a GB worse is not worse enough


def test_a_shortage_is_told_again_after_the_cooldown():
    dj._alert_due("cards", 29.0, now=0.0)
    assert dj._alert_due("cards", 29.0, now=dj.ALERT_COOLDOWN_H * H - 60) is False
    assert dj._alert_due("cards", 29.0, now=dj.ALERT_COOLDOWN_H * H + 60) is True


def test_a_shortage_that_got_worse_is_told_at_once():
    dj._alert_due("cards", 29.0, now=0.0)
    assert dj._alert_due("cards", 29.0 - dj.ALERT_WORSE_GB + 0.1, now=60.0) is False
    assert dj._alert_due("cards", 29.0 - dj.ALERT_WORSE_GB, now=120.0) is True       # exactly the step below the LAST telling


def test_the_comparison_is_with_the_last_telling_not_with_the_last_run():
    dj._alert_due("cards", 29.0, now=0.0)
    assert dj._alert_due("cards", 27.1, now=60.0) is False                          # 1.9 GB worse: not told
    assert dj._alert_due("cards", 27.0, now=120.0) is True                          # 2.0 GB worse than the telling, only 0.1 GB worse than the last run


def test_each_host_has_its_own_memory():
    assert dj._alert_due("cards", 29.0, now=0.0) is True
    assert dj._alert_due("local", 29.0, now=1.0) is True
    assert dj._alert_due("cards", 29.0, now=2.0) is False


def test_a_recovered_volume_forgets_so_the_next_shortage_is_new():
    dj._alert_due("cards", 29.0, now=0.0)
    dj._alert_clear("local")                                                        # a host that was never told: quiet
    assert dj._alert_due("cards", 29.0, now=60.0) is False                          # the other host's clearing changed nothing
    dj._alert_clear("cards")
    assert dj._alert_due("cards", 29.0, now=120.0) is True


def test_a_broken_memory_tells():
    for text in ("{broken", json.dumps({"cards": {"ts": "x", "free": "y"}}), "[1, 2]", json.dumps({"cards": {"free": 29.0}})):
        with open(dj.ALERT_STATE, "w", encoding="utf-8") as fh:
            fh.write(text)
        assert dj._alert_due("cards", 29.0, now=5.0) is True, text


def test_an_unwritable_memory_does_not_stop_the_alert(monkeypatch):
    def refuse(a, b):
        raise OSError("no")
    monkeypatch.setattr(os, "replace", refuse)
    assert dj._alert_due("cards", 29.0, now=0.0) is True


def _stuck_sweep(monkeypatch, tmp_path, host, alerts, free=29.0):
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: free)
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': {"tier": name, "rc": 0, "seconds": 0.0, "locked_skipped": 0, "tail": ""})
    monkeypatch.setattr(dj, "_alert", lambda text: alerts.append(text))
    return dj.sweep(FLOOR, TARGET, host=host)


@pytest.mark.parametrize("host", ["cards", "local"])
def test_runs_under_the_floor_tell_once(monkeypatch, tmp_path, host):
    alerts = []
    for _ in range(3):
        assert _stuck_sweep(monkeypatch, tmp_path, host, alerts)["verdict"] == "ПОЛ НЕ ВОССТАНОВЛЕН"
    assert len(alerts) == 1


def test_a_run_above_the_floor_makes_the_next_shortage_new(monkeypatch, tmp_path):
    alerts = []
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    assert len(alerts) == 1
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts, free=99.0)                 # recovered: 'уборка не нужна'
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    assert len(alerts) == 2


def test_a_cleanup_that_restores_the_floor_makes_the_next_shortage_new(monkeypatch, tmp_path):
    alerts = []
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    assert len(alerts) == 1
    seen = []

    def cleaned(*a, **k):
        seen.append(1)
        return 29.0 if len(seen) == 1 else 65.0                                    # short at entry, restored after the first tier
    monkeypatch.setattr(dj, "free_gb", cleaned)
    assert dj.sweep(FLOOR, TARGET, host="cards")["verdict"] == "ок"
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    assert len(alerts) == 2


def test_the_policy_constants_are_the_ones_the_operator_reads_about():
    """Six hours is the cooldown of the health sweep's alarm for the same volume; two GB is the step at which a shortage is 'worse'."""
    assert dj.ALERT_COOLDOWN_H == 6.0 and dj.ALERT_WORSE_GB == 2.0


def test_a_run_that_found_it_worse_tells_again(monkeypatch, tmp_path):
    alerts = []
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts, free=29.0)
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts, free=28.5)
    assert len(alerts) == 1
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts, free=26.9)
    assert len(alerts) == 2


def test_a_dry_look_above_the_floor_does_not_clear_the_memory(monkeypatch, tmp_path):
    alerts = []
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 99.0)
    dj.sweep(FLOOR, TARGET, dry=True, host="cards")
    _stuck_sweep(monkeypatch, tmp_path, "cards", alerts)
    assert len(alerts) == 1


def test_a_dry_run_under_the_floor_neither_tells_nor_remembers(monkeypatch, tmp_path):
    alerts = []
    monkeypatch.setattr(dj, "JOURNAL", str(tmp_path / "j.jsonl"))
    monkeypatch.setattr(dj, "free_gb", lambda *a, **k: 29.0)
    monkeypatch.setattr(dj, "_run_tier", lambda name, dry, target, host='local': {"tier": name, "rc": 0, "seconds": 0.0, "locked_skipped": 0, "tail": ""})
    monkeypatch.setattr(dj, "_alert", lambda text: alerts.append(text))
    dj.sweep(FLOOR, TARGET, dry=True, host="cards")
    assert alerts == [] and not os.path.exists(dj.ALERT_STATE)


def test_zip_debris_sweep_takes_only_old_folders_with_the_strict_name(tmp_path):
    """26.10.2026: 24 000 shell zip-extraction folders (<GUID>_<name>.zip.<hash>) filled %TEMP%\1 overnight. The sweep deletes ONLY a
    directory whose whole name matches, older than the age; a fresh one, a foreign folder and a plain file stay."""
    import time
    import uuid
    import disk_janitor as dj
    old = str(uuid.uuid4()) + "_pack-1.00.zip.abc"
    fresh = str(uuid.uuid4()) + "_pack-1.00.zip.def"
    for n in (old, fresh, "keep_me", "g_" + old):
        (tmp_path / n).mkdir()
        (tmp_path / n / "x.dll").write_text("x")
    (tmp_path / "plain.txt").write_text("x")
    t = time.time() - 5 * 3600
    for n in (old, "keep_me", "g_" + old):
        os.utime(tmp_path / n, (t, t))
    dry = dj.sweep_zip_debris(root=str(tmp_path), dry=True)
    assert dry["found"] == 1 and dry["deleted"] == 0 and (tmp_path / old).exists()
    res = dj.sweep_zip_debris(root=str(tmp_path))
    assert res["deleted"] == 1 and not (tmp_path / old).exists()
    assert (tmp_path / fresh).exists() and (tmp_path / "keep_me").exists() and (tmp_path / ("g_" + old)).exists() and (tmp_path / "plain.txt").exists()
    assert dj.sweep_zip_debris(root=str(tmp_path / "missing")) ["deleted"] == 0
