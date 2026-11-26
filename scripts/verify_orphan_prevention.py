# -*- coding: utf-8 -*-
"""Проверка на живой ферме: переживает ли воркер жёсткое убийство родителя.

Механизм PR_SET_PDEATHSIG (python_bridge/remote/_pdeath.py) нельзя проверить
локально - он есть только в Linux, а ферма как раз Linux. И его нельзя
проверить одной половиной: «ребёнок умер» ничего не доказывает, пока не
показано, что БЕЗ шима он бы выжил. Поэтому здесь два плеча:

    ОПЫТ      родитель порождает ребёнка ЧЕРЕЗ шим, родителя бьют SIGKILL
              (то есть finally и atexit не выполняются) - ребёнок обязан
              умереть сам;
    КОНТРОЛЬ  то же самое БЕЗ шима - ребёнок обязан ВЫЖИТЬ и быть усыновлён
              init'ом (PPid=1), то есть стать той самой сиротой.

Если оба плеча дают одно и то же, проверка ничего не измерила.

Повод (08.08.2026): девять воркеров пережили снятую кампанию и держали
ввод-вывод фермы на 85%, потому что опрос живости родителя у воркера не
срабатывает в середине 10-30-минутного прохода движка.

  python -X utf8 scripts/verify_orphan_prevention.py
"""
from __future__ import annotations

import os
import subprocess
import sys

FARM_SSH = "worker@192.0.2.40"
FARM_ROOT = "/home/worker/setka"
FARM_PY = "./venv/bin/python"
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=60"]

_ARM = r'''
import os, subprocess, sys, time
CHILD = "import os,time;open({tag!r},'w').write(str(os.getpid()));time.sleep(600)"
parent = ("import os,subprocess,sys;"
          "os.environ['NEVOD_PARENT_PID']=str(os.getpid());"
          "subprocess.run([sys.executable," + {shim!r} + "'-c'," + repr(CHILD) + "])")
try: os.remove({tag!r})
except OSError: pass
p = subprocess.Popen([sys.executable, "-c", parent], cwd={root!r})
for _ in range(80):
    time.sleep(0.5)
    if os.path.exists({tag!r}): break
else:
    print("ПРОВАЛ: ребёнок не запустился"); p.kill(); raise SystemExit(2)
child = int(open({tag!r}).read())
os.kill(p.pid, 9)                       # ЖЁСТКО: никакой уборки на выходе
died = None
for i in range(40):
    time.sleep(0.25)
    if not os.path.exists("/proc/%d" % child):
        died = i * 0.25; break
if died is None:
    try:
        ppid = open("/proc/%d/status" % child).read().split("PPid:")[1].split()[0]
    except Exception:
        ppid = "?"
    print("ВЫЖИЛ|%s" % ppid)
    os.kill(child, 9)
else:
    print("УМЕР|%.2f" % died)
'''


def _run(shim: bool) -> tuple[str, str]:
    tag = "/tmp/pd_check_%s.pid" % ("arm" if shim else "ctl")
    # Шим вставляется ЦЕЛИКОМ, вместе со вторым интерпретатором, который он
    # потом заменит собой через exec. В контрольном плече не должно остаться
    # ни того, ни другого - иначе python получает на вход собственный ELF.
    shim_arg = ("'-m','python_bridge.remote._pdeath',sys.executable,"
                if shim else "")
    code = _ARM.format(tag=tag, shim=shim_arg, root=FARM_ROOT)
    r = subprocess.run(
        ["ssh", *SSH_OPTS, FARM_SSH,
         f"cd {FARM_ROOT} && {FARM_PY} -"],
        input=code, text=True, capture_output=True, timeout=300)
    out = (r.stdout or "").strip().splitlines()
    last = out[-1] if out else ""
    if "|" not in last:
        return "ОШИБКА", (r.stderr or last)[-200:]
    a, b = last.split("|", 1)
    return a, b


def main() -> int:
    print("ОПЫТ: ребёнок через шим, родителя бьём SIGKILL")
    a_kind, a_det = _run(shim=True)
    print(f"   -> {a_kind} {a_det}")
    print("КОНТРОЛЬ: то же самое БЕЗ шима")
    c_kind, c_det = _run(shim=False)
    print(f"   -> {c_kind} {c_det}")
    print()

    if a_kind == "УМЕР" and c_kind == "ВЫЖИЛ":
        print(f"ПРОВЕРКА ПРОЙДЕНА: с шимом воркер умирает сам за {a_det} с,")
        print(f"без шима - выживает и усыновляется PPid={c_det}. Именно эта")
        print("разница и отделяет сироту от убранного за собой процесса.")
        return 0
    if a_kind == c_kind:
        print("ПРОВЕРКА НИЧЕГО НЕ ИЗМЕРИЛА: оба плеча дали одно и то же")
        print(f"({a_kind}). Либо шим не подключился, либо умирает и без него.")
        return 1
    print("ПРОВЕРКА ПРОВАЛЕНА: результат обратный ожидаемому.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
