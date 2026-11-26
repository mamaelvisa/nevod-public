"""T-603: the T-180 census on the farm's verified copy of the closed campaigns.

The first re-run of the corrected census (17.10 22:07) read 50 008 of 164 205 cards because the operator's --free --apply
removed catalogs under it.  The verified copy of every closed campaign is on the farm (/data2/run_catalog_archive,
sha256-verified); this launcher puts a copy of scripts/t180_degenerate_census.py beside a symlink to that archive and the
farm's own python_bridge, runs it detached with --count-only, and fetches the output.

    python -X utf8 scripts/t603_farm_census.py --start
    python -X utf8 scripts/t603_farm_census.py --fetch [--write docs/reports/T180_degenerate_census_restated.txt]
    python -X utf8 scripts/t603_farm_census.py --self-test
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ARCHIVE = "/data2/run_catalog_archive"
WORK = "/tmp/t603_census"
SRC = os.path.join(ROOT, "scripts", "t180_degenerate_census.py")
DELIM = "CENSUS_EOF"


def start_script(census_text, repo, archive=ARCHIVE, work=WORK):
    """The bash the farm runs: a work tree with the census script, run_catalog -> the archive, python_bridge -> the farm's code, the census detached."""
    if DELIM in census_text:
        raise ValueError("the census text contains the heredoc delimiter")
    body = census_text.replace("\r\n", "\n")
    return "\n".join([
        "set -e",
        "mkdir -p %s/scripts" % work,
        "rm -f %s/done.txt %s/census.txt" % (work, work),
        "ln -sfn %s %s/run_catalog" % (archive, work),
        "ln -sfn %s/python_bridge %s/python_bridge" % (repo, work),
        "cat > %s/scripts/t180_degenerate_census.py <<'%s'" % (work, DELIM),
        body.rstrip("\n"),
        DELIM,
        "cd %s" % work,
        "setsid nohup bash -c 'python3 -X utf8 scripts/t180_degenerate_census.py --count-only > %s/census.txt 2>&1; echo \"done $?\" > %s/done.txt' > /dev/null 2>&1 < /dev/null &" % (work, work),
        "echo started",
        "",
    ])


def fetch_script(work=WORK, lines=100000):
    return "cat %s/done.txt 2>/dev/null || echo 'RUNNING'\ntail -n %d %s/census.txt 2>/dev/null\n" % (work, lines, work)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    from python_bridge.fleet_policy import FARM_HOST, FARM_REPO
    import farm_check as FC
    if a.start:
        with open(SRC, encoding="utf-8") as fh:
            text = fh.read()
        print(FC._ssh(FARM_HOST, start_script(text, FARM_REPO)).strip())
        return 0
    if a.fetch:
        out = FC._ssh(FARM_HOST, fetch_script(), timeout=300)
        print(out[:3000])
        if a.write:
            state, _, rest = out.partition("\n")
            if state.strip() not in ("done 0", "done 3"):          # count-only ends with 3 by design: 'the top was not judged'
                print("NOT written: the census is not finished or failed (%s)" % state.strip())
                return 2
            with open(a.write, "w", encoding="utf-8") as fh:
                fh.write("ПРОИСХОЖДЕНИЕ: scripts/t180_degenerate_census.py --count-only run ON THE FARM by scripts/t603_farm_census.py over the verified copy %s of the closed campaigns (T-603); the corrected rule (max_lot_base 0 = uncapped is not a zero-volume side).\n" % ARCHIVE)
                fh.write(rest)
            print("written %s" % a.write)
        return 0
    ap.print_help()
    return 0


def self_test():
    s = start_script("print('x')\r\nprint('y')\r\n", "/home/worker/repo")
    assert "\r" not in s, "no carriage returns reach the farm"
    assert "ln -sfn /data2/run_catalog_archive /tmp/t603_census/run_catalog" in s, "run_catalog points at the verified archive"
    assert "ln -sfn /home/worker/repo/python_bridge /tmp/t603_census/python_bridge" in s, "python_bridge points at the farm's own code"
    assert "<<'CENSUS_EOF'" in s and s.count("\nCENSUS_EOF\n") == 1, "a quoted heredoc, closed once"
    assert "print('x')\nprint('y')" in s, "the census text is carried verbatim"
    assert "--count-only" in s and "setsid nohup" in s and s.rstrip().endswith("echo started"), "detached count-only run"
    assert "done $?" in s and "\\\"done $?\\\"" not in s, "the exit code lands in done.txt"
    try:
        start_script("x\nCENSUS_EOF\ny", "/r")
    except ValueError:
        pass
    else:
        raise AssertionError("a census text with the delimiter must be refused")
    f = fetch_script()
    assert "RUNNING" in f and "tail -n" in f and "/tmp/t603_census/census.txt" in f
    with open(SRC, encoding="utf-8") as fh:
        real = fh.read()
    assert DELIM not in real, "the real census text must not contain the heredoc delimiter"
    print("t603_farm_census self-test: OK (no CR on the wire, archive and code symlinks, a quoted heredoc closed once, detached count-only run, fetch says RUNNING until done)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
