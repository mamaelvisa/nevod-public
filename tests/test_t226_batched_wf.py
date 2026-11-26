# -*- coding: utf-8 -*-
"""T-226 п.4: ноги ВСЕХ кампаний одной пачкой - хвост в одну ногу, а не в восемь.

ЧТО ЗАМЕРЕНО И ПОЧЕМУ ЭТО ЗАДАЧА. П.1 (LPT) и п.2 (замок плеча) уже стоят и
работают, а хвост остался: пересчёт 104 ног 06.09 занял 6.0 ч, и хвосты
КАМПАНИЙ (от последнего старта кампании до её конца) сложились в ~230 мин,
64% прогона - T40B_GBPJPY 108 мин всего при хвосте 100 (одна 18-месячная
IS-нога под дросселем), GBPCAD 37/31, EURGBP 21/21, NZDCAD 17/17,
EURCHF 11/11. Ферма при этом сидела на 3-8 воркерах при потолке 8.

Предсказание п.3 «хвост <= 15 мин» ПРОМАХНУЛОСЬ, и промах назвал причину:
LPT правильно ставит IS-ноги первыми, но при 8 ногах на 8 слотов ОЧЕРЕДИ НЕ
ОБРАЗУЕТСЯ ВОВСЕ, и хвост - это просто длина одной ноги. Порядок внутри
кампании тут бессилен; лечит НАЛОЖЕНИЕ КАМПАНИЙ, а мешал ему только цикл в
драйвере: у кампаний РАЗНЫЕ runs.json, поэтому общий писатель им не нужен.

ЧТО СТЕРЕЖЁТСЯ ЗДЕСЬ, и ничего из этого не видно в отчёте прогона:
  * пачка ОДНА - одна watch-сессия фермы на все кампании (а не по одной);
  * строка находит СВОЮ кампанию: ключ пачки несёт префикс, а runs.json -
    нет, идентичность строки остаётся (фолд, плечо, нога);
  * перекрёстного заражения нет: у каждой ноги в подаче СВОЙ __symbol__ и
    СВОЁ окно, иначе GBPJPY считался бы по тикам EURGBP - неверное число,
    а не падение;
  * LPT идёт ПОПЕРЁК кампаний: все IS-ноги обеих кампаний раньше любой OOS;
  * --sequential остаётся прежним путём - две сессии, как до п.4;
  * ключ пачки годен как ИМЯ ФАЙЛА (двоеточие на Windows открыло бы
    альтернативный поток NTFS и конфиг уехал бы в никуда молча).

ПОЧЕМУ ФЕЙКОВАЯ ФЕРМА. Настоящую трогать нельзя, и она ни на один из этих
вопросов не отвечает быстрее: «пачка одна» видно по числу Popen, порядок
подачи - по argv scp, маршрут строки - по файлам кампаний на диске. Ферма из
tests/test_dispatch_isolation.py даёт ту же геометрию за секунды; здесь она
доращена до НЕСКОЛЬКИХ сессий подряд, потому что ровно это и сравнивается.
"""
import json
import os
import queue
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t136_wf_exit_family as wf                              # noqa: E402
import t169_mts_ladder as t169                                # noqa: E402
from python_bridge import dispatch                            # noqa: E402
import test_dispatch_isolation as tdi                         # noqa: E402
from test_dispatch_isolation import _FakeFarm                 # noqa: E402

# T-087: стережёт подачу ночного прогона на ферму - прибор, а не арифметику.
pytestmark = pytest.mark.guard

#: две кампании РАЗНЫХ символов: перекрёстное заражение символом - главный
#: страх пачки, и без разных символов его нечем поймать
CAMPAIGNS = [("T58_AAA", "EURGBP"), ("T40B_BBB", "GBPJPY")]

#: окна нарочно разной длины: у T40B_BBB IS-нога 18 месяцев, у T58_AAA - 6.
#: LPT обязан поставить обе IS раньше любой OOS, а самую длинную - первой
WINDOWS = {
    "T58_AAA": {"fold0": (("2024-01-01", "2024-07-01"),
                          ("2024-07-01", "2024-10-01")),
                "fold1": (("2024-04-01", "2024-10-01"),
                          ("2024-10-01", "2025-01-01"))},
    "T40B_BBB": {"fold0": (("2022-06-01", "2023-12-01"),
                           ("2023-12-01", "2024-03-01")),
                 "fold1": (("2022-09-01", "2024-03-01"),
                           ("2024-03-01", "2024-06-01"))},
}

ARMS = ["base_il", "cbm2"]

CARD = {"lots_base_buy": 0.01, "lots_base_sell": 0.01,
        "max_lot_base_buy": 8.0, "max_lot_base_sell": 8.0}

#: адресат вида user@host:путь - то, чем отличается подача НА ферму от
#: забора результатов и от местной записи (на Windows у local-путей тоже есть
#: двоеточие, поэтому проверять надо форму, а не наличие ":")
_REMOTE_DEST = re.compile(r"^[^\\/:]+@[^\\/:]+:")

FARM_PAYLOAD = {
    "metrics": {"net_profit": 1200.0, "net_profit_liquidation": -900.0,
                "trades": 31, "equity_recovery_factor": 0.8},
    "cycles": [{"direction": 1, "levels": 3, "lifetime_hours": 2.0,
                "closed": True, "lot_seconds": 7200.0}],
}


# ---------------------------------------------------------------------------
# ферма, которая переживает НЕСКОЛЬКО watch-сессий подряд
# ---------------------------------------------------------------------------
class _SessionProc:
    """Одна watch-сессия. Умирает только ПОСЛЕ STOP - иначе диспетчер счёл бы
    её обрывом канала и ушёл в местный добор, то есть тест мерил бы не то.

    Очередь объявлений СВОЯ у каждой сессии, и это не украшение: поток-читатель
    первой сессии живёт ещё несколько десятых секунды после её конца, и на общей
    очереди он СЪЕДАЛ строки второй - вторая сессия висла навсегда, а тест
    выглядел то зелёным, то зависшим (поймано на четвёртом прогоне).
    """

    def __init__(self, farm, lines):
        self._farm = farm
        self.returncode = None
        self.stdout = farm.announce_lines(lines)

    def poll(self):
        if self._farm.stopped:
            self.returncode = 0
            return 0
        return None

    def kill(self):
        self.returncode = -9


class _BatchFarm(_FakeFarm):
    """Ферма для НЕСКОЛЬКИХ подач: считает сессии и помнит порядок подачи.

    Родитель держит одну заранее заготовленную сессию и один список строк,
    поэтому вторая подача у него читала бы пустой stdout и выглядела бы как
    мёртвый канал. Здесь на каждый Popen выдаётся своя сессия, а объявления
    рождаются в момент подачи - той же строкой, что печатает batch_runner.
    """

    def __init__(self):
        super().__init__()
        self.sessions = 0
        self.fed_keys: list[str] = []
        self.stopped = False
        self._lines: "queue.Queue[str]" = queue.Queue()

    def announce_lines(self, lines):
        """Строки ТОЛЬКО своей сессии: чужой читатель, доживающий свои
        полсекунды, обязан уйти, а не разбирать очередь следующей."""
        while True:
            try:
                yield lines.get(timeout=0.05)
            except queue.Empty:
                if self.stopped or self._lines is not lines:
                    return

    def Popen(self, cmd, **kw):        # noqa: N802 - зеркалит subprocess.Popen
        argv = [str(c) for c in cmd]
        with self.lock:
            self.sessions += 1
            self.stopped = False
            self._lines = queue.Queue()      # своя очередь на КАЖДУЮ сессию
            lines = self._lines
            self.popen_argv.append(argv)
            self.commands.append(" ".join(argv))
        return _SessionProc(self, lines)

    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        # подача на ферму: адресат удалённый. Узнаётся ПО ФОРМЕ user@host:,
        # а не по литералу: t136 строит RemoteSpec без host, то есть берёт
        # канонический fleet_policy.FARM_HOST, а местные пути на этой машине
        # тоже несут двоеточие (C:\...). LEASE не .json - поэтому не в счёт.
        if argv and argv[0] == "scp" and _REMOTE_DEST.match(argv[-1]):
            fed = [os.path.basename(a)[:-5] for a in argv[1:-1]
                   if a.endswith(".json")]
            with self.lock:
                self.fed_keys.extend(fed)
            for k in fed:
                self._lines.put(f"[batch] 1 ok {k}.json 12.3s\n")
        if any("STOP" in a for a in argv):
            self.stopped = True
        return super().run(cmd, **kw)


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    """Две кампании по два фолда - t136 читает всё от своего ROOT."""
    for campaign, symbol in CAMPAIGNS:
        camp = tmp_path / "run_catalog" / campaign
        folds = {}
        for fold, (is_win, oos_win) in WINDOWS[campaign].items():
            cat = camp / (fold + "_IS")
            cat.mkdir(parents=True)
            (cat / f"{symbol}_{fold}beef.json").write_text(
                json.dumps({"run_id": f"{fold}beef", "config": dict(CARD)}),
                encoding="utf-8")
            folds[fold] = {
                "phase": "done", "oos_rows": [{"x": 1}],
                "catalog": f"run_catalog/{campaign}/{fold}_IS",
                "is": list(is_win), "oos": list(oos_win),
                "is_top": [{"run_id": f"{fold}beef", "is_recf": 2.0}]}
        (camp / "wf_state.json").write_text(
            json.dumps({"folds": folds}), encoding="utf-8")
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    monkeypatch.setattr(wf, "CAMPAIGNS", list(CAMPAIGNS))
    return tmp_path


def _plan(tree) -> dict:
    """{кампания: (символ, задания)} - то, что драйвер отдаёт в подачу."""
    out = {}
    for campaign, symbol in CAMPAIGNS:
        jobs = wf.campaign_jobs(campaign, ARMS, None)
        assert len(jobs) == 8, (campaign, jobs)   # 2 фолда x 2 плеча x 2 ноги
        out[campaign] = (symbol, jobs)
    return out


def _farm(monkeypatch) -> _BatchFarm:
    farm = _BatchFarm()
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    monkeypatch.setattr(tdi, "PAYLOAD", FARM_PAYLOAD)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")
    return farm


def _rows(campaign: str) -> list:
    _d, state = wf.out_paths(campaign)
    return wf.read_rows(state)


def _feed_files(tag: str) -> list:
    import glob
    return sorted(glob.glob(os.path.join(
        wf.ROOT, "scratch", f"t136_{tag}", "*", "feed", "*.json")))


# ---------------------------------------------------------------------------
# ГЛАВНАЯ приёмка: одна пачка на все кампании
# ---------------------------------------------------------------------------
def test_every_campaign_rides_one_farm_session(tree, monkeypatch):
    """Одна watch-сессия на 16 ног двух кампаний - иначе хвост оплачен дважды.

    Число сессий и есть то, что мерилось 06.09: восемь кампаний = восемь
    подач = восемь хвостов, сумма ~230 мин при прогоне 6.0 ч.
    """
    farm = _farm(monkeypatch)
    wf.run_remote_multi(_plan(tree), 0, farm_workers=12, scratch_tag="batch")

    assert farm.sessions == 1, f"сессий {farm.sessions}, а пачка одна"
    assert len(farm.fed_keys) == 16, farm.fed_keys
    assert len(set(farm.fed_keys)) == 16, "ключи столкнулись между кампаниями"


def test_rows_land_in_their_own_campaign_without_the_prefix(tree, monkeypatch):
    """Маршрут строки - таблица, а не разбор имени.

    В runs.json кампании обязаны лечь ЕЁ восемь строк с ключами
    (фолд, плечо, нога) БЕЗ префикса кампании: иначе резюме (load_done) не
    узнало бы уже посчитанную ногу и заплатило бы за неё второй раз, а суд
    не нашёл бы плечо по имени.
    """
    farm = _farm(monkeypatch)
    wf.run_remote_multi(_plan(tree), 0, farm_workers=12, scratch_tag="batch")
    assert farm.sessions == 1

    want = {(f, a, l) for f in ("fold0", "fold1")
            for a in ARMS for l in ("is", "oos")}
    for campaign, _sym in CAMPAIGNS:
        rows = _rows(campaign)
        assert len(rows) == 8, (campaign, rows)
        assert all(r.get("error") is None for r in rows), rows
        assert {wf.row_key(r) for r in rows} == want, campaign
        for r in rows:
            assert wf.MULTI_SEP not in r["arm"], r
            assert not any(c in r["fold"] for c in (wf.MULTI_SEP, campaign)), r
            assert r["net_profit_liquidation"] == -900.0 and r["recf"] == 0.8
    # и резюме видит их своими: второй заход платить не за что
    for campaign, _sym in CAMPAIGNS:
        assert wf.campaign_jobs(campaign, ARMS, None) == []


def test_each_leg_carries_its_own_symbol_and_window(tree, monkeypatch):
    """Перекрёстного заражения нет: символ и окно едут В ЗАДАНИИ.

    Сессионные аргументы run_jobs - только фолбэк (dispatch.py:562-564,
    remote/batch_runner.py:220-226); если бы нога полагалась на них, GBPJPY
    считался бы по тикам EURGBP - неверное число, а не падение.
    """
    farm = _farm(monkeypatch)
    wf.run_remote_multi(_plan(tree), 0, farm_workers=12, scratch_tag="batch")

    seen = {}
    for p in _feed_files("batch"):
        key = os.path.basename(p)[:-5]
        camp, leg_key = wf.split_multi_key(key)
        sent = json.load(open(p, encoding="utf-8"))
        seen.setdefault(camp, set()).add(sent["__symbol__"])
        fold = leg_key.split("__")[0]
        leg = leg_key.rsplit("__", 1)[-1]
        want = WINDOWS[camp][fold][0 if leg == "is" else 1]
        assert (sent["__date_from__"], sent["__date_to__"]) == want, key
    assert seen == {"T58_AAA": {"EURGBP"}, "T40B_BBB": {"GBPJPY"}}, seen


def test_lpt_orders_the_batch_across_campaigns(tree, monkeypatch):
    """IS-ноги ОБЕИХ кампаний раньше любой OOS - в этом весь смысл пачки.

    Внутри одной кампании LPT уже работал (T-226 п.1) и всё равно не убирал
    хвост: 8 ног на 8 слотов очереди не образуют. Поперёк кампаний очередь
    есть, и самая длинная нога стартует, пока ферма пуста.
    """
    farm = _farm(monkeypatch)
    # ферма УЖЕ полна: слот один, поэтому порядок подачи виден целиком
    wf.run_remote_multi(_plan(tree), 0, farm_workers=1, scratch_tag="batch")

    legs = [k.rsplit("__", 1)[-1] for k in farm.fed_keys]
    assert legs[:8] == ["is"] * 8, farm.fed_keys
    assert legs[8:] == ["oos"] * 8, farm.fed_keys
    # обе кампании представлены в первой половине - подача не по кампаниям
    camps = {wf.split_multi_key(k)[0] for k in farm.fed_keys[:8]}
    assert camps == {"T58_AAA", "T40B_BBB"}, camps
    # самая длинная IS-нога (18 месяцев GBPJPY) уходит первой
    assert wf.split_multi_key(farm.fed_keys[0])[0] == "T40B_BBB", farm.fed_keys


def test_the_sequential_path_is_unchanged(tree, monkeypatch):
    """--sequential обязан остаться прежним: две кампании - две сессии.

    Иначе «пачка» была бы не выбором, а новой политикой для всех, и откатить
    её посреди ночи было бы нечем.
    """
    farm = _farm(monkeypatch)
    plan = _plan(tree)
    for campaign, (symbol, jobs) in plan.items():
        wf.run_remote(campaign, symbol, jobs, 0)

    assert farm.sessions == 2, f"сессий {farm.sessions}, ждали две"
    for campaign, _sym in CAMPAIGNS:
        assert len(_rows(campaign)) == 8, campaign
    # старый путь не пишет __symbol__ в задание - символ у него сессионный
    for campaign, _sym in CAMPAIGNS:
        for p in _feed_files(campaign):
            assert "__symbol__" not in json.load(open(p, encoding="utf-8"))


def test_a_batch_key_is_a_legal_filename(tree):
    """Ключ становится именем файла трижды (scratch, фид фермы, путь scp).

    Двоеточие на Windows - разделитель альтернативного потока NTFS: конфиг
    уехал бы в поток и молча не доехал. Разбор обязан быть обратим, иначе
    маршрут строки зависел бы от имени, а не от таблицы.
    """
    for campaign, _sym in CAMPAIGNS:
        for key in ("fold0__base_il__is", "fold5__mts43200@cap0__oos"):
            mk = wf.multi_key(campaign, key)
            assert re.fullmatch(r"[A-Za-z0-9_.@-]+", mk), mk
            assert wf.split_multi_key(mk) == (campaign, key)


# ---------------------------------------------------------------------------
# ВЫЗЫВАЮЩИЕ: подача без драйвера равна её отсутствию (CLAUDE.md)
# ---------------------------------------------------------------------------
class _Spy:
    def __init__(self):
        self.multi: list = []
        self.single: list = []

    def install(self, monkeypatch):
        monkeypatch.setattr(wf, "run_remote_multi",
                            lambda by_c, loc, **kw: self.multi.append(
                                (dict(by_c), loc, kw)))
        monkeypatch.setattr(wf, "run_remote",
                            lambda c, s, j, loc: self.single.append(c))
        return self


def test_the_ladder_driver_feeds_one_batch(tree, monkeypatch):
    """--wf-remote с двумя кампаниями: одна подача, ширина фермы 12."""
    spy = _Spy().install(monkeypatch)
    monkeypatch.setattr(t169, "wf_judge", lambda *a, **kw: 0)
    # base_folds приколот к фолдам base_il, а их на диске нет - считаем всё
    monkeypatch.setattr(wf, "base_folds", lambda c: None)

    assert t169.wf_run(14400, True, None) == 0
    assert spy.single == [], spy.single
    assert len(spy.multi) == 1, spy.multi
    by_camp, loc, kw = spy.multi[0]
    assert sorted(by_camp) == sorted(c for c, _s in CAMPAIGNS), by_camp
    assert kw["farm_workers"] == t169.WF_BATCH_WORKERS == 12, kw
    assert loc == t169.REBASE_LOCAL_WORKERS, loc
    assert sum(len(j) for _s, j in by_camp.values()) == 8, by_camp


def test_the_ladder_driver_still_has_the_old_path(tree, monkeypatch):
    """--sequential: две кампании - две подачи, местные слоты как раньше."""
    spy = _Spy().install(monkeypatch)
    monkeypatch.setattr(t169, "wf_judge", lambda *a, **kw: 0)
    monkeypatch.setattr(wf, "base_folds", lambda c: None)

    assert t169.wf_run(14400, True, None, batched=False) == 0
    assert spy.multi == [], spy.multi
    assert sorted(spy.single) == sorted(c for c, _s in CAMPAIGNS), spy.single


def test_the_rebase_driver_feeds_one_batch(tree, monkeypatch):
    """--wf-rebase: та же пачка, но ширина фермы остаётся 8 (память ноги)."""
    spy = _Spy().install(monkeypatch)
    monkeypatch.setattr(t169, "rebase_plan", lambda w, camp, sym, folds=None: [
        {"fold": "fold0", "champ": "fold0beef", "dead": ["sell"],
         "cfg": dict(CARD, max_lot_base_sell=0), "orig": dict(CARD),
         "is": WINDOWS[camp]["fold0"][0], "oos": WINDOWS[camp]["fold0"][1]}])

    assert t169.rebase_run(workers=t169.REBASE_WORKERS) == 0
    assert spy.single == [], spy.single
    assert len(spy.multi) == 1, spy.multi
    by_camp, loc, kw = spy.multi[0]
    assert kw["farm_workers"] == t169.REBASE_WORKERS == 8, kw
    assert sorted(by_camp) == sorted(c for c, _s in CAMPAIGNS), by_camp
    # 2 кампании x 1 фолд x 4 плеча x 2 ноги
    assert sum(len(j) for _s, j in by_camp.values()) == 16, by_camp


def test_one_campaign_stays_on_the_old_path(tree, monkeypatch):
    """Одна кампания - пачки быть не может: мини обязан остаться прежним."""
    spy = _Spy().install(monkeypatch)
    monkeypatch.setattr(t169, "wf_judge", lambda *a, **kw: 0)
    monkeypatch.setattr(wf, "base_folds", lambda c: None)

    assert t169.wf_run(14400, True, 2, campaigns=["T58_AAA"]) == 0
    assert spy.multi == [] and spy.single == ["T58_AAA"], (spy.multi, spy.single)


def test_the_ladder_driver_end_to_end_through_the_dispatcher(tree, monkeypatch):
    """Драйвер -> настоящая пачечная подача -> фейковая ферма -> runs.json.

    Шпион выше доказывает ПРОВОДКУ, а этот тест - что провод несёт ток: те же
    t169.wf_run и t136.run_remote_multi, тот же python_bridge.dispatch, и
    строки обеих кампаний ложатся на диск за одну watch-сессию. Ровно то, чего
    от мини-прогона требует правило «изменённый путь обязан выстрелить», но
    без фермы, которую трогать нельзя.
    """
    farm = _farm(monkeypatch)
    monkeypatch.setattr(t169, "wf_judge", lambda *a, **kw: 0)
    monkeypatch.setattr(wf, "base_folds", lambda c: None)
    # плечо дросселя вместо cbm2: у пачки должно быть ИМЯ ПЛЕЧА из wf_inject
    assert t169.wf_run(43200, True, 12, local_workers=0) == 0

    assert farm.sessions == 1, f"сессий {farm.sessions}, а пачка одна"
    for campaign, _sym in CAMPAIGNS:
        rows = _rows(campaign)
        assert {wf.row_key(r) for r in rows} == {
            (f, "mts43200", l) for f in ("fold0", "fold1")
            for l in ("is", "oos")}, campaign
        assert all(r.get("error") is None for r in rows), rows
    # и подача шла по цене поперёк кампаний: IS обеих кампаний первыми
    assert [k.rsplit("__", 1)[-1] for k in farm.fed_keys][:4] == ["is"] * 4


def test_both_drivers_expose_the_switch():
    """Флаг без вызывающего - не флаг: оба драйвера обязаны его разбирать."""
    for name in ("t136_wf_exit_family.py", "t169_mts_ladder.py"):
        src = open(os.path.join(ROOT, "scripts", name), encoding="utf-8").read()
        assert '"--sequential"' in src, name
        assert "run_remote_multi(" in src, name
    t = open(os.path.join(ROOT, "scripts", "t169_mts_ladder.py"),
             encoding="utf-8").read()
    assert '"--batched"' in t and "batched=batched" in t
