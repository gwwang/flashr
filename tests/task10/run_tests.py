#!/usr/bin/env python3
"""Task 10 verification harness: the mobile pass, at true phone widths.

Same injection pattern as the other harnesses — each scenario is a copy
of the repo's index.html with a test script injected before </body> —
but every run goes through tests/cdp.py (the device-metrics driver),
because headless Chrome clamps --window-size to a 500px minimum and a
375px viewport is only reachable via CDP. The desktop control run uses
the same driver at 1280x900.

Acceptance criteria mapped:
  AC1 zero horizontal overflow at 375x667 on all three screens
      -> each mobile scenario checks scrollWidth <= innerWidth on its
         own screen (t10-mobile-deck-list / -deck-page / -review-loop)
  AC2 cards stack as blocks at 375px; the table is unchanged at 1280px
      -> t10-mobile-deck-page, t10-desktop-table
  AC3 inputs compute to 16px below the breakpoint; buttons >=44px tall
      -> the three mobile scenarios
  AC4 tap-driven review loop at 375px (flip -> got/missed -> done,
      correct tally) -> t10-mobile-review-loop
  AC5 desktop suite unchanged; full run_all green; zero console errors
      -> t10-desktop-table, the dump-dom smoke run (console) below,
         and every other harness in tests/run_all.py
"""
import os, re, shutil, subprocess, sys, tempfile

# Python version pin: this harness is developed and tested on Python
# 3.9.x (stdlib only — see tests/.python-version). Fail early with a
# clear message instead of a cryptic crash on an older interpreter.
if sys.version_info < (3, 9):
    sys.exit("Flashr tests need Python >= 3.9 (pinned: 3.9.6, see tests/.python-version); "
             "this interpreter is " + sys.version.split()[0])

# Portable paths: the repo root is derived from this file's location
# (tests/taskNN/run_tests.py -> repo root). Override the Chrome binary
# with FLASHR_CHROME and the scratch dir with FLASHR_SCRATCH if needed.
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir))
CHROME = os.environ.get("FLASHR_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task10")
APP = os.path.join(REPO, "index.html")
WORK = os.path.join(SCRATCH, "harness")

# The CDP driver (tests/cdp.py) gives us a true phone-width viewport —
# headless Chrome clamps --window-size to a 500px minimum.
sys.path.insert(0, os.path.abspath(os.path.join(HERE, os.pardir)))
from cdp import run_page

APP_HTML = open(APP, encoding="utf-8").read()

PREAMBLE = r"""
    const results = [];
    function check(name, cond, extra) {
      results.push((cond ? "PASS" : "FAIL") + " | " + name + (extra ? " | " + extra : ""));
    }
    function finish() {
      const pre = document.createElement("pre");
      pre.id = "test-results";
      pre.textContent = "TESTRESULTS" + String.fromCharCode(10) + results.join(String.fromCharCode(10)) + String.fromCharCode(10) + "END-TESTRESULTS";
      document.body.appendChild(pre);
    }
    // AC5: zero console errors. Anything thrown during the scenario —
    // including inside click handlers fired synchronously below —
    // lands here. (Load-time console errors are covered by the
    // dump-dom smoke run in main().)
    const jsErrors = [];
    window.addEventListener("error", (e) => jsErrors.push(String(e.message)));
    window.addEventListener("unhandledrejection", (e) => jsErrors.push(String(e.reason)));
    function checkNoJsErrors(where) {
      check("no JS errors " + where, jsErrors.length === 0, jsErrors.join("; "));
    }
    const F = window.Flashr;
    if (!F) {
      results.push("FAIL | Flashr handle missing - app script did not run");
      finish();
      return;
    }
    function tap(el, what) {
      if (!el) { results.push("FAIL | tap: missing element (" + (what || "?") + ")"); return; }
      el.click(); // the headless stand-in for a tap; fires the real handlers
    }
    function noHorizontalOverflow(where) {
      const de = document.documentElement;
      const ok = de.scrollWidth <= window.innerWidth &&
                 document.body.scrollWidth <= window.innerWidth;
      check("no horizontal overflow — " + where, ok,
        "doc scrollWidth " + de.scrollWidth + ", body " + document.body.scrollWidth +
        ", innerWidth " + window.innerWidth);
    }
    function fontSize(el) { return getComputedStyle(el).fontSize; }
    function visibleButtons(root) {
      return Array.from(root.querySelectorAll("button")).filter((b) => {
        const r = b.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      });
    }
    function checkTouchTargets(root, where) {
      const btns = visibleButtons(root);
      const short = btns.filter((b) => b.getBoundingClientRect().height < 44);
      check("every visible button is >=44px tall — " + where,
        btns.length > 0 && short.length === 0,
        btns.length + " buttons, " + short.length + " too short" +
          (short.length ? " (" + short.map((b) =>
            b.textContent.trim() + " h=" + Math.round(b.getBoundingClientRect().height)).join(", ") + ")" : ""));
    }
    const SAMPLE = {
      version: 1,
      decks: [{ id: "d-bio", name: "Biology 101" }, { id: "d-chem", name: "Chemistry" }],
      cards: [
        { id: "c1", deckId: "d-bio", question: "Q1", answer: "A1" },
        { id: "c2", deckId: "d-bio", question: "Q2", answer: "A2" },
        { id: "c3", deckId: "d-chem", question: "Q3", answer: "A3" }
      ]
    };
"""

SCENARIOS = {}

# ------------------------------------------- AC1/AC3: deck list @ 375 ----
SCENARIOS["t10-mobile-deck-list"] = r"""
    check("viewport is the width this run was launched with",
      window.innerWidth === __VW__, "innerWidth " + window.innerWidth + ", expected " + __VW__);

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    // The deck list is the default screen; nothing to navigate to.

    const list = document.getElementById("screen-deck-list");
    noHorizontalOverflow("deck list");
    checkTouchTargets(list, "deck list");

    const nameField = document.getElementById("new-deck-name");
    check("deck-name field is 16px (no iOS zoom-on-focus)",
      fontSize(nameField) === "16px", fontSize(nameField));
    check("deck-name field has phone keyboard hints",
      nameField.getAttribute("autocapitalize") === "words" &&
      nameField.getAttribute("enterkeyhint") === "go",
      "autocapitalize=" + nameField.getAttribute("autocapitalize") +
      " enterkeyhint=" + nameField.getAttribute("enterkeyhint"));

    // The new-deck form gets its own line and fills it on a phone.
    const form = document.getElementById("new-deck-form");
    const controls = document.querySelector(".deck-list-controls");
    check("new-deck form fills the controls row",
      form.getBoundingClientRect().width >= controls.getBoundingClientRect().width - 1,
      "form " + Math.round(form.getBoundingClientRect().width) +
      " vs controls " + Math.round(controls.getBoundingClientRect().width));

    // The core flow still works at phone width (not a re-test of
    // Task 03 — just proof the wrapped layout didn't break wiring).
    nameField.value = "Mobile deck";
    document.getElementById("new-deck-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }));
    check("deck creation works at 375px",
      F.state.decks.some((d) => d.name === "Mobile deck"),
      "decks: " + F.state.decks.map((d) => d.name).join(", "));
    noHorizontalOverflow("deck list after adding a deck");
    checkTouchTargets(list, "deck list with a third deck");
    checkNoJsErrors("on the deck list");
    finish();
"""

# ------------------------------------------- AC2/AC3: deck page @ 375 ----
SCENARIOS["t10-mobile-deck-page"] = r"""
    check("viewport is the width this run was launched with",
      window.innerWidth === __VW__, "innerWidth " + window.innerWidth + ", expected " + __VW__);

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    F.openDeck("d-bio");
    const page = document.getElementById("screen-deck-page");
    check("deck page is the active screen", page.classList.contains("is-active"));
    noHorizontalOverflow("deck page");

    // The table is a stacked list: every table box lays out as a
    // block, the column-header row hides.
    const table = document.getElementById("card-table");
    const thead = table.querySelector("thead");
    check("thead hidden in the phone layout",
      getComputedStyle(thead).display === "none", getComputedStyle(thead).display);
    check("table lays out as blocks, not a table",
      getComputedStyle(table).display === "block" &&
      getComputedStyle(table.querySelector("tbody")).display === "block",
      getComputedStyle(table).display + " / " + getComputedStyle(table.querySelector("tbody")).display);

    const rows = Array.from(document.getElementById("card-table-body").children);
    check("two cards render", rows.length === 2);
    check("rows and cells are blocks",
      rows.every((r) => getComputedStyle(r).display === "block") &&
      rows.every((r) => Array.from(r.children).every((c) => {
        // The actions cell lays out as flex (button row); everything
        // else is a plain block. Either way: no table boxes left.
        const d = getComputedStyle(c).display;
        return d === "block" || d === "flex";
      })));

    // Each card stacks: question block above answer block, both
    // full-width and left-aligned.
    let stacked = true;
    let detail = "";
    for (const r of rows) {
      const qr = r.querySelector(".card-question").getBoundingClientRect();
      const ar = r.querySelector(".card-answer").getBoundingClientRect();
      if (!(ar.top >= qr.bottom - 1)) { stacked = false; detail = "answer not below question"; }
      if (Math.abs(qr.width - ar.width) > 1 || Math.abs(ar.left - qr.left) > 1) {
        stacked = false; detail = detail || "cells not full-width/aligned";
      }
    }
    check("every card stacks question over answer, full width", stacked, detail);

    // The hidden thead's labels reappear as per-block labels.
    const firstRow = rows[0];
    check("stacked cards are labelled Question/Answer",
      getComputedStyle(firstRow.querySelector(".card-question"), "::before").content === '"Question"' &&
      getComputedStyle(firstRow.querySelector(".card-answer"), "::before").content === '"Answer"',
      getComputedStyle(firstRow.querySelector(".card-question"), "::before").content + " / " +
      getComputedStyle(firstRow.querySelector(".card-answer"), "::before").content);

    checkTouchTargets(page, "deck page");
    check("add-card fields are 16px",
      fontSize(document.getElementById("add-card-question")) === "16px" &&
      fontSize(document.getElementById("add-card-answer")) === "16px");

    // Edit mode at phone width: fields stack inside the card, 16px,
    // and saving still works.
    const firstId = firstRow.getAttribute("data-card-id");
    tap(firstRow.querySelector('button[data-action="edit"]'), "edit button");
    const editRow = document.querySelector('tr[data-card-id="' + firstId + '"]');
    check("edit mode entered", !!editRow && !!editRow.querySelector(".card-edit-question"));
    const eq = editRow.querySelector(".card-edit-question");
    const ea = editRow.querySelector(".card-edit-answer");
    check("edit fields are 16px", fontSize(eq) === "16px" && fontSize(ea) === "16px");
    check("edit mode: answer field sits below the question field",
      ea.getBoundingClientRect().top >= eq.getBoundingClientRect().bottom - 1);
    check("edit fields are labelled too",
      getComputedStyle(editRow.querySelector(".card-question"), "::before").content === '"Question"');
    eq.value = "Q1 edited on mobile";
    tap(editRow.querySelector('button[data-action="save-edit"]'), "save-edit button");
    check("edit saves at 375px", F.findCard(firstId).question === "Q1 edited on mobile",
      F.findCard(firstId).question);
    noHorizontalOverflow("deck page after an edit");
    checkNoJsErrors("on the deck page");
    finish();
"""

# ------------------------------- AC1/AC3/AC4: review loop @ 375 ----------
SCENARIOS["t10-mobile-review-loop"] = r"""
    check("viewport is the width this run was launched with",
      window.innerWidth === __VW__, "innerWidth " + window.innerWidth + ", expected " + __VW__);

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    F.openDeck("d-bio");
    tap(document.getElementById("start-review"), "start-review button");
    const reviewScreen = document.getElementById("screen-review");
    check("review screen is active", reviewScreen.classList.contains("is-active"));
    noHorizontalOverflow("review — card view");

    // Card 1: question side; Flip offered, verdicts not.
    check("session opens on the question side",
      document.getElementById("review-card-side").textContent === "Question");
    check("Flip offered before grading",
      document.getElementById("review-btn-flip") !== null &&
      document.getElementById("review-btn-got-it") === null);

    // Tap flip -> answer side; the verdict buttons are thumb-sized.
    tap(document.getElementById("review-btn-flip"), "flip button");
    check("flip shows the answer side",
      document.getElementById("review-card-side").textContent === "Answer");
    checkTouchTargets(document.getElementById("review-actions"), "review verdict buttons");
    check("verdict buttons are >=48px tall and 16px",
      ["review-btn-got-it", "review-btn-missed-it"].every((id) => {
        const b = document.getElementById(id);
        return b.getBoundingClientRect().height >= 48 && fontSize(b) === "16px";
      }));
    noHorizontalOverflow("review — answer side");

    // Grade card 1 "Got it" -> card 2 of 2, unflipped.
    tap(document.getElementById("review-btn-got-it"), "got-it button");
    check("advanced to card 2 of 2",
      document.getElementById("review-progress").textContent === "Card 2 of 2",
      document.getElementById("review-progress").textContent);
    check("card 2 opens unflipped",
      document.getElementById("review-card-side").textContent === "Question");

    // Flip, then "Missed it" -> done screen with the Tally.
    tap(document.getElementById("review-btn-flip"), "flip button (card 2)");
    tap(document.getElementById("review-btn-missed-it"), "missed-it button");
    const done = document.getElementById("review-done");
    check("done screen shown", done !== null);
    const tally = document.getElementById("review-tally");
    check("tally is 1 got it · 1 missed",
      tally && tally.textContent.replace(/\s+/g, " ").trim() === "1 got it \u00b7 1 missed",
      tally && JSON.stringify(tally.textContent));
    noHorizontalOverflow("review — done screen");
    checkTouchTargets(done, "done screen");

    // Back to the deck; the Session (Tally included) is discarded.
    tap(document.getElementById("review-btn-back"), "back button");
    check("back returns to the deck page and discards the session",
      document.getElementById("screen-deck-page").classList.contains("is-active") &&
      F.getReviewSession() === null);
    checkNoJsErrors("through the full review loop");
    finish();
"""

# ------------------------------ AC2/AC5: desktop table @ 1280 ------------
SCENARIOS["t10-desktop-table"] = r"""
    check("viewport is the width this run was launched with",
      window.innerWidth === __VW__, "innerWidth " + window.innerWidth + ", expected " + __VW__);

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    F.openDeck("d-bio");

    // The table is still a real table above the breakpoint.
    const table = document.getElementById("card-table");
    const thead = table.querySelector("thead");
    check("thead still visible on desktop",
      getComputedStyle(thead).display !== "none", getComputedStyle(thead).display);
    check("table still lays out as a table",
      getComputedStyle(table).display === "table" &&
      getComputedStyle(table.querySelector("tbody")).display === "table-row-group" &&
      getComputedStyle(table.querySelector("tbody tr")).display === "table-row" &&
      getComputedStyle(table.querySelector("td")).display === "table-cell",
      [getComputedStyle(table).display,
       getComputedStyle(table.querySelector("tbody")).display,
       getComputedStyle(table.querySelector("tbody tr")).display,
       getComputedStyle(table.querySelector("td")).display].join(" / "));
    check("column headers still read Question/Answer/Actions",
      Array.from(thead.querySelectorAll("th")).map((th) => th.textContent).join(",") ===
      "Question,Answer,Actions");

    // Desktop field sizes and button metrics are untouched by the
    // mobile pass (14px fields, compact buttons, 24px review text).
    check("desktop add-card fields still 14px",
      fontSize(document.getElementById("add-card-question")) === "14px");
    check("desktop buttons keep their compact height (no 44px floor)",
      document.getElementById("add-card-submit").getBoundingClientRect().height < 44,
      "add-card button h=" + Math.round(document.getElementById("add-card-submit").getBoundingClientRect().height));

    noHorizontalOverflow("deck page at 1280");

    // Review on desktop is untouched too.
    F.startReviewSession(F.getCurrentDeckId());
    check("desktop review actions keep natural sizing",
      document.getElementById("review-btn-flip").getBoundingClientRect().height < 44,
      "flip button h=" + Math.round(document.getElementById("review-btn-flip").getBoundingClientRect().height));
    check("review card text keeps its 24px desktop size",
      fontSize(document.getElementById("review-card-text")) === "24px");
    F.endReviewSession();
    noHorizontalOverflow("review at 1280");
    checkNoJsErrors("on desktop");
    finish();
"""


def build(name, subs=None):
    html = APP_HTML
    scenario = SCENARIOS[name]
    for token, value in (subs or {}).items():
        scenario = scenario.replace(token, value)
    inject = "<script>\n(function () {\n" + PREAMBLE + scenario + "\n})();\n</script>\n</body>"
    assert html.count("</body>") == 1
    html = html.replace("</body>", inject, 1)
    path = os.path.join(WORK, name + ".html")
    open(path, "w", encoding="utf-8").write(html)
    return path


def run_chrome(page_path, profile_dir, extra=()):
    """Plain --dump-dom run — used only for the console-error smoke."""
    cmd = [CHROME, "--headless", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", f"--user-data-dir={profile_dir}",
           "--virtual-time-budget=20000", *extra, "--dump-dom",
           "file://" + page_path]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.stdout, p.stderr


def report(label, lines):
    if lines is None:
        print(f"\n== {label}: NO RESULTS FOUND (harness or app failure) ==")
        return False
    ok = True
    print(f"\n== {label} ==")
    for ln in lines:
        print("  " + ln)
        if ln.startswith("FAIL"):
            ok = False
    return ok


def run_scenario(name, width, height):
    """One scenario through the CDP driver at a true (width x height)
    CSS-pixel viewport, in a fresh profile."""
    page = build(name, subs={"__VW__": str(width)})
    profile = os.path.join(WORK, f"profile-{name}")
    if os.path.exists(profile):
        shutil.rmtree(profile)
    try:
        text = run_page(page, width, height, profile, CHROME,
                        expression="document.getElementById('test-results').textContent",
                        wait_for="document.getElementById('test-results') !== null")
    except Exception as exc:
        print(f"\n== {name}: CDP driver error ==")
        print("  FAIL | " + str(exc))
        return False
    lines = [ln for ln in text.splitlines()
             if ln.strip() and not ln.startswith("TESTRESULTS")
             and ln.strip() != "END-TESTRESULTS"]
    return report(name, lines or None)


def main():
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK)
    all_ok = True

    # Smoke (AC5): the modified repo file renders over file:// with no
    # console errors. Console output only shows up with --enable-logging,
    # which is a --dump-dom feature — hence one plain run alongside the
    # CDP scenarios below.
    stdout, stderr = run_chrome(APP, os.path.join(WORK, "profile-smoke"),
                                extra=("--enable-logging=stderr",))
    smoke_ok = ('id="screen-deck-list"' in stdout and 'id="card-table-body"' in stdout
                and 'id="add-card-form"' in stdout and 'id="start-review"' in stdout)
    console_lines = [ln for ln in stderr.splitlines() if "CONSOLE" in ln]
    bad_console = [ln for ln in console_lines if "Uncaught" in ln or "ERROR" in ln]
    print("== smoke: modified index.html over file:// ==")
    print("  page rendered:", smoke_ok)
    for ln in console_lines:
        print("  " + ln.strip()[:160])
    if not smoke_ok or bad_console:
        all_ok = False
        print("  FAIL | smoke test")

    # The mobile pass at a true 375x667 (iPhone SE/8 viewport), then
    # the desktop control at 1280x900.
    all_ok &= run_scenario("t10-mobile-deck-list", 375, 667)
    all_ok &= run_scenario("t10-mobile-deck-page", 375, 667)
    all_ok &= run_scenario("t10-mobile-review-loop", 375, 667)
    all_ok &= run_scenario("t10-desktop-table", 1280, 900)

    print("\n" + ("ALL SCENARIOS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()