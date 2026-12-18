#!/usr/bin/env python3
"""Task 03 verification harness: headless Chrome over file://.

Same pattern as the Task 02 harness: each scenario is a copy of the
repo's index.html with a test script injected before </body>. The test
script writes PASS/FAIL lines into a <pre> that --dump-dom +
--virtual-time-budget let us read back. Native dialogs are stubbed
inside the scenarios (confirm/prompt), so nothing ever blocks.

Acceptance criteria mapped:
  AC1 create + case-insensitive uniqueness  -> t1-create
  AC2 rename re-validates uniqueness        -> t2-rename
  AC3 delete asks confirmation              -> t3-delete
  AC4 empty state toggling                  -> t4-empty-state
  AC5 unique/stable ids + card counts       -> t1-create, t3-delete,
                                               t5 mirror round trip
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
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task03")
APP = os.path.join(REPO, "index.html")
WORK = os.path.join(SCRATCH, "harness")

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
    function deepEqual(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
    const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    const F = window.Flashr;
    if (!F) {
      results.push("FAIL | Flashr handle missing - app script did not run");
      finish();
      return;
    }
    const emptyEl = document.getElementById("deck-list-empty");
    const listEl = document.getElementById("deck-list");
    const banner = document.getElementById("data-error");
    function rows() { return Array.from(listEl.children); }
    function rowNames() { return rows().map((r) => r.querySelector(".deck-row-name").textContent); }
    function rowCounts() { return rows().map((r) => r.querySelector(".deck-row-count").textContent); }
    function stubDialogs() {
      const stub = { confirmCalls: [], promptCalls: [], confirmAnswer: true, promptAnswer: null };
      stub.realConfirm = window.confirm;
      stub.realPrompt = window.prompt;
      window.confirm = function (msg) { stub.confirmCalls.push(msg); return stub.confirmAnswer; };
      window.prompt = function (msg, def) { stub.promptCalls.push({ msg: msg, def: def }); return stub.promptAnswer; };
      return stub;
    }
    function restoreDialogs(stub) {
      window.confirm = stub.realConfirm;
      window.prompt = stub.realPrompt;
    }
    // Clean the dirty flag without downloading: stub the anchor click.
    function forceClean() {
      const realClick = HTMLAnchorElement.prototype.click;
      const realCreate = URL.createObjectURL;
      HTMLAnchorElement.prototype.click = function () {};
      URL.createObjectURL = function () { return "blob:stub"; };
      try { F.saveToFile(); } finally {
        HTMLAnchorElement.prototype.click = realClick;
        URL.createObjectURL = realCreate;
      }
    }
    const SAMPLE_WITH_CARDS = {
      version: 1,
      decks: [{ id: "d-bio", name: "Biology 101" }, { id: "d-chem", name: "Chemistry" }],
      cards: [
        { id: "c1", deckId: "d-bio", question: "Q1", answer: "A1" },
        { id: "c2", deckId: "d-bio", question: "Q2", answer: "A2" }
      ]
    };
"""

SCENARIOS = {}

# ---------------------------------------------------------------- AC1 ----
SCENARIOS["t1-create"] = r"""
    check("handle exposes deck ops",
      typeof F.createDeck === "function" && typeof F.renameDeck === "function" &&
      typeof F.deleteDeck === "function" && typeof F.makeId === "function" &&
      typeof F.renderDeckList === "function" && typeof F.countCardsInDeck === "function" &&
      typeof F.deckNameKey === "function" && typeof F.openDeck === "function");

    // AC5: crypto.randomUUID over file:// + fallback generator.
    const hasRandomUUID = typeof crypto.randomUUID === "function";
    check("crypto.randomUUID available over file://", hasRandomUUID,
      "isSecureContext=" + window.isSecureContext);
    check("makeId returns a UUID-shaped id", UUID_RE.test(F.makeId()), F.makeId());
    if (hasRandomUUID) {
      const real = crypto.randomUUID;
      crypto.randomUUID = function () { return "sentinel-uuid"; };
      check("makeId uses crypto.randomUUID when available", F.makeId() === "sentinel-uuid");
      crypto.randomUUID = real;
    }
    const realRUU = crypto.randomUUID;
    crypto.randomUUID = undefined;
    let fb1 = "", fb2 = "";
    try { fb1 = F.makeId(); fb2 = F.makeId(); } catch (e) { fb1 = "THREW: " + e; }
    check("fallback makeId works without randomUUID", UUID_RE.test(fb1), fb1);
    check("fallback ids are unique", fb1 !== fb2);
    crypto.randomUUID = realRUU;

    // AC4 (initial): empty state visible, no rows.
    check("starts empty: empty state visible, no rows",
      emptyEl.hidden === false && emptyEl.textContent === "No decks yet." &&
      rows().length === 0);

    // AC1: create with a unique name.
    const r1 = F.createDeck("Biology 101");
    check("createDeck ok", r1.ok === true && !!r1.deck);
    check("deck stored with trimmed name + UUID id",
      F.state.decks.length === 1 && F.state.decks[0].name === "Biology 101" &&
      UUID_RE.test(F.state.decks[0].id), F.state.decks[0].id);
    check("create marked dirty + mirrored + indicator",
      F.isDirty() === true &&
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state) &&
      document.getElementById("unsaved-indicator").hidden === false);
    check("row rendered with name + 0 cards; empty state hidden",
      rows().length === 1 && rowNames()[0] === "Biology 101" &&
      rowCounts()[0] === "0 cards" && emptyEl.hidden === true);

    // AC1: duplicates in any casing rejected (trim + case-insensitive).
    const r2 = F.createDeck("biology 101");
    check("exact-case duplicate rejected", r2.ok === false && /already exists/i.test(r2.error), r2.error);
    const r3 = F.createDeck(" BIOLOGY 101 ");
    check("case+space duplicate rejected", r3.ok === false && /already exists/i.test(r3.error), r3.error);
    check("rejected creates changed nothing",
      F.state.decks.length === 1 && rows().length === 1);
    check("deckNameKey rule: trim + casefold",
      F.deckNameKey("  Bio 101 ") === F.deckNameKey("BIO 101") &&
      F.deckNameKey(" BIO ") === "bio");

    // Different names are fine; ids unique.
    const r4 = F.createDeck("Chemistry");
    check("second unique deck created", r4.ok === true);
    check("ids are unique", F.state.decks[0].id !== F.state.decks[1].id);
    check("two rows rendered", rows().length === 2 &&
      deepEqual(rowNames(), ["Biology 101", "Chemistry"]));

    // Empty / whitespace-only names rejected.
    check("empty name rejected", F.createDeck("").ok === false);
    check("whitespace name rejected", F.createDeck("   ").ok === false);
    check("state still has exactly 2 decks", F.state.decks.length === 2);

    // UI path: the New deck form.
    const input = document.getElementById("new-deck-name");
    input.value = "Anatomy";
    document.getElementById("new-deck-submit").click();
    check("form submit creates the deck",
      F.state.decks.length === 3 && F.state.decks[2].name === "Anatomy");
    check("input cleared after successful create", input.value === "");
    input.value = " anatomy ";
    document.getElementById("new-deck-submit").click();
    check("form submit rejects duplicate (case-insensitive)",
      F.state.decks.length === 3);
    check("rejection surfaced in the error banner",
      banner.hidden === false && /already exists/i.test(banner.textContent),
      banner.textContent.slice(0, 60));
    finish();
"""

# ---------------------------------------------------------------- AC2 ----
SCENARIOS["t2-rename"] = r"""
    const bio = F.createDeck("Bio");
    const chem = F.createDeck("Chem");
    check("setup decks created", bio.ok === true && chem.ok === true);
    forceClean(); // start from a clean slate to watch dirty flags

    // Rename applies (trimmed) and re-renders.
    const r1 = F.renameDeck(bio.deck.id, "  Biology  ");
    check("rename ok", r1.ok === true);
    check("stored name is trimmed", F.state.decks[0].name === "Biology");
    check("row updated after rename", rowNames()[0] === "Biology");
    check("rename marked dirty + mirrored",
      F.isDirty() === true &&
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));

    // AC2: uniqueness re-validated under the same rules as create.
    const r2 = F.renameDeck(bio.deck.id, "CHEM");
    check("rename to case-insensitive duplicate rejected",
      r2.ok === false && /already exists/i.test(r2.error), r2.error);
    const r3 = F.renameDeck(bio.deck.id, " chem ");
    check("rename to trimmed duplicate rejected", r3.ok === false);
    check("name unchanged after rejected renames", F.state.decks[0].name === "Biology");
    check("rename to empty rejected", F.renameDeck(bio.deck.id, "   ").ok === false);
    check("rename of missing deck rejected", F.renameDeck("nope", "X").ok === false);

    // Self-exclusion: recasing your own deck is allowed.
    const r4 = F.renameDeck(bio.deck.id, "biology");
    check("renaming to own name in another casing allowed", r4.ok === true);
    check("name updated to new casing", F.state.decks[0].name === "biology");
    const r5 = F.renameDeck(chem.deck.id, "BIOLOGY");
    check("other deck cannot take that name now", r5.ok === false);

    // No-op rename (identical after trim) does not dirty the state.
    forceClean();
    const r6 = F.renameDeck(bio.deck.id, " biology ");
    check("no-op rename ok", r6.ok === true);
    check("no-op rename does not dirty", F.isDirty() === false);

    // Cards keep their deckId across renames (ids are stable).
    F.loadFromText(JSON.stringify(SAMPLE_WITH_CARDS));
    const before = JSON.stringify(F.state.cards);
    const rr = F.renameDeck("d-bio", "Biology V2");
    check("rename with cards ok", rr.ok === true);
    check("cards untouched by rename",
      JSON.stringify(F.state.cards) === before &&
      F.state.cards.every((c) => c.deckId === "d-bio"));
    check("card count still 2 after rename", F.countCardsInDeck("d-bio") === 2 &&
      rowCounts()[0] === "2 cards");

    // UI path: Rename button + prompt().
    const stub = stubDialogs();
    try {
      stub.promptAnswer = "Anatomy";
      rows()[0].querySelector('[data-action="rename"]').click();
      check("rename via UI applies the prompt answer",
        F.state.decks[0].name === "Anatomy" && stub.promptCalls.length === 1 &&
        stub.promptCalls[0].def === "Biology V2");

      stub.promptAnswer = null; // cancelled
      const nameBefore = F.state.decks[0].name;
      rows()[0].querySelector('[data-action="rename"]').click();
      check("cancelled prompt leaves the deck alone",
        F.state.decks[0].name === nameBefore);

      stub.promptAnswer = "Chemistry"; // duplicate (deck 2 is Chemistry)
      rows()[0].querySelector('[data-action="rename"]').click();
      check("duplicate via UI rejected with banner",
        F.state.decks[0].name === nameBefore &&
        banner.hidden === false && /already exists/i.test(banner.textContent));
    } finally {
      restoreDialogs(stub);
    }
    finish();
"""

# ---------------------------------------------------------------- AC3 ----
SCENARIOS["t3-delete"] = r"""
    const loaded = F.loadFromText(JSON.stringify(SAMPLE_WITH_CARDS));
    check("setup loaded", loaded.ok === true && rows().length === 2 &&
      rowCounts()[0] === "2 cards" && rowCounts()[1] === "0 cards");
    check("clean after load", F.isDirty() === false);

    const stub = stubDialogs();
    try {
      // Declined confirm: nothing happens, state stays clean.
      stub.confirmAnswer = false;
      const rd = F.deleteDeck("d-bio");
      check("declined delete returns cancelled", rd.ok === false && rd.cancelled === true);
      check("confirm asked before deleting", stub.confirmCalls.length === 1 &&
        /Biology 101/.test(stub.confirmCalls[0]), stub.confirmCalls[0]);
      check("confirm mentions the card count", /2 cards/.test(stub.confirmCalls[0]));
      check("deck + cards survive a declined delete",
        F.state.decks.length === 2 && F.state.cards.length === 2 && rows().length === 2);
      check("declined delete did not dirty", F.isDirty() === false);
      check("declined delete did not mirror a change",
        deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), SAMPLE_WITH_CARDS));

      // Accepted confirm: deck + its cards cascade away.
      stub.confirmAnswer = true;
      const rd2 = F.deleteDeck("d-bio");
      check("accepted delete ok", rd2.ok === true);
      check("deck removed", F.state.decks.length === 1 && F.state.decks[0].id === "d-chem");
      check("cards cascaded (only d-bio's removed)",
        F.state.cards.length === 0 && rowCounts()[0] === "0 cards");
      check("row removed, list re-rendered", rows().length === 1 && rowNames()[0] === "Chemistry");
      check("delete marked dirty + mirrored",
        F.isDirty() === true &&
        deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));

      // Deleting the last deck restores the empty state (AC4 tie-in).
      stub.confirmCalls.length = 0;
      const rd3 = F.deleteDeck("d-chem");
      check("deleting last deck ok", rd3.ok === true);
      check("empty state shown when no decks left",
        F.state.decks.length === 0 && emptyEl.hidden === false && rows().length === 0);
      check("empty-deck confirm does not mention cards",
        stub.confirmCalls.length === 1 && !/card/.test(stub.confirmCalls[0]),
        stub.confirmCalls[0]);

      // Missing deck: error, and confirm is never asked.
      stub.confirmCalls.length = 0;
      const rd4 = F.deleteDeck("nope");
      check("missing deck delete rejected", rd4.ok === false && !!rd4.error);
      check("no confirm for a missing deck", stub.confirmCalls.length === 0);
    } finally {
      restoreDialogs(stub);
    }

    // UI path: Delete button confirms through the stub.
    F.loadFromText(JSON.stringify(SAMPLE_WITH_CARDS));
    const stub2 = stubDialogs();
    try {
      stub2.confirmAnswer = false;
      rows()[0].querySelector('[data-action="delete"]').click();
      check("UI delete respects a declined confirm", F.state.decks.length === 2);
      stub2.confirmAnswer = true;
      rows()[0].querySelector('[data-action="delete"]').click();
      check("UI delete removes the deck on confirm",
        F.state.decks.length === 1 && rows().length === 1);
    } finally {
      restoreDialogs(stub2);
    }
    finish();
"""

# ---------------------------------------------------------------- AC4 ----
SCENARIOS["t4-empty-state"] = r"""
    check("empty on open: message visible", emptyEl.hidden === false &&
      emptyEl.textContent === "No decks yet." && rows().length === 0);

    F.createDeck("One");
    check("hidden once a deck exists", emptyEl.hidden === true && rows().length === 1);

    const stub = stubDialogs();
    try {
      stub.confirmAnswer = true;
      F.deleteDeck(F.state.decks[0].id);
    } finally { restoreDialogs(stub); }
    check("visible again after deleting the last deck",
      emptyEl.hidden === false && rows().length === 0);

    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "a", name: "Deck A" }, { id: "b", name: "Deck B" }],
      cards: [{ id: "c1", deckId: "a", question: "Q", answer: "A" }]
    }));
    check("hidden after loading decks; counts correct (1 card / 0 cards)",
      emptyEl.hidden === true && rows().length === 2 &&
      deepEqual(rowNames(), ["Deck A", "Deck B"]) &&
      deepEqual(rowCounts(), ["1 card", "0 cards"]));

    F.loadFromText(JSON.stringify({ version: 1, decks: [], cards: [] }));
    check("visible after loading an empty file",
      emptyEl.hidden === false && rows().length === 0);

    // A failed load must not disturb the empty state.
    const bad = F.loadFromText("{ oops");
    check("failed load leaves empty state alone",
      bad.ok === false && emptyEl.hidden === false && rows().length === 0);
    finish();
"""

# ------------------------------------------- AC5: mirror round trip ----
SCENARIOS["t5a-mutate"] = r"""
    // Create two decks, delete one — all through the ops (mutate path).
    const a = F.createDeck("Persisted A");
    const b = F.createDeck("Persisted B");
    check("created two decks", a.ok === true && b.ok === true && F.state.decks.length === 2);
    const stub = stubDialogs();
    try { stub.confirmAnswer = true; F.deleteDeck(b.deck.id); }
    finally { restoreDialogs(stub); }
    check("deleted one deck", F.state.decks.length === 1 && F.isDirty() === true);
    check("mirror holds the final state",
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));
    check("rows rendered before reload", rows().length === 1 &&
      rowNames()[0] === "Persisted A");
    // Share the surviving deck's id with load 2 via a separate key, so
    // t5b can prove the id is stable across the round trip.
    window.localStorage.setItem("task03.expectedDeckId", F.state.decks[0].id);
    finish();
"""

SCENARIOS["t5b-restore"] = r"""
    check("deck restored from the mirror on reopen",
      F.state.decks.length === 1 && F.state.decks[0].name === "Persisted A");
    check("opened clean (restore counts as a load)",
      F.isDirty() === false &&
      document.getElementById("unsaved-indicator").hidden === true);
    check("deck row rendered on reopen", rows().length === 1 &&
      rowNames()[0] === "Persisted A" && rowCounts()[0] === "0 cards");
    check("empty state hidden on reopen", emptyEl.hidden === true);
    check("id survived the round trip (stable)",
      F.state.decks[0].id === window.localStorage.getItem("task03.expectedDeckId") &&
      UUID_RE.test(F.state.decks[0].id), F.state.decks[0].id);
    finish();
"""

# ------------------------------------------------- open navigation ----
# Was "t6-open-placeholder": it asserted Task 03's honest placeholder
# ("Opening a deck arrives in Task 04."). Task 04 replaced that
# placeholder with real navigation, so this scenario now asserts the
# Task 04 behavior instead (deep navigation/card coverage lives in the
# flashr-task04 harness).
SCENARIOS["t6-open-navigation"] = r"""
    F.createDeck("Placeholder");
    forceClean(); // so any mutation caused by Open is observable
    const stub = stubDialogs();
    try {
      rows()[0].querySelector('[data-action="open"]').click();
    } finally { restoreDialogs(stub); }
    check("Open click navigates to the deck page",
      document.getElementById("screen-deck-page").classList.contains("is-active") &&
      !document.getElementById("screen-deck-list").classList.contains("is-active"));
    check("the deck page title shows the deck name",
      document.getElementById("deck-page-title").textContent === "Placeholder");
    check("Open mutates nothing (state stays clean)",
      F.state.decks.length === 1 && F.isDirty() === false);
    // Back returns to the deck list.
    document.getElementById("deck-page-back").click();
    check("Back returns to the deck list",
      document.getElementById("screen-deck-list").classList.contains("is-active") &&
      !document.getElementById("screen-deck-page").classList.contains("is-active"));
    // Open on a deck whose row is gone is safe (no throw, no navigate).
    const opened = F.openDeck("nope");
    check("Open on a missing deck does not throw and returns false",
      opened === false &&
      document.getElementById("screen-deck-list").classList.contains("is-active"));
    finish();
"""


def build(name):
    html = APP_HTML
    inject = "<script>\n(function () {\n" + PREAMBLE + SCENARIOS[name] + "\n})();\n</script>\n</body>"
    assert html.count("</body>") == 1
    html = html.replace("</body>", inject, 1)
    path = os.path.join(WORK, name + ".html")
    open(path, "w", encoding="utf-8").write(html)
    return path


def run_chrome(page_path, profile_dir, extra=()):
    cmd = [CHROME, "--headless", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", f"--user-data-dir={profile_dir}",
           "--virtual-time-budget=20000", *extra, "--dump-dom",
           "file://" + page_path]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.stdout, p.stderr


def parse_results(stdout):
    m = re.search(r'test-results">TESTRESULTS\n(.*?)\nEND-TESTRESULTS', stdout, re.S)
    if not m:
        return None
    return [ln for ln in m.group(1).splitlines() if ln.strip()]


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


def main():
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK)
    all_ok = True

    # Smoke: the untouched repo file renders over file:// with no console errors.
    stdout, stderr = run_chrome(APP, os.path.join(WORK, "profile-smoke"),
                                extra=("--enable-logging=stderr",))
    smoke_ok = ('id="screen-deck-list"' in stdout and 'id="deck-list-empty"' in stdout
                and 'id="new-deck-form"' in stdout)
    console_lines = [ln for ln in stderr.splitlines() if "CONSOLE" in ln]
    bad_console = [ln for ln in console_lines if "Uncaught" in ln or "ERROR" in ln]
    print("== smoke: untouched index.html over file:// ==")
    print("  page rendered:", smoke_ok)
    for ln in console_lines:
        print("  " + ln.strip()[:160])
    if not smoke_ok or bad_console:
        all_ok = False
        print("  FAIL | smoke test")

    # Independent scenarios (each gets a fresh profile).
    for name in ["t1-create", "t2-rename", "t3-delete", "t4-empty-state",
                 "t6-open-navigation"]:
        page = build(name)
        stdout, _ = run_chrome(page, os.path.join(WORK, f"profile-{name}"))
        all_ok &= report(name, parse_results(stdout))

    # Two page loads sharing one profile: deck ops in load 1, mirror
    # restore + render in load 2 (AC5 persistence integration).
    p5 = os.path.join(WORK, "profile-t5")
    stdout, _ = run_chrome(build("t5a-mutate"), p5)
    all_ok &= report("t5a-mutate (load 1)", parse_results(stdout))
    stdout, _ = run_chrome(build("t5b-restore"), p5)
    all_ok &= report("t5b-restore (load 2, same profile)", parse_results(stdout))

    print("\n" + ("ALL SCENARIOS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()