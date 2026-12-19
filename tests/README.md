# Flashr regression test harnesses

Headless-Chrome harnesses that verify `index.html` over `file://`,
exactly the way the app runs on Ethan's school laptop. They were the
verification gate for every build task; keep them green before
shipping any change.

## Requirements

- **Python 3.9+**, pinned to **3.9.6** in `.python-version` (the exact
  version this suite is tested against; harnesses and `run_all.py`
  refuse to run on older interpreters with a clear error, and newer
  ones should work — stdlib only — but are untested). Stdlib only,
  no pip installs. If you use pyenv/uv, it will pick up the pin
  automatically when you `cd` into `tests/`.
- **Google Chrome** (default path `/Applications/Google Chrome.app/...`;
  override with `FLASHR_CHROME=/path/to/chromium-binary` for any
  Chromium-based browser, e.g. Edge)
- macOS defaults; override the scratch location with `FLASHR_SCRATCH=/some/dir`

No network access is needed or used at any point.

## Running

```sh
python3 tests/run_all.py              # everything, in order
python3 tests/run_all.py task05       # one harness
python3 tests/task06/run_tests.py     # or run any harness directly
```

Exit code 0 means everything passed. Each harness prints one
`PASS | <check>` / `FAIL | <check>` line per assertion plus a final
verdict; the last run's generated pages live under the scratch dir
(`$TMPDIR/flashr-harness-taskNN/harness/`) for debugging.

## What each harness covers

| Harness | Scope | Key assertions |
|---|---|---|
| `task02` | Persistence & data safety (64 checks) | Save blob is valid `flashr-data.json`; load round-trip; malformed/wrong-version files rejected gracefully; localStorage mirror restores on reload; dirty tracking + unsaved indicator; blocked-storage degradation |
| `task03` | Deck management (~75 checks, includes task02 regression) | Create/rename/delete; trim+casefold uniqueness on both create and rename; declined-delete-confirm path leaves state untouched; empty state toggling |
| `task04` | Card management (includes task02/03 regression) | Add/edit/delete/move cards; question+answer both required (whitespace-only rejected); deck navigation; counts stay in sync; empty-deck state; Task 09 stacked add-card form geometry at 1280px and 375px (via `tests/cdp.py`) |
| `task05` | Review loop (includes task02–04 regression) | Fisher–Yates shuffle (12/12 distinct orders across sessions); answer hidden until flip; grading before flip refused; in-memory tally text; tally gone after reload; full keyboard scenario (space/enter flip, 1/2 + arrows grade, inert when no session) |
| `task06` | Ship-it full-flow journey (35 checks) | End-to-end walk of all 8 `PLAN.md` acceptance items across two page loads sharing one profile: deck CRUD → card CRUD+move → two review Sessions → delete cascade → save-to-file blob capture → mirror restore → file load after clearing mirror → dirty+indicator; **zero console errors / window errors / unhandled rejections** asserted throughout |
| `task10` | Mobile pass (true 375×667 via `tests/cdp.py`, desktop control at 1280×900) | Zero horizontal overflow on all three screens at 375px; card table stacks as blocks (thead hidden, question over answer, labelled) while the 1280px table is untouched; form fields compute 16px below the breakpoint; every visible button ≥44px tall; full tap-driven review loop (flip → got/missed → done screen with correct tally); keyboard-hint attributes on phone fields |

## Notes

- Harnesses read the repo's **live** `index.html` — there is no frozen
  fixture, so a run always tests current code.
- `tests/cdp.py` is a small stdlib-only Chrome DevTools Protocol driver:
  it launches headless Chrome, overrides device metrics via
  `Emulation.setDeviceMetricsOverride`, navigates, and evaluates an
  expression. It exists because headless Chrome clamps `--window-size`
  to a 500px minimum, so viewports narrower than that (e.g. the 375px
  phone check) are only reachable through CDP. Used by `task04`'s
  `t9-stack-layout` and by all of `task10`'s scenarios; reuse it for
  any future viewport-sensitive checks.
- Later harnesses embed regressions of earlier tasks (e.g. `task05`
  re-runs task02–04 scenarios), so `task06` alone is a decent smoke
  test — but `run_all.py` gives per-task output and is the real gate.
- Known caveat from the build: verification was Chrome-only (Edge was
  not installed on the build machine); both are Chromium. Physical
  USB + school-laptop testing remains a separate manual step.
