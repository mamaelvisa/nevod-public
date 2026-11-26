# -*- coding: utf-8 -*-
"""Сторож СВЕЖЕЙ правки пула: цена слота из замеров семьи и живой бюджет (T-293).

ЗАЧЕМ ИМЕННО ЭТОТ СТОРОЖ (15.09.2026, по требованию оператора "повесь на свежий код
внимательный монитор"). Цену слота в этом проекте назначали четырежды, и ТРИ попытки её
опустить кончились обменом и параличом фермы: 4 200 МБ дали 40 воркеров и своп; 6 000
дали 28 воркеров при слайсе 141 ГБ на потолке 130, давление 91%, воркеры ползали в
реклейме вместо счёта; отдельно предел, посчитанный по приватной памяти, а проверяемый
ядром по RSS, придушил воркера до 2% процессора - 1 004 762 придушивания. Четвёртая
попытка идёт сейчас, и отличается она тем, что цена берётся из ЗАМЕРОВ семьи, а не из
круглого числа. Это не повод верить ей на слово.

ЧТО СТОРОЖ СТЕРЕЖЁТ - отобрано враждебным разбором самой правки (39 кандидатов, 12
оставлены тремя судьями). Каждая величина ИЗМЕРИМА и имеет запас времени до беды:
  своп и обмен страниц    - признак всех трёх прежних провалов, от формул не зависит;
  воркеры вне слайса      - разом выключены кап, потолок группы и живой бюджет;
  придушивания            - и на группе, и на отдельных воркерах;
  отказы "живая память"   - единственный признак с честным упреждением: печатается за
                            минуты до свопа и уже пишется в журнал, надо лишь считать;
  цена рождения ниже пола - у семенной цены не было MIN_SLOT_MB (починено, но стережём);
  залп рождений           - рождение стоит втрое дороже зрелого воркера;
  карточки с ошибкой      - задание считается сделанным, таблица выходит короче и целой
                            на вид: это порча счёта, а не падение.

ГОЛОС БЕЗ ВОЗМОЖНОГО ДЕЙСТВИЯ ЗАПРЕЩЁН. Тревога - то, ради чего будят; запись - то, что
читают утром. Ферма, которая не отвечает, это НЕ "всё хорошо": три молчания подряд -
тревога о слепоте самого сторожа.

    python -X utf8 scripts/pool_watch.py --once
    python -X utf8 scripts/pool_watch.py --loop 300
    python -X utf8 scripts/pool_watch.py --self-test
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
REMOTE = "worker@192.0.2.40"
KEY = os.path.expanduser("~/.ssh/remote_ed25519")
#: ПУТЬ РОДНОЙ, А НЕ POSIX-ФОРМЫ (15.09, сторож сам назвал причину своей слепоты).
#: Здесь стояло "/c/Users/.../known_hosts": такую форму понимает ssh из MSYS, которым
#: пользуется сессия, и НЕ понимает родной windows-ssh, который достаётся отцепленному
#: процессу - у него другой PATH. Отсюда "Host key verification failed", пять опросов
#: молчания и мой же вывод "дело не в пути", сделанный проверкой не тем инструментом.
KNOWN = os.path.join(os.path.expanduser("~"), ".ssh", "known_hosts")
STATE = os.path.join(ROOT, "docs", "reports", "pool_watch_state.json")
LOG = os.path.join(ROOT, "logs", "pool_watch.log")

#: нижний предел цены слота - тот же, что в самом пуле; ниже него допуск делит почти
#: на ноль. Импортируется, а не переписывается: размноженный литерал расходится молча.
try:
    from python_bridge.remote.farm_pool import MIN_SLOT_MB
except Exception:                                            # noqa: BLE001
    MIN_SLOT_MB = 900.0

#: опрос фермы ОДНИМ ssh. Не двенадцатью: 571 ssh в минуту уже клали машину оператора.
_SERVE = "[f]arm_pool --serv" + "e"
PROBE = "\n".join([
    "U=$(id -u)",
    "B=/sys/fs/cgroup/user.slice/user-$U.slice/user@$U.service/nevod.slice/nevod-workers.slice",
    "P=/home/worker/setka/scratch/farm_pool",
    'echo "T=$(date +%s)"',
    'echo "WORKERS=$(pgrep -c -f \'[r]emote_worker\' || echo 0)"',
    'echo "SERVER=$(ps -eo args | grep -c \'' + _SERVE + '\')"',
    'echo "SCOPES=$(ls -d $B/*.scope 2>/dev/null | wc -l)"',
    'echo "CUR=$(cat $B/memory.current 2>/dev/null || echo 0)"',
    'echo "HIGH=$(cat $B/memory.high 2>/dev/null || echo absent)"',
    'echo "ANON=$(awk \'/^anon /{print $2}\' $B/memory.stat 2>/dev/null || echo 0)"',
    'echo "HIGHEV=$(awk \'/^high /{print $2}\' $B/memory.events 2>/dev/null || echo 0)"',
    'echo "THROTTLE=$(t=0; for d in $B/*.scope; do h=$(cat $d/memory.high 2>/dev/null); '
    'c=$(cat $d/memory.current 2>/dev/null); case "$h" in \'\'|max) continue;; esac; '
    '[ "$c" -ge $((h*9/10)) ] && t=$((t+1)); done; echo $t)"',
    'echo "PSWPOUT=$(awk \'/^pswpout/{print $2}\' /proc/vmstat)"',
    'echo "SWAPUSED=$(free -m | awk \'NR==3{print $3}\')"',
    'echo "AVAILKB=$(awk \'/^MemAvailable/{print $2}\' /proc/meminfo)"',
    'echo "PSI=$(awk \'/^some/{sub(/avg10=/,\"\"); print $2}\' $B/memory.pressure)"',
    'echo "HBAGE=$( [ -f $P/HEARTBEAT ] && echo $(( $(date +%s) - $(stat -c %Y $P/HEARTBEAT) )) || echo -1 )"',
    'echo "--- LOG"',
    "tail -n 600 /home/worker/setka/logs/farm_pool.log",
    'echo "--- ERRCARDS"',
    # ONLY the last 24 hours (28.09, T-446): the count used to cover every result file ever left
    # in the *_out dirs, so 1128 OOM kills of 26.09 (T-464 attempts, re-run later under other
    # names) kept the alarm red forever while the night of 28.09 had 0 errors in 79 results -
    # a voice that calls for no action.
    "find $P -path '*_out/*.result.json' -mmin -1440 -exec grep -l '\"error\"' {} + 2>/dev/null | wc -l",
])


#: последняя причина слепоты. Сторож, который говорит "не вижу" и не говорит ПОЧЕМУ,
#: заставляет человека выяснять это заново - а выясняется оно за одну строку stderr.
LAST_ERROR = [""]


def ask(runner=None) -> str:
    """Снимок фермы. Пустая строка означает 'спросить не удалось', а не 'всё нули'.

    ПРИЧИНА НЕУДАЧИ СОХРАНЯЕТСЯ (15.09): первая редакция глотала stderr и код возврата,
    и отцепленный сторож пять опросов подряд докладывал СЛЕПОТУ, не называя причины,
    пока та же команда из сессии отвечала исправно. Разница была в окружении, и увидеть
    её можно было ровно в проглоченной строке."""
    if runner:
        return runner(PROBE)
    cmd = ["ssh", "-o", "UserKnownHostsFile=" + KNOWN, "-o", "BatchMode=yes",
           "-o", "ConnectTimeout=20", "-i", KEY, REMOTE, PROBE]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                           timeout=120)
        if not (r.stdout or "").strip():
            LAST_ERROR[0] = ("код %s, stderr: %s | ключ %s (есть: %s), known_hosts %s "
                             "(есть: %s)"
                             % (r.returncode, (r.stderr or "").strip()[:160] or "пусто",
                                KEY, os.path.exists(KEY), KNOWN, os.path.exists(KNOWN)))
        return r.stdout or ""
    except (OSError, subprocess.SubprocessError) as e:
        LAST_ERROR[0] = "%s: %s" % (type(e).__name__, str(e)[:160])
        return ""


def parse(text: str) -> dict:
    """Чистая: снимок -> величины. Пустой ответ даёт {} - это НЕ нули."""
    if not text or "T=" not in text:
        return {}
    head, _, rest = text.partition("--- LOG")
    log, _, errs = rest.partition("--- ERRCARDS")
    raw = {}
    for ln in head.splitlines():
        k, _, v = ln.strip().partition("=")
        if k:
            raw[k] = v.strip()

    def num(k, d=0.0):
        try:
            return float(raw.get(k, d))
        except ValueError:
            return d

    st = {"ts": num("T"), "workers": int(num("WORKERS")), "server": int(num("SERVER")),
          "scopes": int(num("SCOPES")), "cur_mb": num("CUR") / 2**20,
          "anon_mb": num("ANON") / 2**20, "highev": num("HIGHEV"),
          "throttled": int(num("THROTTLE")), "pswpout": num("PSWPOUT"),
          "swap_mb": num("SWAPUSED"), "avail_mb": num("AVAILKB") / 1024.0,
          "psi": num("PSI"), "hb_age": num("HBAGE", -1)}
    st["high_mb"] = (float("inf") if raw.get("HIGH") in ("absent", "max", "")
                     else num("HIGH") / 2**20)
    try:
        st["err_cards"] = int((errs or "0").strip().split()[0])
    except (ValueError, IndexError):
        st["err_cards"] = 0
    st["births"] = [float(m) for m in re.findall(r"цена слота (\d+) МБ по семье", log)]
    st["declared_births"] = len(re.findall(r"цена слота \d+ МБ объявленная", log))
    st["kills"] = len(re.findall(r"\(кил #\d+\)", log))
    # ШАБЛОН ОТКАЗА ВЗЯТ ИЗ САМОГО ПУЛА, А НЕ ИЗ ПАМЯТИ О НЁМ (поправлено 15.09 живым
    # случаем). Здесь стояла только строка "живая память (доступно", а пул при
    # закрытии допуска пишет "ДАВЛЕНИЕ ПАМЯТИ ... - новых не пускаю" - и сторож молча
    # считал ноль, пока ферма стояла с пятнадцатью заданиями в очереди при ста
    # пятидесяти свободных гигабайтах. Несуществующий шаблон не падает, он врёт нулём.
    st["live_refusals"] = len(re.findall(r"живая память \(доступно", log))
    st["psi_refusals"] = len(re.findall(r"ДАВЛЕНИЕ ПАМЯТИ .* не пускаю", log))
    st["budget_refusals"] = len(re.findall(r"бюджет памяти \(нужно", log))
    st["admits"] = re.findall(r"^(\d\d:\d\d:\d\d) ДОПУСК:", log, re.M)
    st["last_admit"] = st["admits"][-1] if st["admits"] else ""
    return st


def burst_after(admits, since: str) -> int:
    """Плотность рождений СРЕДИ НОВЫХ строк, а не по всему хвосту журнала.

    ПОЧЕМУ НЕ ПО ВСЕМУ ХВОСТУ (найдено первым же живым опросом 15.09): сторож взял
    600 строк журнала, нашёл в них залп ЗАКОНЧИВШЕЙСЯ кампании и объявил тревогу о
    том, чего сейчас нет. Это тот же класс, что накопленный memory.events, прочитанный
    как текущий: история, выданная за настоящее. Считаем только строки ПОЗЖЕ той, что
    видели в прошлый раз.
    ГРАНИЦА, НАЗВАННАЯ ПРЯМО: сравнение строковое по HH:MM:SS, поэтому через полночь
    окно обнуляется и один опрос считает залп заново. Цена ошибки - одна лишняя
    тревога в сутки, и это дешевле пропущенного залпа."""
    fresh = [t for t in admits if not since or t > since]
    best = 0
    for i, t in enumerate(fresh):
        best = max(best, sum(1 for x in fresh[max(0, i - 8):i + 1] if x == t))
    return best


def judge(st: dict, prev=None, misses: int = 0) -> list:
    """[(класс, текст)] - чистая, поэтому проверяется без фермы.

    Классы: ТРЕВОГА (будить), ЗАПИСЬ (утренний отчёт), СЛЕПОТА (сторож не видит)."""
    out = []
    if not st:
        if misses >= 3:
            out.append(("СЛЕПОТА", "ферма не отвечает %d опроса подряд - это НЕ 'всё "
                        "хорошо', сторож слеп. ПРИЧИНА: %s"
                        % (misses, LAST_ERROR[0] or "не сохранена")))
        return out
    p = prev or {}
    # СВОП СУДИТСЯ ПО ПРИРОСТУ, А НЕ ПО ОСТАТКУ (поправлено первым же живым опросом
    # 15.09). Занятый своп может быть следом ЗАКОНЧИВШЕЙСЯ кампании: страницы, однажды
    # вытесненные, назад сами не возвращаются. Тревога - это когда в обмен уходят НОВЫЕ
    # страницы; остаток - запись. Сторож, кричащий на остаток, учит себя глушить.
    dsw = st["pswpout"] - p.get("pswpout", st["pswpout"]) if p else 0.0
    if dsw > 0:
        out.append(("ТРЕВОГА", "страницы уходят в обмен ПРЯМО СЕЙЧАС: pswpout +%.0f за "
                    "опрос, своп занят %.0f МБ - так кончались все три прежние попытки "
                    "цены слота" % (dsw, st["swap_mb"])))
    elif st["swap_mb"] > 0:
        out.append(("ЗАПИСЬ", "своп занят %.0f МБ, но НЕ растёт - след прошлой нагрузки, "
                    "а не текущая беда" % st["swap_mb"]))
    if st["server"] < 1:
        out.append(("ТРЕВОГА", "сервера очереди НЕТ - ферма не примет ни одного задания"))
    if 0 <= st["hb_age"] and st["hb_age"] > 90:
        out.append(("ТРЕВОГА", "пульс пула молчит %.0f с при пороге 90" % st["hb_age"]))
    if st["workers"] > 0 and st["scopes"] < st["workers"]:
        out.append(("ТРЕВОГА", "воркеров %d, а групп cgroup %d - кто-то считает ВНЕ "
                    "слайса: разом выключены кап, потолок группы и живой бюджет"
                    % (st["workers"], st["scopes"])))
    if st["throttled"] >= 1 and p.get("throttled", 0) >= 1:
        out.append(("ТРЕВОГА", "придушенных воркеров %d два опроса подряд - работа "
                    "превращается в реклейм" % st["throttled"]))
    if p and st["highev"] - p.get("highev", st["highev"]) > 1000:
        out.append(("ТРЕВОГА", "придушиваний группы +%.0f за опрос"
                    % (st["highev"] - p["highev"])))
    if st["high_mb"] == float("inf"):
        out.append(("ТРЕВОГА", "memory.high группы не прочитан - потолка нет, и живой "
                    "бюджет считается вслепую"))
    elif st["high_mb"] > 0 and st["cur_mb"] > 0.95 * st["high_mb"]:
        out.append(("ТРЕВОГА", "группа заняла %.0f%% потолка (%.0f из %.0f ГБ)"
                    % (100 * st["cur_mb"] / st["high_mb"], st["cur_mb"] / 1024.0,
                       st["high_mb"] / 1024.0)))
    if st["avail_mb"] < 8192:
        out.append(("ТРЕВОГА", "доступной памяти %.1f ГБ - до свопа минуты"
                    % (st["avail_mb"] / 1024.0)))
    if st.get("psi") and st["psi"] > 5.0:
        out.append(("ТРЕВОГА", "давление памяти %.1f%% при пороге пула 2.0%% - допуск "
                    "закрыт, и свободные гигабайты этого не отменяют" % st["psi"]))
    if st.get("psi_refusals", 0) > 0:
        out.append(("ТРЕВОГА", "отказов по ДАВЛЕНИЮ памяти в окне журнала: %d - ферма "
                    "стоит с очередью, а узкое место это страничный кэш, не бюджет"
                    % st["psi_refusals"]))
    if st.get("budget_refusals", 0) > 0:
        out.append(("ЗАПИСЬ", "отказов по бюджету памяти: %d" % st["budget_refusals"]))
    if st["live_refusals"] > 0:
        out.append(("ТРЕВОГА", "отказов класса 'живая память' в журнале: %d - это "
                    "признак С УПРЕЖДЕНИЕМ, он печатается ДО свопа"
                    % st["live_refusals"]))
    low = [b for b in st["births"] if b < MIN_SLOT_MB]
    if low:
        out.append(("ТРЕВОГА", "цена рождения ниже пола %.0f МБ: %s - допуск делит "
                    "бюджет почти на ноль" % (MIN_SLOT_MB, sorted(low)[:3])))
    fresh_burst = burst_after(st.get("admits") or [], p.get("last_admit", ""))
    st["admit_burst"] = fresh_burst
    if fresh_burst > 3:
        out.append(("ТРЕВОГА", "залп допусков: %d рождений в одну секунду, а рождение "
                    "стоит втрое дороже зрелого воркера" % fresh_burst))
    if st["err_cards"] > 0:
        out.append(("ТРЕВОГА", "карточек с ошибкой в выдаче: %d - задание числится "
                    "сделанным, и таблица выйдет короче и целой на вид"
                    % st["err_cards"]))
    if st["kills"] > 0:
        out.append(("ЗАПИСЬ", "килов в окне журнала: %d" % st["kills"]))
    if st["births"]:
        b = sorted(st["births"])
        out.append(("ЗАПИСЬ", "цен по семье в окне журнала %d, медиана %.0f МБ; "
                    "объявленных рождений %d"
                    % (len(b), b[len(b) // 2], st["declared_births"])))
    return out


def _say(lines, path=None):
    path = path or LOG
    stamp = time.strftime("%d.%m %H:%M:%S")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8", newline=NL) as f:
            for cls, txt in lines:
                f.write("%s [%s] %s%s" % (stamp, cls, txt, NL))
    except OSError as e:
        # НЕ ГЛОТАТЬ: ЭТО СОБСТВЕННЫЙ КАНАЛ СТОРОЖА (ревью 15.09.2026). Сторож, у
        # которого не пишется журнал, молчит - и его молчание неотличимо от "на ферме
        # всё тихо". Ровно этот класс стоил проекту дня: сторож считал отказы по
        # несуществующей строке и честно докладывал ТИХО, пока ферма стояла. Журнал -
        # это канал, а не истина; отказ канала уходит в поток, который точно жив.
        print("[СТОРОЖ НЕ ПИШЕТ ЖУРНАЛ] %s: %s" % (type(e).__name__, e),
              file=sys.stderr, flush=True)
        for cls, txt in lines:
            print("%s [%s] %s" % (stamp, cls, txt), file=sys.stderr, flush=True)


def _load_state():
    try:
        return json.load(io.open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        io.open(STATE, "w", encoding="utf-8", newline=NL).write(
            json.dumps(st, ensure_ascii=False, indent=1))
    except OSError as e:
        # ПОТЕРЯ ПАМЯТИ СТОРОЖА - ЭТО СОБЫТИЕ, А НЕ МЕЛОЧЬ (ревью 15.09.2026). Все
        # пороги здесь считаются ПРИРОСТОМ от прошлого опроса; без сохранённого
        # состояния каждый опрос выглядит первым, и накопленные счётчики снова
        # начнут читаться как текущая беда - то, от чего пороги и переводили на
        # прирост. Сторож обязан сказать, что ослеп на память.
        _say([("ТРЕВОГА", "не сохраняю состояние (%s: %s) - следующий опрос "
                          "сочтёт себя первым, и приросты будут неверны"
               % (type(e).__name__, e))])


def once(runner=None, misses: int = 0):
    st = parse(ask(runner))
    prev = _load_state()
    verdicts = judge(st, prev.get("last"), misses)
    if st:
        _save_state({"last": st, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    _say(verdicts or [("ТИХО", "всё в пределах порогов")])
    return st, verdicts


def self_test() -> int:
    ok = {"ts": 1, "workers": 20, "server": 1, "scopes": 20, "cur_mb": 20000.0,
          "anon_mb": 18000.0, "highev": 100.0, "throttled": 0, "pswpout": 5.0,
          "swap_mb": 0.0, "avail_mb": 120000.0, "hb_age": 2, "high_mb": 165000.0,
          "err_cards": 0, "births": [3400.0], "declared_births": 1, "kills": 0,
          "live_refusals": 0, "psi": 0.0, "psi_refusals": 0, "budget_refusals": 0,
          "admits": ["10:00:01"], "last_admit": "10:00:01"}
    assert not [v for v in judge(ok, ok) if v[0] == "ТРЕВОГА"], judge(ok, ok)
    # ВОРКЕР ВНЕ СЛАЙСА - выключены сразу три защиты
    assert any("ВНЕ" in t for c, t in judge(dict(ok, scopes=18), ok) if c == "ТРЕВОГА")
    # ПРИДУШЕННЫЕ - только ДВА опроса подряд: одиночный всплеск не будит
    assert not [t for c, t in judge(dict(ok, throttled=2), ok) if "придушенных" in t]
    assert [t for c, t in judge(dict(ok, throttled=2), dict(ok, throttled=1))
            if "придушенных" in t]
    # ЦЕНА НИЖЕ ПОЛА - тот самый дефект, найденный враждебным разбором 15.09
    assert any("ниже пола" in t for c, t in judge(dict(ok, births=[345.0]), ok)
               if c == "ТРЕВОГА")
    # КАРТОЧКА С ОШИБКОЙ - это порча счёта, а не падение, и она обязана звучать
    assert any("ошибкой" in t for c, t in judge(dict(ok, err_cards=3), ok))
    # ЗАЛП СЧИТАЕТСЯ ТОЛЬКО ПО НОВЫМ СТРОКАМ. Старый залп в хвосте журнала - история,
    # и тревожить на ней значит кричать о том, чего сейчас нет (поймано живым опросом).
    old = ["10:00:00"] * 6
    assert burst_after(old, "10:00:00") == 0, "старые строки не считаются"
    assert burst_after(old, "") == 6, "без прошлой отметки считаем всё"
    assert not [t for c, t in judge(dict(ok, admits=old, last_admit="10:00:00"),
                                    dict(ok, last_admit="10:00:00")) if "залп" in t]
    burstst = dict(ok, admits=["10:05:00"] * 6, last_admit="10:05:00")
    assert any("залп" in t for c, t in judge(burstst, dict(ok, last_admit="10:00:00")))
    # СВОП: остаток - ЗАПИСЬ, прирост - ТРЕВОГА. Это разные вещи, и путать их значит
    # приучить оператора глушить сторожа.
    stale = judge(dict(ok, swap_mb=4068.0), dict(ok, swap_mb=4068.0))
    assert not [t for c, t in stale if c == "ТРЕВОГА" and "своп" in t], stale
    assert any("НЕ растёт" in t for c, t in stale if c == "ЗАПИСЬ")
    growing = judge(dict(ok, swap_mb=4200.0, pswpout=99.0), dict(ok, pswpout=5.0))
    assert any("ПРЯМО СЕЙЧАС" in t for c, t in growing if c == "ТРЕВОГА"), growing
    # ПОТОЛОК НЕ ПРОЧИТАН - слепой бюджет: тревога, а не тишина
    assert any("потолка нет" in t for c, t in judge(dict(ok, high_mb=float("inf")), ok))
    # ДАВЛЕНИЕ ПАМЯТИ - ПЕРВОКЛАССНАЯ ВЕЛИЧИНА (15.09, живой случай). Пул закрыл
    # допуск при 150 свободных гигабайтах: PSI считает и рефолты страничного кэша,
    # поэтому свободная анонимная память ничего не говорит. Сторож, меряющий только
    # байты, этого не видит.
    assert any("давление" in t for c, t in judge(dict(ok, psi=31.6), ok) if c == "ТРЕВОГА")
    assert not [t for c, t in judge(dict(ok, psi=1.0), ok) if "давление" in t]
    # ОТКАЗЫ СЧИТАЮТСЯ ПО ТОЙ СТРОКЕ, КОТОРУЮ ПУЛ ПИШЕТ НА САМОМ ДЕЛЕ
    assert any("ДАВЛЕНИЮ" in t for c, t in judge(dict(ok, psi_refusals=12), ok)
               if c == "ТРЕВОГА")
    _txt = "11:17:14 ДАВЛЕНИЕ ПАМЯТИ 31.6% выше порога 2.0% - новых не пускаю (занято 12)"
    assert len(re.findall(r"ДАВЛЕНИЕ ПАМЯТИ .* не пускаю", _txt)) == 1, "шаблон отказа устарел"
    # МОЛЧАНИЕ ФЕРМЫ: одно - не беда, три подряд - тревога о СЛЕПОТЕ сторожа
    assert judge({}, ok, misses=1) == []
    assert judge({}, ok, misses=3)[0][0] == "СЛЕПОТА"
    # РАЗБОР СНИМКА: пустой ответ даёт пусто, а не нули
    assert parse("") == {} and parse("мусор") == {}
    txt = NL.join(["T=100", "WORKERS=3", "SERVER=1", "SCOPES=3", "CUR=1048576",
                   "HIGH=2097152", "ANON=524288", "HIGHEV=7", "THROTTLE=0",
                   "PSWPOUT=1", "SWAPUSED=0", "AVAILKB=104857600", "HBAGE=3",
                   "--- LOG", "10:00:00 ДОПУСК: a", "10:00:00 ДОПУСК: b",
                   "ПОДКЛЮЧЁН: x (цена слота 2500 МБ по семье, объявлено 6000, ...)",
                   "--- ERRCARDS", "0"])
    st = parse(txt)
    assert st["workers"] == 3 and st["births"] == [2500.0], st
    # РАЗБОР ОТДАЁТ СЫРЫЕ ОТМЕТКИ ДОПУСКОВ, а плотность считает burst_after - именно
    # потому, что плотность зависит от ПРОШЛОГО опроса, а разбор о нём не знает.
    assert st["admits"] == ["10:00:00", "10:00:00"] and st["last_admit"] == "10:00:00", st
    assert burst_after(st["admits"], "") == 2 and st["cur_mb"] == 1.0, st
    assert st["avail_mb"] == 102400.0, st
    # ОТКАЗ СОБСТВЕННОГО КАНАЛА НЕ МОЛЧИТ (ревью 15.09.2026). Сторож, у которого не
    # пишется журнал, обязан кричать в поток: молчание сторожа неотличимо от тишины
    # на ферме, и именно этот класс здесь уже оплачен днём работы.
    import tempfile
    bad = os.path.join(tempfile.mkdtemp(), "нет-такого-каталога", "х", "ж.log")
    os.makedirs(os.path.dirname(os.path.dirname(bad)), exist_ok=True)
    io.open(os.path.dirname(bad), "w", encoding="utf-8").write("я файл, а не каталог")
    err = io.StringIO()
    keep, sys.stderr = sys.stderr, err
    try:
        _say([("ТРЕВОГА", "проверочная строка")], path=bad)
    finally:
        sys.stderr = keep
    got = err.getvalue()
    assert "НЕ ПИШЕТ ЖУРНАЛ" in got, repr(got)
    assert "проверочная строка" in got, "сообщение потеряно вместе с каналом"
    print("самопроверка pool_watch: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, default=0.0, metavar="СЕК")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    misses = 0
    while True:
        st, verdicts = once(misses=misses)
        misses = 0 if st else misses + 1
        for cls, txt in verdicts:
            print("[%s] %s" % (cls, txt), flush=True)
        if not verdicts:
            print("[ТИХО] всё в пределах порогов", flush=True)
        if not a.loop:
            return 1 if any(c in ("ТРЕВОГА", "СЛЕПОТА") for c, _ in verdicts) else 0
        time.sleep(a.loop)


if __name__ == "__main__":
    sys.exit(main())
