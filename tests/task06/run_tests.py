#!/usr/bin/env python3
"""Task 06 verification harness — coordinator-led ship-it walkthrough.

One continuous user journey over file:// in headless Chrome, with
console-error capture, across two page loads sharing one profile
(simulating a reload):

  load 1 (fresh profile): deck CRUD (uniqueness re-check) -> card
    CRUD + move -> two full review Sessions with tallies -> deck
    delete cascade -> Save to file (capture blob) -> final mutation
    (dirty + indicator) -> zero console errors.

  load 2 (same profile): mirror restore on open -> clear mirror ->
    Load the saved JSON back -> data restored -> zero console errors.

Each load is a copy of the repo's index.html with a test script
appended before </body>. Results come back via --dump-dom.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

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
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task06")
APP = os.path.join(REPO, "index.html")
WORK = os.path.join(SCRATCH, "harness")

APP_HTML = open(APP, encoding="utf-8").read()

PREAMBLE = r"""
    const results = [];
    function check(name, cond, extra) {
      results.push((cond ? "PASS" : "FAIL") + " | " + name + (extra ? " | " + extra : ""));
    }
    function finish(extraBlocks) {
      const pre = document.createElement("pre");
      pre.id = "test-results";
      pre.textContent = "TESTRESULTS" + String.fromCharCode(10) + results.join(String.fromCharCode(10)) + String.fromCharCode(10) + "END-TESTRESULTS";
      document.body.appendChild(pre);
      for (const [id, text] of (extraBlocks || [])) {
        const el = document.createElement("pre");
        el.id = id;
        el.textContent = text;
        document.body.appendChild(el);
      }
    }
    function deepEqual(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
    const F = window.Flashr;
    if (!F) {
      results.push("FAIL | Flashr handle missing - app script did not run");
      finish();
      throw new Error("no handle");
    }
    // ---- console-error capture (task-06 criterion: no console errors) ----
    const consoleErrors = [];
    const origConsoleError = console.error;
    console.error = function (...args) {
      consoleErrors.push(args.map(String).join(" "));
      origConsoleError.apply(console, args);
    };
    window.addEventListener("error", (e) => consoleErrors.push("window error: " + e.message));
    window.addEventListener("unhandledrejection", (e) => consoleErrors.push("unhandledrejection: " + String(e.reason)));
    // Destructive actions are driven programmatically: auto-confirm.
    window.confirm = () => true;
    window.prompt = () => "stubbed";
"""

LOAD1 = r"""
    // ---------- 1. Deck management (re-check of Task 03 rules) ----------
    const bio = F.createDeck("Biology 101");
    check("create deck Biology 101", bio.ok === true, bio.error || "");
    const bioId = bio.deck.id;
    const dup = F.createDeck("biology 101 ");
    check("case+space duplicate rejected", dup.ok === false);
    const chem = F.createDeck("Chem");
    check("create deck Chem", chem.ok === true);
    const chemId = chem.deck.id;
    const badRename = F.renameDeck(chemId, "BIOLOGY 101 ");
    check("rename to case-insensitive duplicate rejected", badRename.ok === false);
    check("deck list shows 2 decks", document.querySelectorAll("#deck-list > li").length === 2);

    // ---------- 2. Card management on the deck page ----------
    F.openDeck(bioId);
    check("deck page open, title = deck name",
      document.getElementById("deck-page-title").textContent.includes("Biology 101"));
    const noQ = F.createCard(bioId, "", "answer");
    check("empty question rejected", noQ.ok === false);
    const wsA = F.createCard(bioId, "question", "   ");
    check("whitespace-only answer rejected", wsA.ok === false);
    const c1 = F.createCard(bioId, "What is a cell?", "The basic unit of life.");
    const c2 = F.createCard(bioId, "What is DNA?", "The genetic material.");
    const c3 = F.createCard(bioId, "What is ATP?", "The energy currency.");
    const c4 = F.createCard(bioId, "What is osmosis?", "Passive water transport.");
    check("4 cards created", c1.ok && c2.ok && c3.ok && c4.ok);
    const edited = F.updateCard(c1.card.id, { answer: "The basic unit of life. (edited)" });
    check("card edit applies", edited.ok === true && F.findCard(c1.card.id).answer.includes("(edited)"));
    const moved = F.moveCard(c3.card.id, chemId);
    check("card moved to Chem", moved.ok === true && F.findCard(c3.card.id).deckId === chemId);
    const removed = F.deleteCard(c2.card.id);
    check("card deleted", removed.ok === true && F.findCard(c2.card.id) === null);
    F.backToDeckList();
    check("counts after card ops: Bio=2, Chem=1",
      F.countCardsInDeck(bioId) === 2 && F.countCardsInDeck(chemId) === 1);

    // ---------- 3. Review Session on Chem (1 card) ----------
    F.openDeck(chemId);
    const s1 = F.startReviewSession(chemId);
    check("session starts on Chem", s1.ok === true, s1.error || "");
    check("answer hidden before flip",
      !document.getElementById("screen-review").textContent.includes(F.findCard(c3.card.id).answer));
    F.reviewFlip();
    F.reviewGrade("got-it");
    const t1 = F.getReviewTally();
    check("session done after last card", F.getReviewSession() === null || F.getReviewSession().done === true);
    check("tally 1 got / 0 missed", t1 && t1.gotIt === 1 && t1.missed === 0, JSON.stringify(t1));
    const tallyEl1 = document.getElementById("review-tally");
    check("done screen tally text (Chem)", tallyEl1 && tallyEl1.textContent.replace(/\s+/g, " ").includes("1 got it") && tallyEl1.textContent.includes("0 missed"),
      tallyEl1 ? tallyEl1.textContent : "no #review-tally");
    F.endReviewSession();
    check("session ended, tally getter null", F.getReviewSession() === null);

    // ---------- 4. Review Session on Bio (2 cards, mixed verdicts) ----------
    F.openDeck(bioId);
    F.startReviewSession(bioId);
    F.reviewFlip();
    F.reviewGrade("missed-it");
    F.reviewFlip();
    F.reviewGrade("got-it");
    const t2 = F.getReviewTally();
    check("tally 1 got / 1 missed (Bio)", t2 && t2.gotIt === 1 && t2.missed === 1, JSON.stringify(t2));
    const tallyEl2 = document.getElementById("review-tally");
    check("done screen tally text (Bio)", tallyEl2 && tallyEl2.textContent.replace(/\s+/g, " ").includes("1 got it") && tallyEl2.textContent.includes("1 missed"),
      tallyEl2 ? tallyEl2.textContent : "no #review-tally");
    F.endReviewSession();

    // ---------- 5. Deck delete cascade ----------
    const del = F.deleteDeck(chemId);
    check("deck deleted (confirmed)", del.ok === true);
    check("cascade removed its card", F.state.decks.length === 1 && F.state.cards.length === 2 &&
      F.state.cards.every((c) => c.deckId === bioId));

    // ---------- 6. Save to file (capture the blob) ----------
    const captured = {};
    const realCreate = URL.createObjectURL.bind(URL);
    const realAnchorClick = HTMLAnchorElement.prototype.click;
    URL.createObjectURL = function (blob) { captured.blob = blob; return realCreate(blob); };
    HTMLAnchorElement.prototype.click = function () { captured.clicked = true; captured.download = this.download; };
    let saveResult;
    try { saveResult = F.saveToFile(); } finally {
      URL.createObjectURL = realCreate;
      HTMLAnchorElement.prototype.click = realAnchorClick;
    }
    check("save triggered a download named flashr-data.json",
      captured.clicked === true && captured.download === "flashr-data.json", String(captured.download));
    captured.blob.text().then((text) => {
      const parsed = JSON.parse(text);
      check("saved JSON valid: v1, 1 deck, 2 cards",
        parsed.version === 1 && parsed.decks.length === 1 && parsed.cards.length === 2);
      check("saved JSON passes validateState", F.validateState(parsed).ok === true);

      // ---------- 7. Final mutation: dirty + indicator (nudge setup) ----------
      F.mutate((s) => { s.cards.push({ id: "c-final-3", deckId: bioId, question: "What is the powerhouse?", answer: "The mitochondrion." }); });
      check("dirty after final mutation", F.isDirty() === true);
      const ind = document.getElementById("unsaved-indicator");
      check("unsaved indicator visible", ind && !ind.hidden);

      // ---------- 8. Console-error criterion ----------
      check("zero console errors during full journey", consoleErrors.length === 0, consoleErrors.join(" ;; "));
      finish([["SAVEDJSON", text]]);
    });
"""

LOAD2 = r"""
    // ---------- Reload: mirror restore ----------
    check("state restored from mirror on open (3 cards)",
      F.state.decks.length === 1 && F.state.cards.length === 3,
      F.state.decks.length + " decks / " + F.state.cards.length + " cards");
    check("restore is clean (not dirty)", F.isDirty() === false);
    const ind = document.getElementById("unsaved-indicator");
    check("indicator hidden after restore", ind && ind.hidden);

    // ---------- Clear the mirror, Load the saved file back ----------
    window.localStorage.removeItem(F.STORAGE_KEY);
    const res = F.loadFromText(SAVED_JSON);
    const okLoad = res === true || (res && res.ok === true) || res === undefined;
    check("load from saved JSON accepted", okLoad, JSON.stringify(res));
    check("data restored from file: 1 deck, 2 cards",
      F.state.decks.length === 1 && F.state.cards.length === 2);
    check("restored deck is Biology 101 with 2 cards",
      F.state.decks[0].name === "Biology 101" && F.countCardsInDeck(F.state.decks[0].id) === 2);

    check("zero console errors during reload flow", consoleErrors.length === 0, consoleErrors.join(" ;; "));
    finish();
"""


def build_page(scenario_body, extra=()):
    inject = "<script>" + PREAMBLE + "".join(extra) + scenario_body + "</script>"
    return APP_HTML.replace("</body>", inject + "\n</body>")


def run_chrome(page_path, profile_dir):
    os.makedirs(profile_dir, exist_ok=True)
    cmd = [
        CHROME, "--headless", "--disable-gpu", "--no-sandbox",
        "--no-default-browser-check", f"--user-data-dir={profile_dir}",
        "--virtual-time-budget=15000", "--dump-dom",
        "file://" + page_path,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.stdout


def parse_results(dom):
    m = re.search(r"TESTRESULTS\n(.*?)\nEND-TESTRESULTS", dom, re.S)
    if not m:
        return None
    return m.group(1).splitlines()


def parse_block(dom, block_id):
    m = re.search(r'<pre id="' + block_id + r'">(.*?)</pre>', dom, re.S)
    return m.group(1) if m else None


def report(label, lines):
    if lines is None:
        print(f"== {label} ==\n  FAIL | no TESTRESULTS block (chrome error or script crash)")
        return False
    ok = True
    for line in lines:
        print("  " + line)
        if line.startswith("FAIL"):
            ok = False
    return ok


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    all_ok = True

    # Load 1: the full journey (fresh profile).
    page1 = os.path.join(WORK, "load1.html")
    open(page1, "w", encoding="utf-8").write(build_page(LOAD1))
    dom1 = run_chrome(page1, os.path.join(WORK, "profile-fullflow"))
    all_ok &= report("fullflow-load1 (journey)", parse_results(dom1))
    saved_json = parse_block(dom1, "SAVEDJSON")
    if saved_json is None:
        print("  FAIL | no SAVEDJSON block — cannot run load 2")
        all_ok = False
    else:
        # Load 2: same profile => localStorage mirror persists; simulate reload.
        page2 = os.path.join(WORK, "load2.html")
        open(page2, "w", encoding="utf-8").write(
            build_page(LOAD2, extra=[f"    const SAVED_JSON = {json.dumps(saved_json)};\n"]))
        dom2 = run_chrome(page2, os.path.join(WORK, "profile-fullflow"))
        all_ok &= report("fullflow-load2 (reload + file restore)", parse_results(dom2))

    print("\n" + ("ALL FLOW CHECKS PASSED" if all_ok else "FAILURES PRESENT"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
