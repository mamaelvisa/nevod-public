# -*- coding: utf-8 -*-
"""T-352: КТО ИМЕННО СДВИНУЛ ПОРТФЕЛЬНЫЕ ВОРОТА - прогон дешёвого зонда по истории.

ЗАЧЕМ. Эталон портфельных ворот анкерован 17.07, и с тех пор числа разошлись:
net_profit 4569.1 против 5066.59, сделок 969 против 983. Приёмка T-352 п.1
требует назвать ЧИСЛОМ, какой коммит что сдвинул, и прямо запрещает пересдавать
эталон раньше: иначе неизвестная регрессия превратится в новую норму.

ПОЧЕМУ ЭТО СРОЧНО, А НЕ КОГДА-НИБУДЬ. Следующая правка ядра - непрерывное
начисление свопа в средства (T-346, прямой заказ оператора) - сдвинет те же
числа ЕЩЁ РАЗ. Пока июльский сдвиг не атрибутирован, любая новая правка делает
его неотличимым от себя, то есть УНИЧТОЖАЕТ УЛИКУ. Отсюда очередь: сперва
атрибуция, потом правка свопа.

КАК. Дешёвый различитель (scripts/t352_gate_probe.py, окно две недели вместо
пяти месяцев) прогоняется в отдельном git worktree на каждом коммите-кандидате.
Отпечаток сравнивается с соседним по истории: где он меняется, там и сдвиг.

ДВЕ ОСТОРОЖНОСТИ, ОБЕ ОПЛАЧЕНЫ:
* СТЫКОВ НЕ СОЗДАЁТСЯ НИ ОДНОГО. Лент в worktree нет; адрес кэша подменяется в
  ПАМЯТИ процесса, причём не только модульной переменной, но и значениями по
  умолчанию каждой функции модуля - _DEFAULT_CACHE_DIR вморожен в них в момент
  определения. Стык на настоящий tick_cache внутри worktree - ровно то, чем
  18.09 снесло 17 символов лент: git worktree remove --force идёт ПО СТЫКУ.
* СТАРЫЙ КОММИТ МОЖЕТ НЕ ИМЕТЬ НУЖНОГО API. Тогда шаг помечается "негоден", а не
  засчитывается как совпадение: молчаливое равенство отпечатков на упавшем
  прогоне увело бы поиск в другую сторону.

    python -X utf8 scripts/t352_attribute.py --plan
    python -X utf8 scripts/t352_attribute.py --run
    python -X utf8 scripts/t352_attribute.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ANCHOR = "c49bb1f8"          # коммит, которым эталон и был поставлен, 17.07
WORK = "C:/nw_t352_probe"    # вне дерева проекта: внутри .claude/worktrees его
                             # подметает уборщик обвязки
CACHE = os.path.join(ROOT, "tick_cache")
OUT = os.path.join(ROOT, "docs", "reports", "T352_attribution.json")

RUNNER = '''# -*- coding: utf-8 -*-
import os, sys, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
REAL = %(cache)r
from python_bridge import tick_cache as TC
OLD = TC._DEFAULT_CACHE_DIR
TC._DEFAULT_CACHE_DIR = REAL
for _n in dir(TC):
    _f = getattr(TC, _n)
    if not isinstance(_f, types.FunctionType):
        continue
    if _f.__defaults__:
        _nd = tuple(REAL if d == OLD else d for d in _f.__defaults__)
        if _nd != _f.__defaults__:
            _f.__defaults__ = _nd
    if _f.__kwdefaults__:
        for _k, _v in list(_f.__kwdefaults__.items()):
            if _v == OLD:
                _f.__kwdefaults__[_k] = REAL
import t352_gate_probe as P
r = P.probe(%(dfrom)r, %(dto)r)
print("ОТПЕЧАТОК: " + P.fingerprint(r))
print("СЕКУНД: %%s" %% r["seconds"])
'''


def commits() -> list:
    """Коммиты-кандидаты СТАРЫЕ СНАЧАЛА: якорь, затем всё, что трогало
    portfolio.py после него, затем HEAD."""
    from gitenv import clean_env                   # cloud audit of the self-tests (29.09, row 23): every git call below is scrubbed
    r = subprocess.run(["git", "log", "--reverse", "--format=%h|%ad|%s", "--date=short",
                        "%s..HEAD" % ANCHOR, "--", "python_bridge/engine/portfolio.py"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120, env=clean_env())
    out = [(ANCHOR, "2026-07-17", "ЯКОРЬ: эталон поставлен здесь")]
    for ln in (r.stdout or "").splitlines():
        if "|" in ln:
            sha, date, subj = ln.split("|", 2)
            out.append((sha, date, subj))
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", env=clean_env()).stdout.strip()
    if head and head not in [c[0] for c in out]:
        out.append((head, "сегодня", "HEAD"))
    return out


def run_at(sha: str, date_from: str, date_to: str, timeout: int = 2400) -> dict:
    """Один прогон зонда на одном коммите. Возвращает отпечаток или причину негодности."""
    wt = "%s_%s" % (WORK, sha)
    if os.path.isdir(wt):
        subprocess.run(["git", "worktree", "remove", "--force", wt], cwd=ROOT,
                       capture_output=True, text=True)
    r = subprocess.run(["git", "worktree", "add", "--detach", wt, sha], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", timeout=600)
    if r.returncode != 0:
        return {"sha": sha, "ok": False, "why": "worktree не создан: %s" % (r.stderr or "")[-200:]}
    try:
        shutil.copy(os.path.join(ROOT, "scripts", "t352_gate_probe.py"),
                    os.path.join(wt, "scripts", "t352_gate_probe.py"))
        runner = os.path.join(wt, "scripts", "_t352_runner.py")
        io.open(runner, "w", encoding="utf-8", newline="\n").write(
            RUNNER % {"cache": CACHE, "dfrom": date_from, "dto": date_to})
        try:
            p = subprocess.run([sys.executable, "-X", "utf8", runner], cwd=wt,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            # ШАГ НЕГОДЕН - А НЕ ЦИКЛ МЁРТВ. Дважды 20.09 таймаут на коммите
            # f69f3a57 ронял всю атрибуцию: TimeoutExpired не ловился нигде,
            # и уцелевало только уже записанное в json. Причина медленности
            # там установлена (core-digger, 20.09): f69f3a57 переносит
            # _accrued_open_costs в ПОТИКОВЫЙ гард-блок, а конверсионная нога
            # GBPJPY сбрасывает мемо накопленных издержек на каждом тике, и
            # цена тика становится суммой возрастов ордеров в ночах. В
            # нынешнем master это починено (e7d45818, 3.01x), то есть ферма
            # за это сегодня не платит - а вот исторический зонд платит.
            return {"sha": sha, "ok": False, "timeout": True,
                    "why": "таймаут %d с - шаг негоден, отпечатка нет" % timeout}
        m = re.search(r"ОТПЕЧАТОК: (.+)", p.stdout or "")
        if not m:
            tail = ((p.stderr or "") + (p.stdout or ""))[-400:]
            return {"sha": sha, "ok": False, "why": "прогон не дал отпечатка: %s" % tail}
        s = re.search(r"СЕКУНД: ([\d.]+)", p.stdout or "")
        return {"sha": sha, "ok": True, "fp": m.group(1).strip(),
                "seconds": float(s.group(1)) if s else None}
    finally:
        # СНАЧАЛА проверка на стыки, и только потом удаление: именно этот
        # порядок и есть урок 18.09
        try:
            import worktree_junction_guard as G
            mines = G.mines_in(wt)
        except Exception:
            mines = ()
        if mines:
            # НЕ return: возврат из finally СТИРАЕТ возвращаемое значение
            # функции, и годный отпечаток молча превращался в None
            # (найдено 20.09 чтением, а не прогоном).
            print("[t352] ОТКАЗ УДАЛЯТЬ %s: внутри %d стыков наружу"
                  % (wt, len(mines)))
        else:
            subprocess.run(["git", "worktree", "remove", "--force", wt], cwd=ROOT,
                           capture_output=True, text=True)


#: путь вычисления шире, чем engine: вход (config, policy) двигает числа так же
WATCHED = ("python_bridge",)


def gap_commits(prev_sha: str, sha: str) -> int:
    """Сколько коммитов тронуло наблюдаемый путь СТРОГО между двумя шагами.

    Это и есть размер подозреваемой области. Прибор берёт кандидатов только по
    portfolio.py, а worktree разворачивает ВЕСЬ репозиторий - значит на шаге
    накапливается всё, что приземлилось с прошлого шага, и приписывать сдвиг
    самому коммиту НЕЛЬЗЯ. Найдено 20.09: коммит concов строк bc03ffb6 не нёс
    ни байта смысла (514 чисто концестрочных правок, 0 содержательных, тот же
    core_sha256), а прибор записал на него +25.29.
    """
    if not prev_sha or not sha:
        return -1
    try:
        from gitenv import clean_env
        r = subprocess.run(["git", "rev-list", "--count",
                            "%s..%s" % (prev_sha, sha), "--"] + list(WATCHED),
                           cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", timeout=60, env=clean_env())
        if r.returncode != 0:
            return -1
        return int((r.stdout or "0").strip() or 0)
    except Exception:                                           # noqa: BLE001
        return -1


def render(rows: list) -> str:
    L = ["КТО СДВИНУЛ ПОРТФЕЛЬНЫЕ ВОРОТА: ОТПЕЧАТОК ПО ИСТОРИИ", "",
         "Дешёвый различитель (окно две недели) на каждом коммите, трогавшем",
         "portfolio.py после якоря 17.07. Меняется отпечаток - сдвиг лежит",
         "ГДЕ-ТО В ПРОМЕЖУТКЕ до предыдущего годного шага, а не в этом коммите.", ""]
    prev = None
    prev_sha = None
    for r in rows:
        mark = ""
        if not r.get("ok"):
            mark = "  НЕГОДЕН: %s" % r.get("why", "")[:90]
        elif prev is not None and r["fp"] != prev:
            n = gap_commits(prev_sha or "", r.get("sha") or "")
            mark = ("  <== ОТПЕЧАТОК СМЕНИЛСЯ В ПРОМЕЖУТКЕ %s..%s, коммитов в нём %s"
                    % ((prev_sha or "?")[:8], (r.get("sha") or "?")[:8],
                       n if n >= 0 else "?"))
        L.append("%-10s %-11s %s%s" % (r["sha"], r.get("date", ""), r.get("subject", "")[:60], mark))
        if r.get("ok"):
            L.append("           %s" % r["fp"])
            prev = r["fp"]
            prev_sha = r.get("sha")
    L += ["", "-" * 70,
          "ЧИТАТЬ ТАК. Строка с пометкой - первый коммит, на котором числа стали",
          "другими. Если таких строк несколько, сдвигов было несколько, и каждый",
          "надо объяснять отдельно.",
          "",
          "ЧИТАТЬ ОТМЕТКУ ПРАВИЛЬНО, И ЭТО ОПЛАЧЕНО 20.09. Отметка означает, что",
          "отпечаток сменился ГДЕ-ТО В ПРОМЕЖУТКЕ между предыдущим шагом и этим,",
          "а НЕ то, что его сменил названный коммит. Кандидатов прибор берёт",
          "только по portfolio.py, а worktree разворачивает ВЕСЬ репозиторий -",
          "значит на шаге накапливается всё, что приземлилось с прошлого шага.",
          "В скобках у отметки стоит, сколько коммитов тронуло python_bridge",
          "внутри промежутка: это размер подозреваемой области, и пока он",
          "больше единицы, виновник НЕ НАЗВАН. 20.09 на этом попались два",
          "коммита: bc03ffb6 (концы строк, 514 чисто концестрочных правок и",
          "0 содержательных, тот же core_sha256) и 68573862 (чистая подстановка",
          "выражения, побитово те же целые) - оба невиновны, а обвинение им",
          "выписал этот прибор.",
          "",
          "ГРАНИЦА: окно две недели, а не пять месяцев. Коммит, чей эффект не",
          "проявляется в первых двух неделях 2025 года, этим прибором НЕ ВИДЕН -",
          "молчание тут не доказательство совпадения. Поле поиска ограничено",
          "коммитами, трогавшими portfolio.py: сдвиг мог прийти и из другого файла",
          "движка, и тогда поле надо расширять до python_bridge/engine (74 коммита)."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    # 1. запускатель обязан разбираться питоном
    try:
        compile(RUNNER % {"cache": "C:/x", "dfrom": "2025-01-01", "dto": "2025-01-15"},
                "<runner>", "exec")
    except SyntaxError as e:
        bad.append("запускатель не разбирается: %s" % e)
    # 2. он обязан чинить ЗНАЧЕНИЯ ПО УМОЛЧАНИЮ, а не только модульную переменную:
    #    подмены одной переменной не хватило, и это уже проверено на якоре
    if "__defaults__" not in RUNNER or "__kwdefaults__" not in RUNNER:
        bad.append("запускатель не переписывает значения по умолчанию - кэш не найдётся")
    # 3. он НЕ ДОЛЖЕН создавать стыков: ни одного mklink и ни одного symlink
    if "mklink" in RUNNER or "symlink" in RUNNER:
        bad.append("запускатель создаёт стык внутри worktree - запрещено уроком 18.09")
    # 4. негодный шаг НЕ должен читаться как совпадение
    rows = [{"sha": "a", "ok": True, "fp": "X"},
            {"sha": "b", "ok": False, "why": "упал"},
            {"sha": "c", "ok": True, "fp": "Y"}]
    txt = render(rows)
    if "НЕГОДЕН" not in txt:
        bad.append("негодный шаг не назван негодным")
    if "ОТПЕЧАТОК СМЕНИЛСЯ" not in txt:
        bad.append("смена отпечатка не отмечена")
    # 5а. ТАЙМАУТ ОДНОГО ШАГА НЕ ДОЛЖЕН РОНЯТЬ ЦИКЛ. Проверяется подсунутой
    #     поломкой: запускатель, который спит дольше таймаута, обязан вернуть
    #     негодный шаг, а не выбросить TimeoutExpired наружу.
    import tempfile
    _real = subprocess.run
    import tempfile
    _work0 = globals()["WORK"]
    globals()["WORK"] = os.path.join(tempfile.mkdtemp(prefix="t352_selftest_"), "wt")    # the probe's worktree lives in a temp dir

    def _slow(cmd, **kw):
        c = [str(x) for x in cmd]
        if c[:2] == ["git", "worktree"]:
            # NEVER a real worktree of the real repository from a self-test (cloud audit of the self-tests, 29.09, finding 2:
            # `git worktree add --detach C:/nw_t352_probe_HEAD HEAD` was registered in the real .git/worktrees, and under a
            # hook's GIT_INDEX_FILE it clobbered that index). The layout run_at needs is made in the temp dir.
            if c[2] == "add":
                os.makedirs(os.path.join(c[-2], "scripts"), exist_ok=True)
            elif c[2] == "remove":
                shutil.rmtree(c[-1], ignore_errors=True)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if kw.get("timeout") and any(x.endswith("_t352_runner.py") for x in c):
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        return _real(cmd, **kw)

    subprocess.run = _slow
    try:
        got = run_at("HEAD", "2025-01-01", "2025-01-03", timeout=1)
    except subprocess.TimeoutExpired:
        got = None
        bad.append("таймаут шага выброшен наружу - он уронит весь цикл")
    finally:
        subprocess.run = _real
        globals()["WORK"] = _work0
    if got is not None:
        if got.get("ok") is not False or "таймаут" not in (got.get("why") or ""):
            bad.append("таймаут шага не назван таймаутом: %r" % (got,))
        if "НЕГОДЕН" not in render([got]):
            bad.append("шаг, павший по таймауту, не помечен негодным в отчёте")

    # 4а. ОТМЕТКА НАЗЫВАЕТ ПРОМЕЖУТОК, А НЕ КОММИТ. Оплачено 20.09: прибор
    #     записал сдвиг на коммит концов строк, который не нёс ни байта смысла,
    #     и на чистую подстановку выражения. Оба невиновны; виновник лежал
    #     между шагами, и формулировка обязана это говорить.
    # смотреть НА САМУ ОТМЕТКУ, а не на весь текст: проза в шапке тоже содержит
    # слово "промежуток", и первая редакция этой проверки прошла по ложной
    # причине - поймано подсунутой поломкой 20.09
    marks = [l for l in txt.split(chr(10)) if "<==" in l]
    if not marks:
        bad.append("в отчёте нет ни одной отметки смены - проверять нечего")
    for m in marks:
        if "В ПРОМЕЖУТКЕ" not in m:
            bad.append("отметка не называет промежуток: %r" % m[-60:])
        if "коммитов в нём" not in m:
            bad.append("отметка не называет размер подозреваемой области: %r" % m[-60:])

    # 5. первый годный шаг НЕ помечается сменой: сравнивать не с чем
    first = render([{"sha": "a", "ok": True, "fp": "X"}])
    if "ОТПЕЧАТОК СМЕНИЛСЯ" in first:
        bad.append("первый шаг помечен сменой, хотя сравнивать не с чем")
    if bad:
        print("САМОПРОВЕРКА t352_attribute: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t352_attribute: OK (запускатель разбирается, чинит умолчания, "
          "стыков не делает, негодный шаг не путается с совпадением)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--from", dest="date_from", default="2025-01-01")
    ap.add_argument("--to", dest="date_to", default="2025-01-15")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--step-timeout", type=int, default=2400,
                    help="потолок на один шаг, с (по умолчанию 2400)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    cs = commits()
    if a.plan or not a.run:
        print("шагов %d, каждый около 11-20 минут одного ядра:" % len(cs))
        for sha, date, subj in cs:
            print("  %-10s %-11s %s" % (sha, date, subj[:70]))
        return 0
    rows = []
    for i, (sha, date, subj) in enumerate(cs, 1):
        print("[t352] %d/%d %s %s" % (i, len(cs), sha, subj[:60]), flush=True)
        r = run_at(sha, a.date_from, a.date_to,
                   timeout=a.step_timeout) or {"sha": sha, "ok": False,
                                                    "why": "прогон не вернул результата"}
        r["date"], r["subject"] = date, subj
        rows.append(r)
        print("       %s" % (r.get("fp") or r.get("why", ""))[:120], flush=True)
        io.open(OUT, "w", encoding="utf-8").write(
            json.dumps(rows, ensure_ascii=False, indent=1))
    txt = render(rows)
    io.open(os.path.join(ROOT, "docs", "reports", "T352_attribution.txt"),
            "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
