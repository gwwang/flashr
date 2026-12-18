#!/usr/bin/env python3
"""Task 05 verification harness: headless Chrome over file://.

Same pattern as the Task 02/03/04 harnesses: each scenario is a copy
of the repo's index.html with a test script injected before </body>.
The test script writes PASS/FAIL lines into a <pre> that --dump-dom +
--virtual-time-budget let us read back.

Acceptance criteria mapped:
  AC1 start review -> Fisher-Yates Shuffle; order differs across
      sessions; every card appears exactly once per session
                                          -> t1-start-shuffle
  AC2 flip reveals the answer side; the
      question shows first                -> t2-flip
  AC3 Got it / Missed it advances; verdict
      is the reviewer's (no correctness
      checking); tally counts correctly   -> t3-grade-tally
  AC4 done screen shows the Tally; Tally
      not persisted after reload; the
      Session never touches persistent
      state / the mirror / dirty flag     -> t4a-persistence,
                                             t4b-after-reload
  AC5 keyboard shortcuts throughout the
      loop (space/enter = flip, 1/2 and
      arrows = grade)                     -> t5-keyboard
  (integration) Shuffle button reshuffles
      the current session; End session
      discards without a Tally            -> t6-shuffle-end
  (lifecycle) a load mid-session ends the
      Session without a Tally             -> t7-load-mid-session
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
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task05")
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
    const F = window.Flashr;
    if (!F) {
      results.push("FAIL | Flashr handle missing - app script did not run");
      finish();
      return;
    }

    // ---- Task 05 helpers ----

    // A fixed fixture: 6 cards in d-bio, 1 in d-chem, 1 empty deck.
    const SAMPLE6 = {
      version: 1,
      decks: [
        { id: "d-bio", name: "Biology 101" },
        { id: "d-chem", name: "Chemistry" },
        { id: "d-empty", name: "Empty Deck" }
      ],
      cards: [
        { id: "c1", deckId: "d-bio", question: "Q1", answer: "A1" },
        { id: "c2", deckId: "d-bio", question: "Q2", answer: "A2" },
        { id: "c3", deckId: "d-bio", question: "Q3", answer: "A3" },
        { id: "c4", deckId: "d-bio", question: "Q4", answer: "A4" },
        { id: "c5", deckId: "d-bio", question: "Q5", answer: "A5" },
        { id: "c6", deckId: "d-bio", question: "Q6", answer: "A6" },
        { id: "c7", deckId: "d-chem", question: "Q7", answer: "A7" }
      ]
    };
    const BIO_IDS = ["c1", "c2", "c3", "c4", "c5", "c6"];

    function loadSample() {
      const r = F.loadFromText(JSON.stringify(SAMPLE6));
      check("fixture loads", r.ok === true);
    }

    /** True when `order` is a permutation of `ids` (each exactly once). */
    function isPermutation(order, ids) {
      if (!Array.isArray(order) || order.length !== ids.length) return false;
      const seen = new Set();
      for (const id of order) {
        if (seen.has(id)) return false;
        seen.add(id);
      }
      return ids.every((id) => seen.has(id));
    }

    /** Which screen is active, or null. */
    function activeScreen() {
      const map = [
        ["deck-list", "screen-deck-list"],
        ["deck-page", "screen-deck-page"],
        ["review", "screen-review"]
      ];
      for (const [name, id] of map) {
        const el = document.getElementById(id);
        if (el && el.classList.contains("is-active")) return name;
      }
      return null;
    }

    /** Dispatch a keydown at document.body (the "nothing focused" case). */
    function keydown(key, opts) {
      const ev = new KeyboardEvent("keydown",
        Object.assign({ key: key, bubbles: true, cancelable: true }, opts || {}));
      document.body.dispatchEvent(ev);
      return ev;
    }

    function reviewRootText() {
      const el = document.getElementById("review-root");
      return el ? el.textContent : "";
    }
"""

SCENARIOS = {}

# ---------------------------------------------------------------- AC1 ----
SCENARIOS["t1-start-shuffle"] = r"""
    check("handle exposes review ops",
      typeof F.startReviewSession === "function" && typeof F.reviewFlip === "function" &&
      typeof F.reviewGrade === "function" && typeof F.reviewShuffle === "function" &&
      typeof F.endReviewSession === "function" && typeof F.getReviewSession === "function" &&
      typeof F.getReviewTally === "function" && typeof F.shuffleArray === "function");

    loadSample();
    const stateAfterLoad = JSON.stringify(F.state);

    // Start review button on the deck page: enabled with cards,
    // disabled on an empty deck (design decision: honest refusal).
    F.openDeck("d-bio");
    check("Start review enabled when the deck has cards",
      document.getElementById("start-review").disabled === false);
    F.openDeck("d-empty");
    check("Start review disabled on an empty deck",
      document.getElementById("start-review").disabled === true);
    document.getElementById("start-review").click(); // disabled: fires nothing
    check("disabled button starts no session", F.getReviewSession() === null);

    F.openDeck("d-bio");
    document.getElementById("start-review").click();
    const s0 = F.getReviewSession();
    check("button starts a session on the open deck",
      s0 !== null && s0.deckId === "d-bio" && s0.deckName === "Biology 101");
    check("review screen is active", activeScreen() === "review");
    check("session shows deck name + progress",
      document.querySelector(".review-deck").textContent === "Biology 101" &&
      document.getElementById("review-progress").textContent === "Card 1 of 6");
    check("fresh session: index 0, unflipped, empty tally",
      s0.index === 0 && s0.flipped === false && s0.done === false &&
      s0.gotIt === 0 && s0.missed === 0);
    check("session order is a permutation of the deck's cards",
      isPermutation(s0.order, BIO_IDS), s0.order.join(","));

    // Refusals: empty deck and missing deck. A refusal must not clobber
    // a running session either.
    const re = F.startReviewSession("d-empty");
    check("empty deck refuses a session", re.ok === false && /no cards/i.test(re.error), re.error);
    check("refusal leaves the running session intact",
      F.getReviewSession() !== null && F.getReviewSession().deckId === "d-bio");
    const rn = F.startReviewSession("no-such-deck");
    check("missing deck refuses a session", rn.ok === false && /no longer exists/i.test(rn.error), rn.error);

    // Starting a session while one runs replaces it (Start review always
    // begins a fresh session).
    const r2 = F.startReviewSession("d-chem");
    check("starting another deck's session replaces the old one",
      r2.ok === true && F.getReviewSession().deckId === "d-chem" &&
      F.getReviewSession().order.length === 1);

    // AC1: shuffle across sessions — 12 sessions on the same fixed card
    // set. Every order must be a permutation (each card exactly once),
    // and orders must differ across sessions. One run proves nothing;
    // 12 identical orders out of 6! possible ones would be a miracle
    // (p ~ 1e-32), so >= 2 distinct orders is a sound Fisher-Yates check.
    const orders = [];
    let allPerm = true;
    for (let i = 0; i < 12; i++) {
      const r = F.startReviewSession("d-bio");
      if (r.ok !== true) { allPerm = false; break; }
      const order = F.getReviewSession().order;
      if (!isPermutation(order, BIO_IDS)) { allPerm = false; break; }
      orders.push(order.join(","));
    }
    check("12 sessions all start", allPerm && orders.length === 12);
    check("every session order has each card exactly once", allPerm);
    const distinct = new Set(orders);
    check("shuffled orders differ across sessions",
      distinct.size >= 2, "distinct orders: " + distinct.size + "/12");

    // shuffleArray itself: in place, permutation-preserving.
    let saOk = true;
    for (let i = 0; i < 50; i++) {
      const a = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
      const ret = F.shuffleArray(a);
      if (ret !== a) { saOk = false; break; } // same array, shuffled in place
      if (!isPermutation(a.map(String),
          ["1","2","3","4","5","6","7","8","9","10"])) { saOk = false; break; }
    }
    check("shuffleArray shuffles in place and permutes", saOk);

    // No stored order: all of that left persistent data untouched.
    F.endReviewSession();
    check("sessions never touched state", JSON.stringify(F.state) === stateAfterLoad);
    check("sessions never dirtied the data", F.isDirty() === false);
    check("mirror untouched by sessions",
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));
"""

# ---------------------------------------------------------------- AC2 ----
SCENARIOS["t2-flip"] = r"""
    loadSample();
    F.openDeck("d-bio");
    document.getElementById("start-review").click();
    const s = F.getReviewSession();
    const firstCard = F.findCard(s.order[0]);

    // Question side first; the answer is nowhere in the review UI.
    check("card side label says Question",
      document.getElementById("review-card-side").textContent === "Question");
    check("question text is shown",
      document.getElementById("review-card-text").textContent === firstCard.question);
    check("answer is not revealed before the flip",
      reviewRootText().indexOf(firstCard.answer) === -1);
    check("Flip button exists; verdict buttons do not",
      document.getElementById("review-btn-flip") !== null &&
      document.getElementById("review-btn-got-it") === null &&
      document.getElementById("review-btn-missed-it") === null);
    check("hint points at the flip keys",
      /Space or Enter to flip/.test(reviewRootText()));

    // Flip via the button.
    document.getElementById("review-btn-flip").click();
    check("flip reveals the Answer side",
      document.getElementById("review-card-side").textContent === "Answer" &&
      document.getElementById("review-card-text").textContent === firstCard.answer);
    check("question is gone after the flip",
      reviewRootText().indexOf(firstCard.question) === -1);
    check("verdict buttons appear; Flip is gone",
      document.getElementById("review-btn-got-it") !== null &&
      document.getElementById("review-btn-missed-it") !== null &&
      document.getElementById("review-btn-flip") === null);

    // Flipping twice is a no-op (the card stays on the answer side).
    check("reviewFlip is false when already flipped", F.reviewFlip() === false);
    check("still on the answer side",
      document.getElementById("review-card-side").textContent === "Answer");

    // Grading before the flip is refused (design decision: no grading of
    // unflipped cards). Advance one card via the API and check the next
    // card starts unflipped with its question showing.
    F.reviewGrade("got-it");
    const s1 = F.getReviewSession();
    check("grading advanced to the next card", s1.index === 1 && s1.flipped === false);
    const secondCard = F.findCard(s1.order[1]);
    check("next card shows its question, unflipped",
      document.getElementById("review-card-side").textContent === "Question" &&
      document.getElementById("review-card-text").textContent === secondCard.question);
    check("progress advanced",
      document.getElementById("review-progress").textContent === "Card 2 of 6");

    // Direct API refusals.
    const g0 = F.reviewGrade("got-it"); // unflipped
    check("grading before the flip is refused",
      g0.ok === false && /flip/i.test(g0.error), g0.error);
    F.reviewFlip();
    const g1 = F.reviewGrade("maybe");
    check("only got-it / missed-it are verdicts",
      g1.ok === false && /got-it/.test(g1.error), g1.error);
    check("refused grades changed nothing",
      F.getReviewTally().gotIt === 1 && F.getReviewTally().missed === 0 &&
      F.getReviewSession().index === 1);
"""

# ---------------------------------------------------------------- AC3 ----
SCENARIOS["t3-grade-tally"] = r"""
    loadSample();
    F.startReviewSession("d-bio");

    // Grade all six cards with a known mix: 4 got it, 2 missed it.
    const plan = ["got-it", "missed-it", "got-it", "got-it", "missed-it", "got-it"];
    const order = F.getReviewSession().order;
    let i = 0;
    for (const outcome of plan) {
      F.reviewFlip();
      const r = F.reviewGrade(outcome);
      const snap = F.getReviewSession();
      if (r.ok !== true || snap.index !== i + 1) {
        check("grade " + (i + 1) + " advanced the session", false,
          JSON.stringify(r) + " index=" + snap.index);
        break;
      }
      i++;
    }
    check("all six cards graded in order", i === 6);
    check("graded cards are the shuffled order",
      F.getReviewSession().done === true);
    check("tally counts the verdicts",
      deepEqual(F.getReviewTally(), { gotIt: 4, missed: 2 }),
      JSON.stringify(F.getReviewTally()));

    // Done screen: the Tally, once, in the PLAN.md format.
    check("done screen is rendered",
      document.getElementById("review-done") !== null &&
      /Session done/.test(reviewRootText()));
    check("done screen tally reads '4 got it · 2 missed'",
      document.getElementById("review-tally") !== null &&
      document.getElementById("review-tally").textContent === "4 got it · 2 missed",
      document.getElementById("review-tally") ? document.getElementById("review-tally").textContent : "missing");
    check("no card UI on the done screen",
      document.getElementById("review-card") === null &&
      document.getElementById("review-btn-flip") === null);

    // Grading on the done screen is refused.
    const gd = F.reviewGrade("got-it");
    check("grading on the done screen is refused", gd.ok === false);
    check("tally unchanged after the refusal",
      deepEqual(F.getReviewTally(), { gotIt: 4, missed: 2 }));

    // Leaving the done screen forgets the Tally (shown once, then gone).
    document.getElementById("review-btn-back").click();
    check("Back to deck returns to the deck page", activeScreen() === "deck-page");
    check("the Tally is forgotten after leaving",
      F.getReviewSession() === null && F.getReviewTally() === null);
    check("no tally anywhere in the DOM",
      !document.getElementById("review-tally") &&
      reviewRootText().indexOf("got it") === -1);
    check("deck page is back to normal",
      document.getElementById("deck-page-title").textContent === "Biology 101" &&
      document.getElementById("start-review").disabled === false);
"""

# ---------------------------------------------------------------- AC4 ----
SCENARIOS["t4a-persistence"] = r"""
    loadSample();
    const stateBefore = JSON.stringify(F.state);
    const mirrorBefore = window.localStorage.getItem(F.STORAGE_KEY);
    check("clean start after load", F.isDirty() === false);

    // Run a full session end to end (UI-level: buttons, not API).
    F.openDeck("d-bio");
    document.getElementById("start-review").click();
    const plan = ["got-it", "missed-it", "got-it", "got-it", "missed-it", "got-it"];
    for (const outcome of plan) {
      document.getElementById("review-btn-flip").click();
      document.getElementById(outcome === "got-it" ? "review-btn-got-it" : "review-btn-missed-it").click();
    }
    check("session completed via the UI", F.getReviewSession().done === true);

    // The hard rule: reviewing never touches persistent data.
    check("state untouched by the whole session",
      JSON.stringify(F.state) === stateBefore);
    check("dirty flag never set by reviewing", F.isDirty() === false);
    check("unsaved-changes indicator stayed hidden",
      document.getElementById("unsaved-indicator").hidden === true);
    check("localStorage mirror untouched",
      window.localStorage.getItem(F.STORAGE_KEY) === mirrorBefore);
    const storageKeys = Object.keys(window.localStorage);
    check("no session/tally keys in storage",
      !storageKeys.some((k) => /session|tally|review/i.test(k)),
      storageKeys.join(","));
    check("mirror holds exactly the state",
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));
    check("done screen shows the tally",
      document.getElementById("review-tally").textContent === "4 got it · 2 missed");
"""

SCENARIOS["t4b-after-reload"] = r"""
    // Same profile as t4a: the page reloads after a completed session.
    check("no session survives a reload", F.getReviewSession() === null);
    check("no tally survives a reload", F.getReviewTally() === null);
    check("no tally element in the DOM",
      !document.getElementById("review-tally"));
    check("review screen shows the honest placeholder",
      /No Session running/.test(reviewRootText()));
    check("deck data intact after reload",
      F.countCardsInDeck("d-bio") === 6 && F.state.decks.length === 3);
    check("opens clean", F.isDirty() === false);
"""

# ---------------------------------------------------------------- AC5 ----
SCENARIOS["t5-keyboard"] = r"""
    loadSample();

    // Keys are inert without a session.
    const evNone = keydown(" ");
    const evNone2 = keydown("1");
    check("keys are inert without a session",
      F.getReviewSession() === null &&
      evNone.defaultPrevented === false && evNone2.defaultPrevented === false);

    F.openDeck("d-bio");
    document.getElementById("start-review").click();
    const first = F.getReviewSession().order[0];

    // Space flips (and cancels the page-scroll default).
    const evSpace = keydown(" ");
    check("space flips the card",
      evSpace.defaultPrevented === true && F.getReviewSession().flipped === true);
    check("answer side shows after the space flip",
      document.getElementById("review-card-side").textContent === "Answer" &&
      document.getElementById("review-card-text").textContent === F.findCard(first).answer);

    // 1 = Got it.
    const ev1 = keydown("1");
    check("1 grades Got it after the flip",
      ev1.defaultPrevented === true && F.getReviewTally().gotIt === 1 &&
      F.getReviewSession().index === 1 && F.getReviewSession().flipped === false);

    // Card 2: grading keys before the flip do nothing.
    const ev2early = keydown("2");
    check("2 before the flip is inert",
      ev2early.defaultPrevented === false && F.getReviewTally().missed === 0 &&
      F.getReviewSession().index === 1);
    check("card 2 shows its question",
      document.getElementById("review-card-side").textContent === "Question" &&
      document.getElementById("review-progress").textContent === "Card 2 of 6");

    // Enter flips; ArrowLeft = Got it (Bug 08: arrows follow the
    // [Got it] [Missed it] button order, left to right).
    const evEnter = keydown("Enter");
    check("enter flips the card",
      evEnter.defaultPrevented === true && F.getReviewSession().flipped === true);
    const evLeft = keydown("ArrowLeft");
    check("ArrowLeft grades Got it",
      evLeft.defaultPrevented === true && F.getReviewTally().gotIt === 2 &&
      F.getReviewSession().index === 2);

    // ArrowRight = Missed it (flip card 3 with space first).
    keydown(" ");
    const evRight = keydown("ArrowRight");
    check("ArrowRight grades Missed it",
      evRight.defaultPrevented === true && F.getReviewTally().missed === 1 &&
      F.getReviewSession().index === 3);

    // Modifier keys are left alone (browser shortcuts keep working).
    keydown(" "); // flip card 4
    const evCtrl = keydown("ArrowRight", { ctrlKey: true });
    check("Ctrl+Arrow is ignored by the loop",
      evCtrl.defaultPrevented === false && F.getReviewTally().gotIt === 2 &&
      F.getReviewSession().index === 3);

    // A keydown on a focused control is native behavior's business.
    const btn = document.getElementById("review-btn-got-it"); // card 4 is flipped
    const evBtn = new KeyboardEvent("keydown", { key: "1", bubbles: true, cancelable: true });
    btn.dispatchEvent(evBtn);
    check("keys on a focused button do not double-fire",
      evBtn.defaultPrevented === false && F.getReviewTally().gotIt === 2);

    // Finish the session; keys go inert on the done screen.
    while (!F.getReviewSession().done) {
      F.reviewFlip();
      F.reviewGrade("got-it");
    }
    check("session finished: 5 got / 1 missed",
      F.getReviewSession().done === true &&
      document.getElementById("review-tally").textContent === "5 got it · 1 missed");
    const evDone = keydown("1");
    check("keys are inert on the done screen",
      evDone.defaultPrevented === false && F.getReviewTally().gotIt === 5);
"""

# ------------------------------------------------------- integration ----
SCENARIOS["t6-shuffle-end"] = r"""
    loadSample();
    const stateBefore = JSON.stringify(F.state);
    F.openDeck("d-bio");
    document.getElementById("start-review").click();
    const order0 = F.getReviewSession().order.slice();

    // Grade card 1, then reshuffle: the graded prefix must survive and
    // the remaining cards must be the same set, in a new order.
    F.reviewFlip();
    F.reviewGrade("got-it");
    document.getElementById("review-btn-shuffle").click();
    const s2 = F.getReviewSession();
    check("Shuffle keeps the graded prefix",
      s2.order.slice(0, 1).join(",") === order0.slice(0, 1).join(","));
    check("Shuffle keeps the same remaining cards",
      isPermutation(s2.order.slice(1), order0.slice(1)),
      s2.order.slice(1).join(","));
    check("Shuffle keeps index + verdicts, resets the flip",
      s2.index === 1 && s2.gotIt === 1 && s2.missed === 0 && s2.flipped === false);

    // Repeated shuffles of 5 remaining cards eventually differ.
    const remainders = new Set();
    for (let i = 0; i < 10; i++) {
      document.getElementById("review-btn-shuffle").click();
      remainders.add(F.getReviewSession().order.slice(1).join(","));
    }
    check("repeated Shuffles produce different remainders",
      remainders.size >= 2, "distinct: " + remainders.size + "/10");
    check("shuffling never touched persistent data",
      JSON.stringify(F.state) === stateBefore && F.isDirty() === false);

    // End session: back to the deck page, no Tally anywhere.
    document.getElementById("review-btn-end").click();
    check("End session returns to the deck page", activeScreen() === "deck-page");
    check("End session discards the session + tally",
      F.getReviewSession() === null && F.getReviewTally() === null);
    check("early end shows no done screen / tally",
      !document.getElementById("review-tally") &&
      reviewRootText().indexOf("got it") === -1);
    check("data still clean after ending",
      JSON.stringify(F.state) === stateBefore && F.isDirty() === false);
    check("ending with no session is a no-op", F.endReviewSession() === false);
"""

# ------------------------------------------------- session lifecycle ----
SCENARIOS["t7-load-mid-session"] = r"""
    loadSample();
    F.startReviewSession("d-bio");
    F.reviewFlip();
    F.reviewGrade("got-it");
    check("session running before the load", F.getReviewSession() !== null &&
      F.getReviewTally().gotIt === 1);

    // A load replaces the world the Session was built on: its Card ids
    // and even its deck may no longer exist, so the load ends the
    // Session — without a Tally.
    const r = F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d-new", name: "New Deck" }],
      cards: [{ id: "n1", deckId: "d-new", question: "NQ", answer: "NA" }]
    }));
    check("load succeeds", r.ok === true);
    check("the running session was ended by the load",
      F.getReviewSession() === null);
    check("no tally survives a mid-session load",
      F.getReviewTally() === null);
    check("review screen reset to its placeholder",
      /No Session running/.test(reviewRootText()));
    check("state is the loaded one",
      F.state.decks.length === 1 && F.state.decks[0].id === "d-new" &&
      F.state.cards.length === 1);

    // The new data works normally: a session starts and completes on it.
    F.openDeck("d-new");
    document.getElementById("start-review").click();
    check("fresh session on the loaded deck",
      F.getReviewSession() !== null && F.getReviewSession().deckId === "d-new");
    F.reviewFlip();
    F.reviewGrade("missed-it");
    check("done screen on the loaded deck",
      document.getElementById("review-tally").textContent === "0 got it · 1 missed");
"""


def build(name):
    html = APP_HTML
    inject = ("<script>\n(function () {\n" + PREAMBLE + SCENARIOS[name]
              + "\n    finish();\n})();\n</script>\n</body>")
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

    # Smoke: the untouched repo file renders over file:// with no console
    # errors, and the Task 05 hooks are present.
    stdout, stderr = run_chrome(APP, os.path.join(WORK, "profile-smoke"),
                                extra=("--enable-logging=stderr",))
    smoke_ok = ('id="screen-review"' in stdout and 'id="review-root"' in stdout
                and 'id="start-review"' in stdout)
    console_lines = [ln for ln in stderr.splitlines() if "CONSOLE" in ln]
    bad_console = [ln for ln in console_lines if "Uncaught" in ln or "ERROR" in ln]
    print("== smoke: untouched index.html over file:// ==")
    print("  page rendered with Task 05 hooks:", smoke_ok)
    for ln in console_lines:
        print("  " + ln.strip()[:160])
    if not smoke_ok or bad_console:
        all_ok = False
        print("  FAIL | smoke test")

    # Independent scenarios (each gets a fresh profile).
    for name in ["t1-start-shuffle", "t2-flip", "t3-grade-tally",
                 "t5-keyboard", "t6-shuffle-end", "t7-load-mid-session"]:
        page = build(name)
        stdout, _ = run_chrome(page, os.path.join(WORK, f"profile-{name}"))
        all_ok &= report(name, parse_results(stdout))

    # Two page loads sharing one profile: a full session in load 1, then
    # reload in load 2 — the Tally must not survive (AC4).
    p4 = os.path.join(WORK, "profile-t4")
    stdout, _ = run_chrome(build("t4a-persistence"), p4)
    all_ok &= report("t4a-persistence (load 1)", parse_results(stdout))
    stdout, _ = run_chrome(build("t4b-after-reload"), p4)
    all_ok &= report("t4b-after-reload (load 2, same profile)", parse_results(stdout))

    print("\n" + ("ALL SCENARIOS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
