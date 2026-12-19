#!/usr/bin/env python3
"""Run every Flashr regression harness, in task order, and summarize.

Usage:
    python3 tests/run_all.py            # run task02 through task10
    python3 tests/run_all.py task05     # run selected harnesses only
    python3 tests/run_all.py task04 task06

Each harness is self-contained: it reads the repo's live index.html,
builds throwaway pages in a scratch dir under the system temp folder,
and drives headless Chrome over file://. Exit code is 0 only if every
selected harness passed.
"""
import os
import subprocess
import sys

# Python version pin: this suite is developed and tested on Python 3.9.x
# (stdlib only — see tests/.python-version). Fail early with a clear
# message instead of letting sub-harnesses die with cryptic errors.
if sys.version_info < (3, 9):
    sys.exit("Flashr tests need Python >= 3.9 (pinned: 3.9.6, see tests/.python-version); "
             "this interpreter is " + sys.version.split()[0])

TESTS = os.path.dirname(os.path.abspath(__file__))
ALL = ["task02", "task03", "task04", "task05", "task06", "task10"]


def main():
    args = [a for a in sys.argv[1:]]
    selected = args if args else ALL
    unknown = [a for a in selected if a not in ALL]
    if unknown:
        print(f"unknown harness(es): {', '.join(unknown)} — choose from {', '.join(ALL)}")
        sys.exit(2)

    results = {}
    for name in selected:
        script = os.path.join(TESTS, name, "run_tests.py")
        print(f"\n{'=' * 64}\n  {name}\n{'=' * 64}", flush=True)
        proc = subprocess.run([sys.executable, script], cwd=TESTS)
        results[name] = proc.returncode

    print(f"\n{'=' * 64}\n  SUMMARY\n{'=' * 64}")
    failed = []
    for name in selected:
        code = results[name]
        status = "PASS" if code == 0 else f"FAIL (exit {code})"
        print(f"  {name}: {status}")
        if code != 0:
            failed.append(name)

    if failed:
        print(f"\n{len(failed)} harness(es) failed: {', '.join(failed)}")
        sys.exit(1)
    print("\nALL HARNESS PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()
