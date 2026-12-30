"""Opt-in benchmark: one million lazily enumerated partition combinations through Core, HTTP and Chromium.

Approved integer partitions are created in an isolated copy of examples/sync_fifo through the local API,
then the Cartesian space (axes**3 >= 1,000,000) is paged. Candidates are enumerated, not judged:
the endpoint reports expected values as unevaluated. Core, HTTP and browser rendering are separate sections;
first call and repeats are separate. Nothing is kept in memory beyond one page.
"""
import argparse
import hashlib
import json
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import tracemalloc
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import partition_space
import serve
from workbench_scale import summarize

AXES = 3
BOUNDARIES = 50  # Boundary singletons plus the four endpoint values exceed one million combinations.
PAGE = 50
FINGERPRINTED = ("tests/benchmark_million_candidates.py", "src/sael/combination/partition_space.py",
                 "src/sael/analysis/exploration_plan.py", "src/sael/server/app.py",
                 "src/sael/source/model_loader.py", "viewer/features/verification-plan/verification-plan.mjs",
                 "viewer/styles/style.css")
REPRODUCE = "python -B tests/benchmark_million_candidates.py --channel msedge --report <new-output.json>"


def expected_intervals(boundaries, lower=0, upper=1000):
    """Independent fixture oracle: singleton cuts and intervening closed intervals."""
    points = sorted({int(b) for b in (*boundaries, lower, lower + 1, upper - 1, upper)
                     if lower <= int(b) <= upper})
    intervals, cursor = [], lower
    for point in points:
        if cursor < point:
            intervals.append((cursor, point - 1))
        intervals.append((point, point))
        cursor = point + 1
    if cursor <= upper:
        intervals.append((cursor, upper))
    return intervals


def check_selections(rows, intervals, axes=AXES):
    """Check mixed-radix values without using the product's index decoder."""
    for row in rows:
        ordinal = int(row['ordinal'])
        expected = []
        for axis in reversed(range(axes)):
            ordinal, index = divmod(ordinal, len(intervals))
            expected.append((f'axis{axis}', *intervals[index]))
        actual = [(s['axis'], int(s['lower']), int(s['upper'])) for s in row['selections']]
        if ordinal or actual != list(reversed(expected)):
            raise RuntimeError(f"Wrong selections at ordinal {row['ordinal']}: {actual}")


def provenance():
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *FINGERPRINTED], cwd=ROOT,
                           capture_output=True, text=True)
    return dict(commit=head.stdout.strip() if head.returncode == 0 else None,
                uncommittedSources=bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
                sourceSha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in FINGERPRINTED},
                reproduce=REPRODUCE)


def rss_bytes():
    import psutil
    return psutil.Process().memory_info().rss


def stats(values):
    return summarize(values, correctness_verified=True) if values else None


def build(project, temp):
    class Quiet(serve.Handler):
        def log_message(self, *_a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    server.project, server.profile = project, None
    server.task_cache = Path(temp) / "tasks.sqlite"
    server.state = serve.State(server)
    model = server.state.publish(model_loader.load(project))
    Thread(target=server.serve_forever, daemon=True).start()
    return server, model


def make_client(server, model):
    origin = f"http://127.0.0.1:{server.server_port}"
    headers = {"X-SAEL-Session": server.state.token, "Origin": origin}

    def get(route, **params):
        query = urlencode(dict(profile=model.profile, snapshot=model.snapshot_id, **params))
        with urlopen(Request(f"{origin}/api/v1/{route}?{query}", headers=headers), timeout=60) as r:
            return json.load(r)["data"]

    def post(route, body):
        req = Request(f"{origin}/api/v1/{route}", data=json.dumps(body).encode(),
                      headers=dict(headers, **{"Content-Type": "application/json", "X-SAEL-Confirm": "yes"}))
        with urlopen(req, timeout=120) as r:
            return json.load(r)["data"]
    return get, post


def approve_axes(model, get, post):
    row = get("verification-plan", limit="1")["rows"][0]
    key = dict(requirementId=row["requirementId"], acceptanceId=row["acceptanceId"], viewpoint="BND")
    refs = get("plan-assessment", requirement=key["requirementId"], acceptance=key["acceptanceId"],
               viewpoint="BND")["sourceAnchorRefs"][:1]
    context = dict(snapshotId=model.snapshot_id, **key)
    digests = []
    for axis in range(AXES):
        proposal = dict(context, sourceAnchorRefs=refs, axis=f"axis{axis}", lower="0", upper="1000",
                        comparisons=[], boundaries=[str(10 + 19 * i) for i in range(BOUNDARIES)])
        preview = post("integer-partition-preview", proposal)
        post("partition-drafts", dict(proposal=proposal, scopeDigest=preview["scopeDigest"],
                                      actor="author", reason="Benchmark boundary set"))
        post("partition-review", dict(context, scopeDigest=preview["scopeDigest"], decision="approved",
                                      actor="reviewer", reason="Benchmark fixture, not a design approval"))
        digests.append(preview["scopeDigest"])
    return key, context, digests


def pick_starts(total, count, seed):
    rng = random.Random(seed)
    starts = [0, total - PAGE] + [rng.randrange(0, total - PAGE) for _ in range(count - 2)]
    return [str(s) for s in starts]


def measure_pages(call, starts, check):
    """First call is reported on its own; the rest are repeats over seeded start ordinals."""
    times, first = [], None
    for index, start in enumerate(starts):
        t = perf_counter()
        result = call(start)
        elapsed = (perf_counter() - t) * 1000
        check(start, result)
        if index == 0:
            first = elapsed
        else:
            times.append(elapsed)
    return first, times


def browser_run(server, model, key, channel, steps, total, seed, screenshots=None):
    from playwright.sync_api import sync_playwright
    base = f"http://127.0.0.1:{server.server_port}"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/", wait_until="domcontentloaded")
            page.locator("details.command-menu > summary").filter(has_text="検証設計").click()
            page.get_by_role("button", name="検証計画", exact=True).click()
            dialog = page.locator("dialog.verification-plan")
            label = f"{key['requirementId']} {key['acceptanceId']} BND"
            dialog.locator(f'button[aria-label^="{label}"]').first.click(timeout=60000)
            dialog.locator("[data-detail] details > summary").filter(has_text="整数条件の分割候補").click(timeout=60000)
            dialog.locator("[data-saved] input[type=checkbox]").nth(AXES - 1).wait_for(timeout=60000)
            boxes = dialog.locator("[data-saved] input[type=checkbox]")
            for i in range(boxes.count()):
                boxes.nth(i).check()
            cdp = page.context.new_cdp_session(page)
            before = cdp.send("Runtime.getHeapUsage")
            space = dialog.locator("[data-space]")
            first, repeats, rows = None, [], 0
            for i in range(steps):
                button = dialog.locator("[data-explore]" if i == 0 else "[data-forward]")
                expected = i * PAGE
                t = perf_counter()
                button.click()
                page.wait_for_function(
                    "([sel, start]) => { const s=document.querySelector(sel); "
                    "return s && s.dataset.start===start && s.querySelectorAll('li').length>0 }",
                    arg=["dialog.verification-plan [data-space]", str(expected)], timeout=60000)
                elapsed = (perf_counter() - t) * 1000
                rows = space.locator("li").count()
                (repeats.append(elapsed) if i else None)
                first = elapsed if i == 0 else first
            heading = space.inner_text().split("\n")[0]
            # Back to a page already seen: a revisit, measured separately.
            back = []
            for i in range(min(5, steps - 1)):
                expected = (steps - 2 - i) * PAGE
                t = perf_counter()
                dialog.locator("[data-back]").click()
                page.wait_for_function(
                    "([sel, start]) => document.querySelector(sel).dataset.start===start",
                    arg=["dialog.verification-plan [data-space]", str(expected)], timeout=60000)
                back.append((perf_counter() - t) * 1000)
            # Seek near the end and to seeded random ordinals without walking prior pages.
            seeks = []
            for start in pick_starts(total, 31, seed)[1:]:
                dialog.locator('[data-ordinal]').fill(start)
                t = perf_counter()
                dialog.locator('[data-seek-submit]').click()
                page.wait_for_function(
                    "([sel, start]) => {const s=document.querySelector(sel); return s && s.dataset.start===start && s.querySelector('li')?.textContent.startsWith(start+' · ')}",
                    arg=["dialog.verification-plan [data-space]", start], timeout=60000)
                seeks.append((perf_counter() - t) * 1000)
            after = cdp.send("Runtime.getHeapUsage")
            dom = cdp.send("Memory.getDOMCounters")
            if screenshots:
                screenshots.mkdir(parents=True, exist_ok=True)
                dialog.locator('[data-seek]').evaluate("el => el.scrollIntoView({block:'start'})")
                page.screenshot(path=str(screenshots / 'partition-seek-dark.jpg'), type='jpeg', quality=80)
                dialog.locator('[data-close]').click()
                page.get_by_text('表示', exact=True).click()
                page.locator('#theme').click()
                page.locator('details.command-menu > summary').filter(has_text='検証設計').click()
                page.get_by_role('button', name='検証計画', exact=True).click()
                dialog.locator(f'button[aria-label^="{label}"]').first.click(timeout=60000)
                dialog.locator('details > summary').filter(has_text='整数条件の分割候補').click(timeout=60000)
                dialog.locator('[data-saved] input[type=checkbox]').nth(AXES - 1).wait_for(timeout=60000)
                boxes = dialog.locator('[data-saved] input[type=checkbox]')
                for i in range(boxes.count()):
                    boxes.nth(i).check()
                dialog.locator('[data-explore]').click()
                dialog.locator('[data-seek-submit]:enabled').wait_for(timeout=60000)
                dialog.locator('[data-ordinal]').fill(str(total - 50))
                dialog.locator('[data-seek-submit]').click()
                page.wait_for_function("s => document.querySelector('dialog.verification-plan [data-space]')?.dataset.start === s", arg=str(total - 50), timeout=60000)
                dialog.locator('[data-seek]').evaluate("el => el.scrollIntoView({block:'start'})")
                page.screenshot(path=str(screenshots / 'partition-seek-light.jpg'), type='jpeg', quality=80)
            if errors:
                raise RuntimeError("Browser errors: " + "; ".join(errors[:5]))
            return dict(browser=browser.version, channel=channel, heading=heading, rowsPerPage=rows,
                        pagesVisited=steps, firstExpandMs=first, forwardPages=stats(repeats),
                        backPages=stats(back), arbitrarySeeks=stats(seeks), jsHeapBefore=before,
                        jsHeapAfter=after, domCounters=dom, rawMs=dict(forward=repeats, back=back, seeks=seeks))
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--browser-pages", type=int, default=31)
    parser.add_argument("--channel", help="Playwright channel such as msedge")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--seed", type=int, default=198)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--screenshots", type=Path, help="Save actual browser views in both themes")
    args = parser.parse_args()
    if args.samples < 3 or args.browser_pages < 3:
        parser.error("samples and browser-pages must be at least 3")
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))
        server, model = build(project, temp)
        try:
            get, post = make_client(server, model)
            key, context, digests = approve_axes(model, get, post)
            body = dict(context, scopeDigests=digests, limit=PAGE)
            total = int(post("partition-explore", dict(body, start="0", limit=1))["total"])
            if total < 1_000_000:
                raise RuntimeError(f"Scope has only {total} combinations")
            starts = pick_starts(total, args.samples + 1, args.seed)
            intervals = expected_intervals([10 + 19 * i for i in range(BOUNDARIES)])
            if len(intervals) ** AXES != total:
                raise RuntimeError('Independent fixture cardinality mismatch')
            seen = []

            def check(start, result):
                ordinals = [int(r["ordinal"]) for r in result["rows"]]
                if ordinals != list(range(int(start), int(start) + len(ordinals))) or not ordinals:
                    raise RuntimeError(f"Wrong ordinals at {start}")
                if result["total"] != str(total) or result["status"] != "enumerated_intervals_only":
                    raise RuntimeError("Unexpected page header")
                check_selections(result['rows'], intervals)
                seen.append(len(ordinals))

            rss0 = rss_bytes()
            c_first, c_times = measure_pages(
                lambda s: partition_space.page(model, dict(body, start=s)), starts, check)
            rss1 = rss_bytes()
            # Memory is a separate pass: tracemalloc slows the timed calls.
            tracemalloc.start()
            measure_pages(lambda s: partition_space.page(model, dict(body, start=s)), starts, check)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            core = dict(firstMs=c_first, repeats=stats(c_times), tracemallocPeakBytesSeparatePass=peak,
                        rssBeforeBytes=rss0, rssAfterTimedPassBytes=rss1)
            h_first, h_times = measure_pages(
                lambda s: post("partition-explore", dict(body, start=s)), starts, check)
            http = dict(firstMs=h_first, repeats=stats(h_times), rssAfterBytes=rss_bytes(),
                        note="Includes JSON encode/decode, local loopback and server lock")
            # Last page must end the enumeration without a next cursor.
            tail = partition_space.page(model, dict(body, start=str(total - 10), limit=50))
            if tail["next"] is not None or len(tail["rows"]) != 10:
                raise RuntimeError("Last page boundary is wrong")
            browser = None if args.no_browser else browser_run(server, model, key, args.channel, args.browser_pages, total, args.seed, args.screenshots)
            if browser and f"全 {total} " not in browser["heading"]:
                raise RuntimeError("Browser total does not match Core: " + browser["heading"])
            report = dict(
                issue=198, requirement="REM-054", seed=args.seed, total=str(total), axes=AXES, provenance=provenance(),
                partitionsPerAxis=round(total ** (1 / AXES)), pageSize=PAGE, samples=args.samples,
                os=platform.platform(), python=platform.python_version(), cpuCount=__import__("os").cpu_count(),
                snapshotId=model.snapshot_id, core=core, http=http, browser=browser,
                correctness="Sampled page ordinals and interval selections checked against independent fixture arithmetic; total checked across layers",
                limits=["Candidates are enumerated as intervals; none is evaluated, executed or approved.",
                        "Browser seeks are seeded; only the selected pages are rendered.",
                        "Synthetic sync_fifo fixture with benchmark approvals; not a real SoC.",
                        "Only the local OS was measured; other OS, hardware and the 8core/32GB reference are not run."])
            text = json.dumps(report, indent=2, ensure_ascii=False)
            if args.report:
                args.report.write_text(text + "\n", encoding="utf8")
            if args.report:
                print(f"Report written to {args.report}")
            else:
                sys.stdout.buffer.write((text + "\n").encode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
