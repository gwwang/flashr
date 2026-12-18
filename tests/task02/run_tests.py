#!/usr/bin/env python3
"""Task 02 verification harness: headless Chrome over file://.

Each scenario is a copy of the repo's index.html with a test script
appended before </body> (plus, for one scenario, a stub injected right
after <body>). The test script writes PASS/FAIL lines into a <pre>,
and --dump-dom + --virtual-time-budget let us read them back.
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
SCRATCH = os.environ.get("FLASHR_SCRATCH") or os.path.join(tempfile.gettempdir(), "flashr-harness-task02")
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
    const SAMPLE = {
      version: 1,
      decks: [{ id: "d-test-1", name: "Biology 101" }],
      cards: [
        { id: "c-test-1", deckId: "d-test-1", question: "What is a cell?", answer: "The basic unit of life." },
        { id: "c-test-2", deckId: "d-test-1", question: "What is DNA?", answer: "The genetic material." }
      ]
    };
    const SAMPLE_JSON = JSON.stringify(SAMPLE, null, 2);
"""

SCENARIOS = {}

SCENARIOS["t1-save"] = r"""
    check("handle exposes persistence API",
      typeof F.mutate === "function" && typeof F.saveToFile === "function" &&
      typeof F.loadFromText === "function" && typeof F.loadFromFile === "function" &&
      typeof F.mirrorRead === "function" && typeof F.isDirty === "function" &&
      F.SAVE_FILENAME === "flashr-data.json" && F.STORAGE_KEY === "flashr.state.v1");

    F.mutate((s) => {
      s.decks.push({ id: "d-test-1", name: "Biology 101" });
      s.cards.push(
        { id: "c-test-1", deckId: "d-test-1", question: "What is a cell?", answer: "The basic unit of life." },
        { id: "c-test-2", deckId: "d-test-1", question: "What is DNA?", answer: "The genetic material." }
      );
    });
    check("mutate applied to state", F.state.decks.length === 1 && F.state.cards.length === 2);
    check("mutate marked dirty", F.isDirty() === true);
    const mirroredRaw = window.localStorage.getItem(F.STORAGE_KEY);
    check("mutate wrote the mirror", mirroredRaw !== null && deepEqual(JSON.parse(mirroredRaw), F.state));

    const captured = {};
    const realCreate = URL.createObjectURL.bind(URL);
    const realAnchorClick = HTMLAnchorElement.prototype.click;
    URL.createObjectURL = function (blob) { captured.blob = blob; return realCreate(blob); };
    HTMLAnchorElement.prototype.click = function () {
      captured.clicked = true;
      captured.download = this.download;
      captured.href = this.href;
    };
    let saveResult;
    try {
      saveResult = F.saveToFile();
    } finally {
      URL.createObjectURL = realCreate;
      HTMLAnchorElement.prototype.click = realAnchorClick;
    }
    check("saveToFile ok", !!saveResult && saveResult.ok === true && saveResult.filename === "flashr-data.json");
    check("anchor was clicked", captured.clicked === true);
    check("download attribute is flashr-data.json", captured.download === "flashr-data.json");
    check("href is a blob url", typeof captured.href === "string" && captured.href.indexOf("blob:") === 0);
    check("blob type is application/json", !!captured.blob && captured.blob.type === "application/json");
    check("dirty cleared after save", F.isDirty() === false);

    captured.blob.text().then((text) => {
      let parsed = null;
      let parses = true;
      try { parsed = JSON.parse(text); } catch (e) { parses = false; }
      check("blob content is valid JSON", parses);
      if (parses) {
        check("blob matches state", deepEqual(parsed, F.state));
        check("blob version is 1", parsed.version === 1);
        const v = F.validateState(parsed);
        check("blob passes validateState", v.ok === true);
      }

      // The Save button must trigger the same download path.
      F.mutate((s) => { s.decks.push({ id: "d-t1b", name: "Second" }); });
      const captured2 = {};
      URL.createObjectURL = function (blob) { captured2.blob = blob; return realCreate(blob); };
      HTMLAnchorElement.prototype.click = function () { captured2.clicked = true; captured2.download = this.download; };
      try {
        document.getElementById("save-to-file").click();
      } finally {
        URL.createObjectURL = realCreate;
        HTMLAnchorElement.prototype.click = realAnchorClick;
      }
      check("Save button triggers the download", captured2.clicked === true && captured2.download === "flashr-data.json");
      check("Save button cleared dirty", F.isDirty() === false);

      // The Load button must open the file input.
      let inputClicked = false;
      const realInputClick = HTMLInputElement.prototype.click;
      HTMLInputElement.prototype.click = function () { inputClicked = true; };
      try {
        document.getElementById("load-from-file").click();
      } finally {
        HTMLInputElement.prototype.click = realInputClick;
      }
      check("Load button opens the file input", inputClicked === true);

      finish();
    }).catch((e) => {
      results.push("FAIL | blob read | " + (e && e.message ? e.message : e));
      finish();
    });
"""

SCENARIOS["t2-load"] = r"""
    const base = F.loadFromText(SAMPLE_JSON);
    check("loadFromText valid returns ok", base.ok === true);
    check("state restored from text", deepEqual(F.state, SAMPLE));
    check("clean after load", F.isDirty() === false);
    check("error banner hidden after success", document.getElementById("data-error").hidden === true);
    const goodSnapshot = JSON.stringify(F.state);

    let r = F.loadFromText("{ not json !!");
    check("malformed JSON rejected", r.ok === false && Array.isArray(r.errors) && r.errors.length > 0);
    check("state untouched on malformed", JSON.stringify(F.state) === goodSnapshot);
    check("error banner visible with message",
      document.getElementById("data-error").hidden === false &&
      document.getElementById("data-error").textContent.length > 0);

    r = F.loadFromText(JSON.stringify({ version: 2, decks: [], cards: [] }));
    check("wrong version rejected", r.ok === false && /version/i.test(r.errors.join(" ")));
    check("state untouched on wrong version", JSON.stringify(F.state) === goodSnapshot);

    r = F.loadFromText(JSON.stringify({ version: 1, decks: "nope", cards: [] }));
    check("wrong shape rejected", r.ok === false);
    check("state untouched on wrong shape", JSON.stringify(F.state) === goodSnapshot);

    r = F.loadFromText("");
    check("empty text rejected", r.ok === false);
    check("state untouched on empty text", JSON.stringify(F.state) === goodSnapshot);

    const other = { version: 1, decks: [{ id: "d-x", name: "X" }], cards: [] };
    r = F.loadFromText(JSON.stringify(other));
    check("second valid load replaces state", r.ok === true && deepEqual(F.state, other));

    const goodFile = new File([SAMPLE_JSON], "flashr-data.json", { type: "application/json" });
    F.loadFromFile(goodFile).then((r2) => {
      check("loadFromFile valid returns ok", r2.ok === true);
      check("state restored from File", deepEqual(F.state, SAMPLE));

      const badFile = new File(["{{{not json"], "broken.json", { type: "application/json" });
      return F.loadFromFile(badFile);
    }).then((r3) => {
      check("malformed File rejected", r3.ok === false);
      check("state untouched on malformed File", deepEqual(F.state, SAMPLE));

      // End-to-end through the real <input>: hand it a File via
      // DataTransfer and fire "change", exactly like picking a file.
      // (Poll: under --virtual-time-budget a single fixed-delay check
      // can race the FileReader callback.)
      const input = document.getElementById("load-from-file-input");
      const dt = new DataTransfer();
      dt.items.add(new File([JSON.stringify(other)], "other.json", { type: "application/json" }));
      input.files = dt.files;
      input.dispatchEvent(new Event("change"));
      check("input value reset after change", input.value === "");
      let tries = 0;
      const iv = setInterval(() => {
        tries += 1;
        if (deepEqual(F.state, other)) {
          clearInterval(iv);
          check("input change event loads the file", true);
          finish();
        } else if (tries > 40) {
          clearInterval(iv);
          check("input change event loads the file", false,
            "banner: " + document.getElementById("data-error").textContent.slice(0, 80));
          finish();
        }
      }, 50);
    }).catch((e) => {
      results.push("FAIL | file load path | " + (e && e.message ? e.message : e));
      finish();
    });
"""

SCENARIOS["t3a-mutate-mirror"] = r"""
    F.mutate((s) => {
      s.decks.push({ id: "d-test-1", name: "Biology 101" });
      s.cards.push(
        { id: "c-test-1", deckId: "d-test-1", question: "What is a cell?", answer: "The basic unit of life." },
        { id: "c-test-2", deckId: "d-test-1", question: "What is DNA?", answer: "The genetic material." }
      );
    });
    const raw = window.localStorage.getItem(F.STORAGE_KEY);
    check("mirror written on mutation", raw !== null);
    check("mirror content matches state", raw !== null && deepEqual(JSON.parse(raw), F.state));
    check("dirty after mutation", F.isDirty() === true);
    check("indicator visible after mutation", document.getElementById("unsaved-indicator").hidden === false);
    finish();
"""

SCENARIOS["t3b-restore-and-cleared-mirror"] = r"""
    check("state restored from localStorage mirror on open", deepEqual(F.state, SAMPLE));
    check("clean after mirror restore (a restore counts as a load)", F.isDirty() === false);
    check("indicator hidden after restore", document.getElementById("unsaved-indicator").hidden === true);

    // Criterion 4: clear the mirror, then load the JSON file back.
    window.localStorage.removeItem(F.STORAGE_KEY);
    check("mirror cleared", window.localStorage.getItem(F.STORAGE_KEY) === null);
    const f = new File([SAMPLE_JSON], "flashr-data.json", { type: "application/json" });
    F.loadFromFile(f).then((r) => {
      check("file load restores data after mirror cleared", r.ok === true && deepEqual(F.state, SAMPLE));
      finish();
    }).catch((e) => {
      results.push("FAIL | t3b file load | " + (e && e.message ? e.message : e));
      finish();
    });
"""

SCENARIOS["t5-indicator-beforeunload"] = r"""
    const ind = document.getElementById("unsaved-indicator");
    check("clean on open: indicator hidden",
      ind.hidden === true && getComputedStyle(ind).display === "none" && F.isDirty() === false);

    F.mutate((s) => { s.decks.push({ id: "d1", name: "D1" }); });
    check("dirty after mutation", F.isDirty() === true);
    check("indicator visible when dirty", ind.hidden === false && getComputedStyle(ind).display !== "none");

    let ev = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(ev);
    check("beforeunload prevented when dirty", ev.defaultPrevented === true);

    const realAnchorClick = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {};
    let res;
    try { res = F.saveToFile(); } finally { HTMLAnchorElement.prototype.click = realAnchorClick; }
    check("save ok", res.ok === true);
    check("clean after save", F.isDirty() === false);
    check("indicator hidden after save", ind.hidden === true);

    ev = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(ev);
    check("beforeunload not prevented when clean", ev.defaultPrevented === false);

    F.mutate((s) => { s.decks[0].name = "Renamed"; });
    check("dirty again after further mutation", F.isDirty() === true);
    ev = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(ev);
    check("beforeunload prevented again", ev.defaultPrevented === true);
    finish();
"""

SCENARIOS["t6a-storage-throws-runtime"] = r"""
    const proto = Object.getPrototypeOf(window.localStorage);
    const realSet = proto.setItem;
    const realGet = proto.getItem;
    proto.setItem = function () { throw new DOMException("QuotaExceededError (simulated)", "QuotaExceededError"); };
    proto.getItem = function () { throw new DOMException("SecurityError (simulated)", "SecurityError"); };

    let threw = false;
    try {
      F.mutate((s) => { s.decks.push({ id: "d1", name: "D1" }); });
    } catch (e) { threw = true; }
    check("mutate survives throwing localStorage", threw === false);
    check("state still mutated in memory", F.state.decks.length === 1);
    check("dirty flag still set", F.isDirty() === true);
    check("mirrorRead degrades to null", F.mirrorRead() === null);
    check("indicator still updates", document.getElementById("unsaved-indicator").hidden === false);

    proto.setItem = realSet;
    proto.getItem = realGet;
    finish();
"""

SCENARIOS["t6b-storage-throws-at-init"] = r"""
    check("page structure intact after init with blocked storage",
      !!document.getElementById("screen-deck-list"));
    check("app started clean with blocked storage",
      F.isDirty() === false && document.getElementById("unsaved-indicator").hidden === true);

    let threw = false;
    try {
      F.mutate((s) => { s.decks.push({ id: "d1", name: "D1" }); });
    } catch (e) { threw = true; }
    check("mutate works in-memory with blocked storage",
      threw === false && F.state.decks.length === 1 && F.isDirty() === true);
    check("mirrorRead degrades to null", F.mirrorRead() === null);

    const realAnchorClick = HTMLAnchorElement.prototype.click;
    let clicked = false;
    HTMLAnchorElement.prototype.click = function () { clicked = true; };
    let res;
    try { res = F.saveToFile(); } finally { HTMLAnchorElement.prototype.click = realAnchorClick; }
    check("explicit save still works", res.ok === true && clicked === true);
    finish();
"""

BODY_STUBS = {
    "t6b-storage-throws-at-init": """<script>
      // TEST STUB: simulate blocked storage - every localStorage access throws.
      Object.defineProperty(window, "localStorage", {
        configurable: true,
        get() { throw new Error("Blocked by test stub"); },
      });
    </script>""",
}

def build(name):
    html = APP_HTML
    stub = BODY_STUBS.get(name)
    if stub:
        assert html.count("<body>") == 1
        html = html.replace("<body>", "<body>\n" + stub, 1)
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
    smoke_ok = 'id="screen-deck-list"' in stdout and 'id="unsaved-indicator"' in stdout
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
    for name in ["t1-save", "t2-load", "t5-indicator-beforeunload",
                 "t6a-storage-throws-runtime", "t6b-storage-throws-at-init"]:
        page = build(name)
        stdout, _ = run_chrome(page, os.path.join(WORK, f"profile-{name}"))
        all_ok &= report(name, parse_results(stdout))

    # Two page loads sharing one profile: mutate, "reload", restore,
    # then clear the mirror and load the JSON file back (criterion 4).
    p3 = os.path.join(WORK, "profile-t3")
    stdout, _ = run_chrome(build("t3a-mutate-mirror"), p3)
    all_ok &= report("t3a-mutate-mirror (load 1)", parse_results(stdout))
    stdout, _ = run_chrome(build("t3b-restore-and-cleared-mirror"), p3)
    all_ok &= report("t3b-restore-and-cleared-mirror (load 2, same profile)", parse_results(stdout))

    print("\n" + ("ALL SCENARIOS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)

if __name__ == "__main__":
    main()
