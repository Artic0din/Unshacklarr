"""Settings holds its place while it loads: what is under a list, a status or a hint stays put when they come in."""
import re
from pathlib import Path

import pytest

from css_assets import load_css
from test_ui_misc import JS, node

PAGE = (Path(__file__).parents[1] / "unshacklarr" / "static" / "index.html").read_text()
CSS = re.sub(r"/\*.*?\*/", "", load_css(), flags=re.S)
LOADING = r'<div class="loading(?:\s+loading-hold)?" role="status"><span class="spinner" aria-hidden="true"></span>([^<]+)</div>'


def selectors(group):
    """Each selector of a list, an :is() spelled out: `:is(#a, #b) > p` names `#a > p` and `#b > p`."""
    out = []
    for part in re.split(r",(?![^()]*\))", group):
        m = re.fullmatch(r"\s*(.*?):is\(([^()]*)\)(.*?)\s*", part)
        out += [f"{m[1]}{name.strip()}{m[3]}" for name in m[2].split(",")] if m else [part.strip()]
    return out


def rules(selector, css=CSS):
    """The declarations of every rule naming `selector`, in the order the browser applies them."""
    return [body for group, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if selector in selectors(group)]


def phone_rules(selector):
    return [body for inner in re.findall(r"@media \(max-width: 700px\) \{((?:[^{}]|\{[^{}]*\})*)\}", CSS)
            for body in rules(selector, inner)]


@pytest.mark.parametrize("region, script, loader", [
    ("sv-list", "services.js", "async function loadServices("),
    ("u-status", "settings-services.js", "async function loadUnshackleStatus("),
    ("cdm-list", None, None),
])
def test_a_loading_region_says_so_from_the_first_paint(region, script, loader):
    """Empty until its data came, then a line, then the list: everything under it moved twice."""
    found = re.search(rf'id="{region}"[^>]*>{LOADING}', PAGE)
    assert found, f"#{region} starts empty"
    if script:  # the script's own loading line is the same one: its first draw moves nothing
        source = (JS / script).read_text()
        body = source[source.index(loader):]
        assert f'loading("{found[1]}")' in body[:body.index("\n}\n")]


@pytest.mark.parametrize("selector, least", [
    ("#sv-list > .loading", 37.5),               # it starts about 300px down a 900px window: what is under it stays out of sight until the list comes
    ("#cdm-list > .loading", 37.5),              # the same room for the devices, under the services
    ("#u-status > .loading.loading-hold", 15),   # Unshackle's queue, maintenance and tools: about 300px wide open, initial load only
])
def test_a_loading_region_keeps_grey_rows_as_tall_as_what_comes(selector, least):
    assert any("flex-wrap: wrap" in body for body in rules(selector))  # the rows under the status, not beside it
    rows = rules(f"{selector}::after")
    assert any('content: ""' in body for body in rows) and any("var(--well)" in body for body in rows)  # the wall's skeleton grey
    heights = [float(h) for body in rows for h in re.findall(r"(?<![\w-])height: ([\d.]+)rem", body)]
    assert heights and heights[-1] >= least


def test_failed_lists_keep_their_place_and_unshackle_restart_does_not_reopen_skeleton():
    """503 errors keep the list container height steady at the top; returning to Connections or restarting Unshackle does not bring back the 16rem skeleton, and failed restart/full health checks clear loading."""
    for region in ("#sv-list", "#cdm-list"):
        decls = rules(f"{region}:has(> .failed)")
        assert any("min-height: 40rem" in body and "align-content: start" in body and "align-items: start" in body for body in decls)
    assert not rules("#u-status > .loading::after")
    result = node(r"""
const src = fs.readFileSync(process.argv[1], "utf8");
const sched = fs.readFileSync(process.argv[2], "utf8");
const pick = (text, name) => text.match(new RegExp(`(?:async )?function ${name}\\b[\\s\\S]*?\\n}\\n`))[0];
const writes = [];
let currentKind = "loading";
const uStatus = { replaceChildren: (...kids) => { writes.push(kids); currentKind = kids[0]?.loading ? "loading" : kids[0]?.failed ? "failed" : "status"; } };
const stub = { replaceChildren() {}, querySelector: () => null };
const healthCalls = [];
let failNextStatus = false, statusReply = { unshackle: { ok: true }, authentication: {} };
const ctx = {
  S: { config: { settings: {} } },
  CLEAR_CACHE_WHY: "",
  document: { hidden: false },
  $: (sel) => (sel === "#u-status" ? uStatus
    : sel === "#u-status > .loading" ? (currentKind === "loading" ? {} : null)
    : sel === "#u-status > .failed" ? (currentKind === "failed" ? {} : null)
    : stub),
  el: (tag, props = {}, ...children) => ({ tag, ...props, children }),
  icon: () => "",
  loading: (text) => ({ loading: text }),
  failed: (msg) => ({ failed: msg }),
  svcName: (s) => s,
  trWith: (s, v) => s.replace("{0}", v),
  toast() {},
  showingSettings: (name) => name === "unshackle",
  paintLights() {}, renderSonarrState() {}, renderUnshackleState() {}, paintServers() {}, paintSonarrs() {}, renderServices() {},
  clearTimeout() {}, setTimeout: () => 0,
  api: async (path) => {
    healthCalls.push(path);
    if (path === "/api/unshackle/restart") throw new Error("503 restart");
    if (failNextStatus) throw new Error("503 status");
    if (path === "/api/status?full=1") return { ...statusReply, unshackle: { ...statusReply.unshackle, tools: [{ name: "ffmpeg", installed: true, required: true }] } };
    return statusReply;
  },
};
vm.createContext(ctx);
vm.runInContext(
  `let confirmingClear = false, unshackleDrawn = false, healthTimer = null, unshackleDetails = null;\n` +
  `${pick(src, "renderUnshackleStatus")}\n${pick(src, "loadUnshackleStatus")}\n${pick(src, "restartUnshackle")}\n` +
  `${pick(sched, "refreshHealth")}\n${pick(sched, "renderHealth")}`,
  ctx
);
(async () => {
  // 1. Initial full health 503 clears skeleton to failed; subsequent routine health clears failed, keeps queue updating, and hydrates full details.
  failNextStatus = true;
  await ctx.refreshHealth(true);
  const afterInitial503 = currentKind;
  failNextStatus = false;
  statusReply = { unshackle: { ok: true, jobs: [{ id: "1", title: "Ep 1", service: "TEST", status: "downloading", progress: 10 }] }, authentication: {} };
  await ctx.refreshHealth(false);
  await new Promise((r) => setTimeout(r, 0));
  const afterRoutineRecovery = currentKind;
  const writesAfterFirst = writes.length;
  statusReply = { unshackle: { ok: true, jobs: [{ id: "1", title: "Ep 1", service: "TEST", status: "downloading", progress: 50 }, { id: "2", title: "Ep 2", service: "TEST", status: "queued", progress: 0 }] }, authentication: {} };
  await ctx.refreshHealth(false);
  const updatedOnSecondPoll = writes.length > writesAfterFirst && JSON.stringify(writes.at(-1)).includes("Ep 2");
  const hydratedFull = healthCalls.filter((p) => p === "/api/status?full=1").length >= 2;

  // 2. Returning to Connections after error does not replace status with loading.
  ctx.renderUnshackleStatus({ ok: false, error: "Can't reach unshackle serve" });
  const beforeReturn = writes.length;
  await ctx.loadUnshackleStatus();
  const loadingOnReturn = writes.slice(beforeReturn).some((w) => w[0]?.loading);

  // 3. Restart 503 switches from Restarting -> Checking -> failed on second 503.
  const beforeRestart = writes.length;
  failNextStatus = true;
  await ctx.restartUnshackle();
  const restartSequence = writes.slice(beforeRestart).map((w) => w[0]?.loading || w[0]?.failed || "status");

  console.log(JSON.stringify({ afterInitial503, afterRoutineRecovery, updatedOnSecondPoll, hydratedFull, loadingOnReturn, restartSequence }));
})();
""", str(JS / "settings-services.js"), str(JS / "schedule.js"))
    assert result == {
        "afterInitial503": "failed",
        "afterRoutineRecovery": "status",
        "updatedOnSecondPoll": True,
        "hydratedFull": True,
        "loadingOnReturn": False,
        "restartSequence": ["Restarting Unshackle…", "Checking Unshackle…", "503 status"],
    }


def test_services_growth_keeps_devices_anchored_when_deep_linked():
    """When Services expands above an in-view Devices section, scrollBy compensates synchronously before paint."""
    result = node(r"""
const src = fs.readFileSync(process.argv[1], "utf8");
const pick = (name) => src.match(new RegExp(`(?:async )?function ${name}\\b[\\s\\S]*?\\n}\\n`))[0];
let cdmTop = 118;
const scrolled = [];
const stub = () => ({ textContent: "", className: "", replaceChildren() {}, querySelector: () => stub(), querySelectorAll: () => [] });
const svList = { replaceChildren() { cdmTop += 2273; }, querySelector: () => null };
const cdmSec = { getBoundingClientRect: () => ({ top: cdmTop }) };
const ctx = {
  scrollY: 1300,
  innerHeight: 844,
  scrollBy: (o) => scrolled.push(o),
  document: { activeElement: null, querySelector: () => null, querySelectorAll: () => [] },
  S: { authentication: {}, config: { settings: {} } },
  SERVICE_COLUMNS: [],
  $: (sel) => (sel === "#sv-list" ? svList : sel === "#cdm-sec" ? cdmSec : stub()),
  el: (tag, props = {}, ...children) => ({ tag, ...props, children }),
  icon: () => "",
  serviceModels: () => [],
  signInCounts: () => ({ confirmed: 0 }),
  signInSummary: () => "",
  paintServicesBadge() {},
  revealService() {},
};
vm.createContext(ctx);
vm.runInContext(`let servicesCookies = null, servicesDrawn = "", servicesAsked = 0;\n${pick("renderServices")}`, ctx);
ctx.renderServices();
console.log(JSON.stringify(scrolled));
""", str(JS / "services.js"))
    assert result == [{"top": 2273}]


def test_the_loading_rows_pulse_like_the_walls_and_stand_still_for_reduced_motion():
    assert any("animation: skel " in body for body in rules("#sv-list > .loading::after"))
    still = re.findall(r"@media \(prefers-reduced-motion: reduce\) \{ ([^{]+)\{[^}]*animation: none", CSS)
    assert any({"::after", "#sv-list > .loading::after"} & set(selectors(group)) for group in still)


def test_the_tmdb_key_help_is_on_the_page_before_the_settings_come():
    """Static help, drawn only with the settings: it grew from nothing and pushed the cards under it down."""
    drawn = node(r"""
const hints = [];
const ctx = sandbox({ setInterval: () => 0, setTimeout: () => 0, tmdbHint: () => ["the hint"],
  $: (sel) => (sel === "#tmdb-hint" ? { replaceChildren: (...kids) => hints.push(kids) } : any) });
vm.runInContext(read(process.argv[1]), ctx);
console.log(JSON.stringify(hints));
""", str(JS / "settings-options.js"))
    assert drawn == [["the hint"]]


def test_a_subsections_address_line_is_held_before_it_is_filled():
    """Sonarr's and Unshackle's addresses, the cookies and CDM folders: written once the settings come."""
    assert re.findall(r'<div class="sx-id"><h3>[^<]+</h3><p id="([\w-]+)"></p>', PAGE) == ["sx-where", "ux-where", "sv-folder", "cdm-folder"]
    assert any("min-height: 1lh" in body for body in rules(".sx-id p"))


def test_on_a_phone_a_subsections_state_has_a_row_of_its_own():
    """Beside the title while it said Checking…, under it once its longer answer came: it moved, and the cards under it."""
    assert any("flex-basis: 100%" in body for body in phone_rules(".sx-subhead .sx-state"))
