#!/usr/bin/env python3
"""Task 04 verification harness: headless Chrome over file://.

Same pattern as the Task 02/03 harnesses: each scenario is a copy of
the repo's index.html with a test script injected before </body>. The
test script writes PASS/FAIL lines into a <pre> that --dump-dom +
--virtual-time-budget let us read back. Native dialogs are stubbed
inside the scenarios (confirm/prompt), so nothing ever blocks.

Acceptance criteria mapped:
  AC1 add card; question + answer both required  -> t1-add
  AC2 edit question and/or answer in place       -> t2-edit
  AC3 delete a card                               -> t3-delete
  AC4 move card to another deck; counts update   -> t4-move
  AC5 empty state for an empty deck              -> t5-empty-state
  AC6 navigation: open shows cards, back returns,
      title shows the deck name                  -> t6-navigation
  Task 07 multi-line answers: textarea input,
      pre-wrap display, edit keyboard rule,
      save/load round trip                       -> t8-multiline
  Task 09 stacked add-card form: Question over
      Answer, submit below, at two widths        -> t9-stack-layout
  (integration) card ops survive a reload         -> t7a/t7b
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
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task04")
APP = os.path.join(REPO, "index.html")
WORK = os.path.join(SCRATCH, "harness")

# Task 09: the CDP driver (tests/cdp.py) gives us a true phone-width
# viewport — headless Chrome clamps --window-size to a 500px minimum.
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
    function deepEqual(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
    const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    const F = window.Flashr;
    if (!F) {
      results.push("FAIL | Flashr handle missing - app script did not run");
      finish();
      return;
    }
    const deckListEl = document.getElementById("screen-deck-list");
    const deckPageEl = document.getElementById("screen-deck-page");
    const titleEl = document.getElementById("deck-page-title");
    const pageEmpty = document.getElementById("deck-page-empty");
    const tableEl = document.getElementById("card-table");
    const bodyEl = document.getElementById("card-table-body");
    const pageBanner = document.getElementById("deck-page-error");
    const listBanner = document.getElementById("data-error");
    const listEmpty = document.getElementById("deck-list-empty");
    function cardRows() { return Array.from(bodyEl.children); }
    function deckRows() {
      return Array.from(document.getElementById("deck-list").children);
    }
    function deckRowByName(name) {
      return deckRows().find((r) => r.querySelector(".deck-row-name").textContent === name);
    }
    function deckRowCount(deckName) {
      const row = deckRowByName(deckName);
      return row ? row.querySelector(".deck-row-count").textContent : "(no row)";
    }
    function rowQs() { return cardRows().map((r) => (r.querySelector(".card-question") || {}).textContent); }
    function rowAs() { return cardRows().map((r) => (r.querySelector(".card-answer") || {}).textContent); }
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
    function isOnDeckList() { return deckListEl.classList.contains("is-active") && !deckPageEl.classList.contains("is-active"); }
    function isOnDeckPage() { return deckPageEl.classList.contains("is-active") && !deckListEl.classList.contains("is-active"); }
    function enterEdit(rowEl) {
      rowEl.querySelector('button[data-action="edit"]').click();
      return findRow(rowEl.getAttribute("data-card-id"));
    }
    function findRow(cardId) {
      return cardRows().find((r) => r.getAttribute("data-card-id") === cardId) || null;
    }
    function keydown(el, key, opts) {
      el.dispatchEvent(new KeyboardEvent("keydown",
        Object.assign({ key: key, bubbles: true, cancelable: true }, opts || {})));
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

# ---------------------------------------------------------------- AC1 ----
SCENARIOS["t1-add"] = r"""
    check("handle exposes card ops + navigation",
      typeof F.createCard === "function" && typeof F.updateCard === "function" &&
      typeof F.deleteCard === "function" && typeof F.moveCard === "function" &&
      typeof F.findCard === "function" && typeof F.renderDeckPage === "function" &&
      typeof F.backToDeckList === "function" && typeof F.getCurrentDeckId === "function");

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    check("opened via openDeck: deck page active, title = deck name",
      F.openDeck("d-bio") === true && isOnDeckPage() && titleEl.textContent === "Biology 101");
    check("existing cards rendered", cardRows().length === 2 &&
      deepEqual(rowQs(), ["Q1", "Q2"]) && deepEqual(rowAs(), ["A1", "A2"]));

    // AC1: create with both fields.
    forceClean();
    const r1 = F.createCard("d-bio", "Q4", "A4");
    check("createCard ok", r1.ok === true && !!r1.card);
    check("card stored with UUID id + right deckId",
      UUID_RE.test(r1.card.id) && r1.card.deckId === "d-bio" &&
      F.state.cards.length === 4, r1.card.id);
    check("card carries only {id, deckId, question, answer}",
      deepEqual(Object.keys(r1.card).sort(), ["answer", "deckId", "id", "question"]));
    check("create marked dirty + mirrored + indicator",
      F.isDirty() === true &&
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state) &&
      document.getElementById("unsaved-indicator").hidden === false);
    check("row rendered; deck-list count in sync",
      cardRows().length === 3 && rowQs()[2] === "Q4" &&
      deckRowCount("Biology 101") === "3 cards");
    check("state still valid schema v1", F.validateState(F.state).ok === true);

    // Values are stored trimmed.
    const r2 = F.createCard("d-bio", "  Q5  ", "  A5  ");
    check("create ok with padded fields", r2.ok === true);
    check("stored values are trimmed", r2.card.question === "Q5" && r2.card.answer === "A5");

    // AC1: both fields required — empty or whitespace-only rejected.
    const bad = [
      ["", "A"], ["   ", "A"], ["\t\n ", "A"],
      ["Q", ""], ["Q", "   "], ["Q", "\t "],
      ["", ""],
    ];
    let allRejected = true;
    for (const [q, a] of bad) {
      const res = F.createCard("d-bio", q, a);
      if (res.ok !== false || !res.error) { allRejected = false; break; }
    }
    check("empty/whitespace question or answer rejected", allRejected);
    check("rejections changed nothing",
      F.state.cards.length === 5 && cardRows().length === 4 &&
      deckRowCount("Biology 101") === "4 cards");
    check("missing deck rejected", F.createCard("nope", "Q", "A").ok === false);

    // UI path: the add-card form.
    const qIn = document.getElementById("add-card-question");
    const aIn = document.getElementById("add-card-answer");
    qIn.value = "Q6"; aIn.value = "A6";
    document.getElementById("add-card-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }));
    check("form submit adds the card",
      F.state.cards.length === 6 && cardRows().length === 5 &&
      rowQs()[4] === "Q6" && deckRowCount("Biology 101") === "5 cards");
    check("form inputs cleared after success", qIn.value === "" && aIn.value === "");

    qIn.value = "   "; aIn.value = "A7";
    document.getElementById("add-card-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }));
    check("form submit rejects whitespace-only question",
      F.state.cards.length === 6 && cardRows().length === 5);
    check("rejection surfaced in the deck-page banner",
      pageBanner.hidden === false && /empty/i.test(pageBanner.textContent),
      pageBanner.textContent);

    qIn.value = "Q8"; aIn.value = "";
    document.getElementById("add-card-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }));
    check("form submit rejects empty answer",
      F.state.cards.length === 6 &&
      /empty/i.test(pageBanner.textContent));
    finish();
"""

# ---------------------------------------------------------------- AC2 ----
SCENARIOS["t2-edit"] = r"""
    F.loadFromText(JSON.stringify(SAMPLE));
    F.openDeck("d-bio");
    forceClean();

    // Programmatic in-place edits.
    const r1 = F.updateCard("c1", { question: "Q1 v2" });
    check("update question-only ok", r1.ok === true);
    check("question changed, answer untouched",
      F.findCard("c1").question === "Q1 v2" && F.findCard("c1").answer === "A1");
    check("edit marked dirty + mirrored",
      F.isDirty() === true &&
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));
    check("row re-rendered with the new question", rowQs()[0] === "Q1 v2");

    const r2 = F.updateCard("c1", { answer: "A1 v2" });
    check("update answer-only ok", r2.ok === true &&
      F.findCard("c1").question === "Q1 v2" && F.findCard("c1").answer === "A1 v2");

    const r3 = F.updateCard("c1", { question: "  Q1 v3  ", answer: "  A1 v3  " });
    check("update both ok + values trimmed", r3.ok === true &&
      F.findCard("c1").question === "Q1 v3" && F.findCard("c1").answer === "A1 v3");

    // Rejections: merged result must keep both fields non-empty.
    const before = JSON.stringify(F.findCard("c1"));
    check("empty question rejected", F.updateCard("c1", { question: "  " }).ok === false);
    check("empty answer rejected", F.updateCard("c1", { answer: "" }).ok === false);
    check("card unchanged after rejected edits", JSON.stringify(F.findCard("c1")) === before);
    check("missing card rejected", F.updateCard("nope", { question: "X" }).ok === false);

    // No-op edit does not dirty the state.
    forceClean();
    const r4 = F.updateCard("c1", { question: " Q1 v3 " });
    check("no-op edit ok", r4.ok === true && r4.unchanged === true);
    check("no-op edit does not dirty", F.isDirty() === false);

    // ---- UI: inline edit mode ----
    forceClean();
    let row = enterEdit(findRow("c1"));
    const qInput = row.querySelector(".card-edit-question");
    const aInput = row.querySelector(".card-edit-answer");
    check("edit mode swaps in inputs with current values",
      qInput && aInput && qInput.value === "Q1 v3" && aInput.value === "A1 v3" &&
      !row.querySelector('button[data-action="edit"]') &&
      row.querySelector('button[data-action="save-edit"]') &&
      row.querySelector('button[data-action="cancel-edit"]'));

    // Blur-safety rule: accidental blur neither commits nor discards.
    qInput.value = "typed but not saved";
    qInput.blur(); aInput.blur();
    check("blur does not lose typed text",
      findRow("c1").querySelector(".card-edit-question").value === "typed but not saved");
    check("blur does not commit or dirty",
      F.findCard("c1").question === "Q1 v3" && F.isDirty() === false);

    // Escape cancels: row back to normal with the old values.
    keydown(qInput, "Escape");
    check("Escape cancels the edit",
      findRow("c1") && !findRow("c1").querySelector(".card-edit-question") &&
      findRow("c1").querySelector(".card-question").textContent === "Q1 v3" &&
      F.isDirty() === false);

    // Enter saves (keyboard path through the delegated handler).
    row = enterEdit(findRow("c1"));
    row.querySelector(".card-edit-question").value = "Q1 edited";
    row.querySelector(".card-edit-answer").value = "A1 edited";
    keydown(row.querySelector(".card-edit-question"), "Enter");
    check("Enter in the input saves",
      findRow("c1") && !findRow("c1").querySelector(".card-edit-question") &&
      findRow("c1").querySelector(".card-question").textContent === "Q1 edited" &&
      findRow("c1").querySelector(".card-answer").textContent === "A1 edited" &&
      F.findCard("c1").question === "Q1 edited" && F.isDirty() === true);

    // A rejected save keeps edit mode + the typed text (no data loss).
    forceClean();
    row = enterEdit(findRow("c2"));
    row.querySelector(".card-edit-question").value = "   ";
    row.querySelector('button[data-action="save-edit"]').click();
    check("rejected save keeps the row in edit mode",
      findRow("c2").querySelector(".card-edit-question") !== null);
    check("rejected save keeps the typed text intact",
      findRow("c2").querySelector(".card-edit-question").value === "   " &&
      findRow("c2").querySelector(".card-edit-answer").value === "A2");
    check("rejected save shows the banner + changes nothing",
      pageBanner.hidden === false && /empty/i.test(pageBanner.textContent) &&
      F.findCard("c2").question === "Q2" && F.isDirty() === false);

    // Fix the text and save for real.
    findRow("c2").querySelector(".card-edit-question").value = "Q2 fixed";
    findRow("c2").querySelector('button[data-action="save-edit"]').click();
    check("fixed save succeeds",
      F.findCard("c2").question === "Q2 fixed" &&
      findRow("c2") && !findRow("c2").querySelector(".card-edit-question") &&
      findRow("c2").querySelector(".card-question").textContent === "Q2 fixed");

    // Cancel button path.
    row = enterEdit(findRow("c2"));
    row.querySelector(".card-edit-answer").value = "discarded";
    row.querySelector('button[data-action="cancel-edit"]').click();
    check("Cancel button discards and restores",
      F.findCard("c2").answer === "A2" &&
      findRow("c2").querySelector(".card-answer").textContent === "A2");
    check("state still valid schema v1", F.validateState(F.state).ok === true);
    finish();
"""

# ---------------------------------------------------------------- AC3 ----
SCENARIOS["t3-delete"] = r"""
    F.loadFromText(JSON.stringify(SAMPLE));
    F.openDeck("d-bio");
    check("setup: 2 cards on the deck page", cardRows().length === 2);
    const stub = stubDialogs();
    try {
      // Declined confirm: nothing happens, state stays clean.
      stub.confirmAnswer = false;
      const rd = F.deleteCard("c1");
      check("declined delete returns cancelled", rd.ok === false && rd.cancelled === true);
      check("confirm asked with the card question",
        stub.confirmCalls.length === 1 && /Q1/.test(stub.confirmCalls[0]),
        stub.confirmCalls[0]);
      check("card survives a declined delete",
        F.state.cards.length === 3 && cardRows().length === 2);
      check("declined delete did not dirty", F.isDirty() === false);
      check("declined delete did not mirror a change",
        deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), SAMPLE));

      // Accepted confirm: the card goes away.
      stub.confirmAnswer = true;
      const rd2 = F.deleteCard("c1");
      check("accepted delete ok", rd2.ok === true);
      check("card removed from state", F.state.cards.length === 2 && F.findCard("c1") === null);
      check("row removed; deck-list count in sync",
        cardRows().length === 1 && rowQs()[0] === "Q2" &&
        deckRowCount("Biology 101") === "1 card");
      check("delete marked dirty + mirrored",
        F.isDirty() === true &&
        deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));

      // Deleting the last card shows the deck-page empty state.
      stub.confirmCalls.length = 0;
      F.deleteCard("c2");
      check("last card deleted", F.state.cards.length === 1);
      check("empty state shown for the emptied deck",
        pageEmpty.hidden === false && tableEl.hidden === true && cardRows().length === 0);
      check("deck-list count back to 0", deckRowCount("Biology 101") === "0 cards");

      // Missing card: error, and confirm is never asked.
      stub.confirmCalls.length = 0;
      const rd3 = F.deleteCard("nope");
      check("missing card delete rejected", rd3.ok === false && !!rd3.error);
      check("no confirm for a missing card", stub.confirmCalls.length === 0);
    } finally {
      restoreDialogs(stub);
    }

    // UI path: the row's Delete button confirms through the stub.
    F.loadFromText(JSON.stringify(SAMPLE));
    F.openDeck("d-bio");
    const stub2 = stubDialogs();
    try {
      stub2.confirmAnswer = false;
      findRow("c1").querySelector('button[data-action="delete"]').click();
      check("UI delete respects a declined confirm", F.state.cards.length === 3);
      stub2.confirmAnswer = true;
      findRow("c1").querySelector('button[data-action="delete"]').click();
      check("UI delete removes the card on confirm",
        F.state.cards.length === 2 && cardRows().length === 1);
    } finally {
      restoreDialogs(stub2);
    }
    finish();
"""

# ---------------------------------------------------------------- AC4 ----
SCENARIOS["t4-move"] = r"""
    F.loadFromText(JSON.stringify(SAMPLE));
    F.openDeck("d-bio");
    forceClean();

    const c1Before = JSON.stringify(F.findCard("c1"));
    const r1 = F.moveCard("c1", "d-chem");
    check("moveCard ok", r1.ok === true && r1.noop === undefined);
    check("deckId reassigned", F.findCard("c1").deckId === "d-chem");
    check("card carries no other state (id/question/answer untouched)",
      F.findCard("c1").id === "c1" && F.findCard("c1").question === "Q1" &&
      F.findCard("c1").answer === "A1" &&
      deepEqual(Object.keys(F.findCard("c1")).sort(), ["answer", "deckId", "id", "question"]));
    check("move marked dirty + mirrored",
      F.isDirty() === true &&
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));
    check("counts update on BOTH decks",
      deckRowCount("Biology 101") === "1 card" && deckRowCount("Chemistry") === "2 cards");
    check("moved card leaves the open deck's table",
      cardRows().length === 1 && rowQs()[0] === "Q2");
    check("state still valid schema v1", F.validateState(F.state).ok === true);

    // Moving into the deck the card already belongs to: honest no-op.
    forceClean();
    const before = JSON.stringify(F.state);
    const r2 = F.moveCard("c2", "d-bio");
    check("same-deck move is ok + noop", r2.ok === true && r2.noop === true);
    check("same-deck move mutates nothing and does not dirty",
      JSON.stringify(F.state) === before && F.isDirty() === false);

    // Errors.
    check("missing card rejected", F.moveCard("nope", "d-chem").ok === false);
    check("missing target deck rejected", F.moveCard("c2", "nope").ok === false);
    check("state unchanged after rejected moves",
      F.findCard("c2").deckId === "d-bio" && F.state.cards.length === 3);

    // ---- UI: move mode ----
    const row = findRow("c2");
    check("Move button present when another deck exists",
      row.querySelector('button[data-action="move"]') !== null);
    row.querySelector('button[data-action="move"]').click();
    const select = findRow("c2").querySelector(".card-move-select");
    check("move mode shows a select of the OTHER decks only",
      select && select.options.length === 1 &&
      select.options[0].value === "d-chem" &&
      select.options[0].textContent === "Chemistry" &&
      !Array.from(select.options).some((o) => o.value === "d-bio"));

    select.value = "d-chem";
    findRow("c2").querySelector('button[data-action="move-confirm"]').click();
    check("UI move reassigns deckId", F.findCard("c2").deckId === "d-chem");
    check("moved card leaves the table; deck emptied",
      cardRows().length === 0 && pageEmpty.hidden === false && tableEl.hidden === true);
    check("counts update on both decks after UI move",
      deckRowCount("Biology 101") === "0 cards" && deckRowCount("Chemistry") === "3 cards");
    check("move mirrored",
      deepEqual(JSON.parse(window.localStorage.getItem(F.STORAGE_KEY)), F.state));

    // Move cancel restores normal mode.
    F.loadFromText(JSON.stringify(SAMPLE));
    F.openDeck("d-bio");
    findRow("c1").querySelector('button[data-action="move"]').click();
    findRow("c1").querySelector('button[data-action="move-cancel"]').click();
    check("move cancel restores the normal row",
      findRow("c1") && !findRow("c1").querySelector(".card-move-select") &&
      findRow("c1").querySelector('button[data-action="edit"]') &&
      F.isDirty() === false);

    // Single-deck app: nowhere to move to, so no Move button (honest).
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "solo", name: "Solo" }],
      cards: [{ id: "cs", deckId: "solo", question: "Q", answer: "A" }]
    }));
    F.openDeck("solo");
    check("no Move button when there is no other deck",
      findRow("cs").querySelector('button[data-action="move"]') === null &&
      findRow("cs").querySelector('button[data-action="edit"]') !== null &&
      findRow("cs").querySelector('button[data-action="delete"]') !== null);
    finish();
"""

# ---------------------------------------------------------------- AC5 ----
SCENARIOS["t5-empty-state"] = r"""
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d1", name: "Empty One" }],
      cards: []
    }));
    F.openDeck("d1");
    check("empty deck: empty state visible, table hidden",
      pageEmpty.hidden === false &&
      pageEmpty.textContent === "Deck is empty — add your first card." &&
      tableEl.hidden === true && cardRows().length === 0);

    F.createCard("d1", "Q1", "A1");
    check("adding the first card hides the empty state",
      pageEmpty.hidden === true && tableEl.hidden === false && cardRows().length === 1);

    const stub = stubDialogs();
    try {
      stub.confirmAnswer = true;
      F.deleteCard(F.state.cards[0].id);
    } finally { restoreDialogs(stub); }
    check("deleting the last card shows the empty state again",
      pageEmpty.hidden === false && tableEl.hidden === true && cardRows().length === 0);

    // Loading a file whose deck has no cards: empty state on open.
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d1", name: "Empty One" }, { id: "d2", name: "Full Two" }],
      cards: [{ id: "x", deckId: "d2", question: "Q", answer: "A" }]
    }));
    F.openDeck("d1");
    check("loaded deck without cards shows the empty state",
      pageEmpty.hidden === false && tableEl.hidden === true);
    F.openDeck("d2");
    check("switching to the deck with cards hides it",
      pageEmpty.hidden === true && tableEl.hidden === false && cardRows().length === 1);
    check("title follows the deck being viewed", titleEl.textContent === "Full Two");
    finish();
"""

# ---------------------------------------------------------------- AC6 ----
SCENARIOS["t6-navigation"] = r"""
    F.loadFromText(JSON.stringify(SAMPLE));
    check("starts on the deck list", isOnDeckList());

    // Open via the deck row's button (the real UI path).
    deckRowByName("Biology 101").querySelector('[data-action="open"]').click();
    check("Open switches to the deck page", isOnDeckPage());
    check("title shows the deck name", titleEl.textContent === "Biology 101");
    check("opening shows THAT deck's cards",
      cardRows().length === 2 && deepEqual(rowQs(), ["Q1", "Q2"]));

    // Back returns to the deck list.
    document.getElementById("deck-page-back").click();
    check("Back returns to the deck list", isOnDeckList());
    check("back does not mutate state", F.isDirty() === false);

    // Open the other deck: its own cards only.
    deckRowByName("Chemistry").querySelector('[data-action="open"]').click();
    check("second deck opens with its own cards",
      titleEl.textContent === "Chemistry" &&
      cardRows().length === 1 && rowQs()[0] === "Q3");

    // openDeck on a missing deck: false, no navigation, no throw.
    check("openDeck on a missing deck returns false without navigating",
      F.openDeck("nope") === false && isOnDeckPage() && titleEl.textContent === "Chemistry");

    // Rename while the page is open keeps the title honest.
    F.renameDeck("d-chem", "Chemistry V2");
    check("rename updates the open deck page's title",
      titleEl.textContent === "Chemistry V2");

    // Deleting the open deck (cascade path) falls back to the list.
    const stub = stubDialogs();
    try {
      stub.confirmAnswer = true;
      F.deleteDeck("d-chem");
    } finally { restoreDialogs(stub); }
    check("deleting the open deck returns to the deck list",
      isOnDeckList() && F.getCurrentDeckId() === null);
    check("remaining deck still listed", deckRows().length === 1 &&
      deckRowByName("Biology 101") !== undefined);

    // Loading a file without the open deck falls back to the list.
    F.openDeck("d-bio");
    check("reopened biology", isOnDeckPage() && titleEl.textContent === "Biology 101");
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d-other", name: "Other" }],
      cards: []
    }));
    check("load without the open deck falls back to the deck list",
      isOnDeckList() && F.getCurrentDeckId() === null);

    // Loading a file WITH the open deck keeps the page and refreshes it.
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d-bio", name: "Biology 101" }],
      cards: []
    }));
    F.openDeck("d-bio");
    check("reopened d-bio after the fallback load", isOnDeckPage());
    F.loadFromText(JSON.stringify({
      version: 1,
      decks: [{ id: "d-bio", name: "Biology 101" }],
      cards: [{ id: "z", deckId: "d-bio", question: "ZQ", answer: "ZA" }]
    }));
    check("load with the open deck stays and refreshes the page",
      isOnDeckPage() && titleEl.textContent === "Biology 101" &&
      cardRows().length === 1 && rowQs()[0] === "ZQ");

    // Back re-renders the list so counts are current.
    F.createCard("d-bio", "Q-new", "A-new");
    document.getElementById("deck-page-back").click();
    check("back shows up-to-date card counts",
      isOnDeckList() && deckRowCount("Biology 101") === "2 cards");
    finish();
"""

# --------------------------------------------- Task 07: multi-line answers ----
SCENARIOS["t8-multiline"] = r"""
    // Task 07: the answer field is a textarea; multi-line answers must
    // survive typing, display, edit, save and load with line breaks
    // intact (schema unchanged: answer stays a plain string).
    const MULTI = "First line\nSecond line\nThird line";

    const aField = document.getElementById("add-card-answer");
    check("add-card answer field is a textarea", aField.tagName === "TEXTAREA");

    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    F.openDeck("d-bio");

    // --- Add via the form: multi-line answer types and saves ---
    const qIn = document.getElementById("add-card-question");
    qIn.value = "ML question"; aField.value = MULTI;
    document.getElementById("add-card-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }));
    const mlCard = F.state.cards[F.state.cards.length - 1];
    check("form saved the multi-line answer verbatim",
      !!mlCard && mlCard.answer === MULTI, JSON.stringify(mlCard && mlCard.answer));
    check("textarea cleared after submit", aField.value === "");

    // --- Card-table display: line breaks visible, pre-wrap ---
    const aCell = findRow(mlCard.id).querySelector(".card-answer");
    check("card table shows the answer with line breaks",
      aCell && aCell.textContent === MULTI);
    check("answer cell renders pre-wrap",
      aCell && getComputedStyle(aCell).whiteSpace === "pre-wrap");

    // --- Edit mode: textarea field; plain Enter = newline, Ctrl+Enter saves ---
    enterEdit(findRow(mlCard.id));
    const editField = findRow(mlCard.id).querySelector(".card-edit-answer");
    check("edit-mode answer field is a textarea",
      !!editField && editField.tagName === "TEXTAREA");
    check("edit field prefilled with the multi-line answer",
      editField && editField.value === MULTI);
    editField.value = MULTI + "\nEdited";
    keydown(editField, "Enter");
    check("plain Enter in the textarea does NOT save (stays in edit mode)",
      !!findRow(mlCard.id).querySelector(".card-edit-answer") &&
      F.findCard(mlCard.id).answer === MULTI);
    keydown(editField, "Enter", { ctrlKey: true });
    check("Ctrl+Enter saves the edit",
      !findRow(mlCard.id).querySelector(".card-edit-answer") &&
      F.findCard(mlCard.id).answer === MULTI + "\nEdited");
    const aCell2 = findRow(mlCard.id).querySelector(".card-answer");
    check("edited multi-line answer re-rendered with line breaks",
      aCell2 && aCell2.textContent === MULTI + "\nEdited" &&
      getComputedStyle(aCell2).whiteSpace === "pre-wrap");

    // --- Review: the answer side shows the line breaks too ---
    const dl = F.createDeck("Lines");
    check("setup: second deck created", dl.ok === true);
    const one = F.createCard(dl.deck.id, "Only card", MULTI);
    check("setup: single-card deck", one.ok === true);
    F.startReviewSession(dl.deck.id);
    F.reviewFlip();
    const rt = document.getElementById("review-card-text");
    check("review answer side shows the multi-line text",
      rt && rt.textContent === MULTI, rt && JSON.stringify(rt.textContent));
    check("review card text renders pre-wrap",
      rt && getComputedStyle(rt).whiteSpace === "pre-wrap");
    F.endReviewSession();

    // --- Round trip: saved JSON keeps the newline; reload keeps it ---
    const captured = {};
    const realCreate = URL.createObjectURL.bind(URL);
    const realAnchorClick = HTMLAnchorElement.prototype.click;
    URL.createObjectURL = function (blob) { captured.blob = blob; return realCreate(blob); };
    HTMLAnchorElement.prototype.click = function () { captured.clicked = true; captured.download = this.download; };
    try { F.saveToFile(); } finally {
      URL.createObjectURL = realCreate;
      HTMLAnchorElement.prototype.click = realAnchorClick;
    }
    captured.blob.text().then((text) => {
      const parsed = JSON.parse(text);
      const saved = parsed.cards.find((c) => c.id === mlCard.id);
      check("saved JSON keeps the multi-line answer (schema still v1 strings)",
        saved && saved.answer === MULTI + "\nEdited" && parsed.version === 1);
      check("saved JSON passes validateState", F.validateState(parsed).ok === true);
      F.loadFromText(text);
      F.openDeck("d-bio");
      const back = F.findCard(mlCard.id);
      check("reloaded card keeps the multi-line answer",
        back && back.answer === MULTI + "\nEdited");
      const aCell3 = findRow(mlCard.id).querySelector(".card-answer");
      check("reloaded row renders the line breaks",
        aCell3 && aCell3.textContent === MULTI + "\nEdited");
      finish();
    });
"""

# --------------------------------------------- Task 09: stacked form ----
SCENARIOS["t9-stack-layout"] = r"""
    // Task 09: the add-card form stacks Question over Answer with the
    // submit button underneath, at every viewport width. Geometry is
    // checked here; main() runs this scenario at two window sizes
    // (desktop + phone) to cover both sides of the acceptance rule.
    const loaded = F.loadFromText(JSON.stringify(SAMPLE));
    check("setup loaded", loaded.ok === true);
    F.openDeck("d-bio");

    const form = document.getElementById("add-card-form");
    const q = document.getElementById("add-card-question");
    const a = document.getElementById("add-card-answer");
    const btn = document.getElementById("add-card-submit");
    check("form lays out as a column",
      getComputedStyle(form).flexDirection === "column",
      "flex-direction: " + getComputedStyle(form).flexDirection);

    const qr = q.getBoundingClientRect();
    const ar = a.getBoundingClientRect();
    const br = btn.getBoundingClientRect();
    const vw = window.innerWidth;
    check("viewport is the width this run was launched with",
      vw === __VW__, "innerWidth " + vw + ", expected " + __VW__);
    check("question input spans the form width",
      qr.width > 0 && Math.abs(qr.width - form.clientWidth) <= 2,
      "q width " + qr.width + " vs form " + form.clientWidth + " (vw " + vw + ")");
    check("answer textarea sits BELOW the question",
      ar.top >= qr.bottom - 1,
      "q bottom " + qr.bottom + " vs a top " + ar.top);
    check("answer shares the question's left edge",
      Math.abs(ar.left - qr.left) <= 1,
      "q left " + qr.left + " vs a left " + ar.left);
    check("submit button sits below the answer",
      br.top >= ar.bottom - 1,
      "a bottom " + ar.bottom + " vs btn top " + br.top);
    check("fields + button stay inside the viewport",
      qr.right <= vw + 1 && ar.right <= vw + 1 && br.right <= vw + 1,
      "vw " + vw);

    // The layout change did not break behavior: form still submits.
    // (SAMPLE holds 3 cards total: 2 in d-bio + 1 in d-chem.)
    forceClean();
    q.value = "Q-stack"; a.value = "A-stack";
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    check("stacked form still submits",
      F.state.cards.length === 4 && rowQs()[2] === "Q-stack" &&
      q.value === "" && a.value === "");
    finish();
"""

# --------------------------------------- integration: reload round trip ----
SCENARIOS["t7a-mutate"] = r"""
    const a = F.createDeck("Deck A");
    const b = F.createDeck("Deck B");
    check("setup decks", a.ok === true && b.ok === true);
    F.openDeck(a.deck.id);
    const c1 = F.createCard(a.deck.id, "Keep me", "Answer 1");
    const c2 = F.createCard(a.deck.id, "Move me", "Answer 2");
    check("two cards added", c1.ok === true && c2.ok === true);
    const r = F.updateCard(c1.card.id, { question: "Edited question" });
    check("one card edited", r.ok === true);
    const m = F.moveCard(c2.card.id, b.deck.id);
    check("one card moved", m.ok === true);
    check("final state valid", F.validateState(F.state).ok === true);
    // Share expectations with t7b via a separate localStorage key.
    window.localStorage.setItem("task04.expected", JSON.stringify({
      deckA: a.deck.id, deckB: b.deck.id, c1: c1.card.id, c2: c2.card.id
    }));
    finish();
"""

SCENARIOS["t7b-restore"] = r"""
    const exp = JSON.parse(window.localStorage.getItem("task04.expected"));
    check("decks + cards restored from the mirror on reopen",
      F.state.decks.length === 2 && F.state.cards.length === 2);
    check("opened clean (restore counts as a load)",
      F.isDirty() === false &&
      document.getElementById("unsaved-indicator").hidden === true);
    check("edited question survived",
      F.findCard(exp.c1).question === "Edited question" &&
      F.findCard(exp.c1).deckId === exp.deckA);
    check("moved card kept its new deckId",
      F.findCard(exp.c2).deckId === exp.deckB);
    check("deck-list counts correct on reopen",
      deckRowCount("Deck A") === "1 card" && deckRowCount("Deck B") === "1 card");
    F.openDeck(exp.deckA);
    check("opening the deck after reopen renders its card",
      isOnDeckPage() && cardRows().length === 1 &&
      cardRows()[0].querySelector(".card-question").textContent === "Edited question");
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

    # Smoke: the modified repo file renders over file:// with no console errors.
    stdout, stderr = run_chrome(APP, os.path.join(WORK, "profile-smoke"),
                                extra=("--enable-logging=stderr",))
    smoke_ok = ('id="screen-deck-list"' in stdout and 'id="card-table-body"' in stdout
                and 'id="add-card-form"' in stdout and 'id="deck-page-back"' in stdout)
    console_lines = [ln for ln in stderr.splitlines() if "CONSOLE" in ln]
    bad_console = [ln for ln in console_lines if "Uncaught" in ln or "ERROR" in ln]
    print("== smoke: modified index.html over file:// ==")
    print("  page rendered:", smoke_ok)
    for ln in console_lines:
        print("  " + ln.strip()[:160])
    if not smoke_ok or bad_console:
        all_ok = False
        print("  FAIL | smoke test")

    # Independent scenarios (each gets a fresh profile).
    for name in ["t1-add", "t2-edit", "t3-delete", "t4-move",
                 "t5-empty-state", "t6-navigation", "t8-multiline"]:
        page = build(name)
        stdout, _ = run_chrome(page, os.path.join(WORK, f"profile-{name}"))
        all_ok &= report(name, parse_results(stdout))

    # Task 09: stacked-form geometry must hold at desktop AND phone
    # widths. Both runs go through the CDP driver (tests/cdp.py),
    # which overrides device metrics: headless Chrome clamps
    # --window-size to a 500px minimum, so a 375px viewport is
    # unreachable with launch flags alone.
    for size_label, width, height in [("1280x900", 1280, 900),
                                      ("375x800", 375, 800)]:
        page = build("t9-stack-layout", subs={"__VW__": str(width)})
        profile = os.path.join(WORK, f"profile-t9-{size_label}")
        if os.path.exists(profile):
            shutil.rmtree(profile)
        try:
            text = run_page(page, width, height, profile, CHROME,
                            expression="document.getElementById('test-results').textContent",
                            wait_for="document.getElementById('test-results') !== null")
        except Exception as exc:
            print(f"\n== t9-stack-layout @ {size_label}: CDP driver error ==")
            print("  FAIL | " + str(exc))
            all_ok = False
            continue
        lines = [ln for ln in text.splitlines()
                 if ln.strip() and not ln.startswith("TESTRESULTS")
                 and ln.strip() != "END-TESTRESULTS"]
        all_ok &= report(f"t9-stack-layout @ {size_label}", lines or None)

    # Two page loads sharing one profile: card ops in load 1, mirror
    # restore + render in load 2 (persistence integration).
    p7 = os.path.join(WORK, "profile-t7")
    stdout, _ = run_chrome(build("t7a-mutate"), p7)
    all_ok &= report("t7a-mutate (load 1)", parse_results(stdout))
    stdout, _ = run_chrome(build("t7b-restore"), p7)
    all_ok &= report("t7b-restore (load 2, same profile)", parse_results(stdout))

    print("\n" + ("ALL SCENARIOS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
