"""Live Foundry acceptance run using Chromium and the real worker."""
import argparse
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

HOME = "https://cameronlampley.com/"
ROUTE = HOME + "sketchwright/"
SW001 = {
    "sw-001.html": "a5f0280bcb31c9853e409598b7c5b2630d0b520d63ea887265808df6e2fbebdb",
    "SW-001.svg": "43fd7bf8799281cf7076d5a5239ecebc4cf053704d56e3ee95a9b1ba78276624",
    "SW-001-reference.dxf": "611c622a40b55eb917fa84a835e0947d4903ef5bd3612560367b121c9ce96b19",
    "exercise.json": "d58899bb5aadb1fe7bb9b97fbed333c492f7e7389b7912e05bc45ed3669f9ad7",
    "verification.json": "520cb55167b682f7f144b3267dfc03b5fa09d9e73b1d56f8dfb31cf95ac47da3",
}


def asset(url):
    with urlopen(url, timeout=15) as response:
        return response.read()


def job_detail(page):
    identifier = page.evaluate("localStorage.getItem('sketchwright-job-v1')")
    return json.loads(asset(ROUTE + "api/jobs/" + identifier))


def report(step, data):
    print(json.dumps({"step": step, **data}, ensure_ascii=False), flush=True)


def finished(page, timeout=550):
    start = time.monotonic()
    last = ""
    while time.monotonic() - start < timeout:
        status = page.locator("#activity-status").text_content(timeout=5_000)
        if status != last:
            report("progress", {"stage": status})
            last = status
        if page.get_by_role("button", name="Retry job").count():
            raise RuntimeError(status)
        if page.get_by_role("link", name="Open SW-").count() or status.startswith("Gallery ready"):
            return
        page.wait_for_timeout(800)
    raise TimeoutError(last)


def verify_exercise(context, page, job_url, index, evidence):
    expect(page.get_by_role("heading", level=1)).not_to_have_text("Loading exercise…")
    svg = page.locator("#drawing svg")
    expect(svg).to_be_visible()
    expect(page.locator("#verification-status")).to_contain_text("0 remaining DoF")
    expect(svg.locator(".part")).to_have_count(1)
    expect(svg.locator("[data-driving]").first).to_be_visible()
    page.get_by_role("checkbox", name="Construction").check()
    expect(svg.locator("#construction")).to_have_attribute("visibility", "visible")
    page.get_by_role("checkbox", name="Construction").uncheck()
    page.get_by_role("checkbox", name="Dimensions").uncheck()
    expect(svg.locator("#dimensions")).to_have_attribute("visibility", "hidden")
    page.get_by_role("checkbox", name="Dimensions").check()
    page.get_by_role("button", name="Zoom in").click()
    page.get_by_role("button", name="Reset zoom").click()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download SVG").click()
    assert download.value.suggested_filename.endswith(".svg")
    page.get_by_text("Reveal reference DXF").click()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download DXF").click()
    assert "ENTITIES" in Path(download.value.path()).read_text()
    page.get_by_text("Reveal reference DXF").click()
    if index == 0:
        page.screenshot(path=evidence / "exercise.png", full_page=True)
    assert page.url == job_url
    path = "library-data/" + page.url.split("=")[1] + "/verification.json"
    return json.loads(asset(ROUTE + path))


def main(evidence, retry_job):
    evidence.mkdir(parents=True, exist_ok=True)
    for name, expected in SW001.items():
        assert hashlib.sha256(asset(ROUTE + name)).hexdigest() == expected, name
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1600, "height": 1220}, accept_downloads=True)
        page = context.new_page()
        errors = []
        context.on("page", lambda tab: tab.on("pageerror", lambda error: errors.append(str(error))))
        page.on("pageerror", lambda error: errors.append(str(error)))
        if retry_job:
            page.add_init_script(f"if (!localStorage.getItem('sketchwright-job-v1')) localStorage.setItem('sketchwright-job-v1', '{retry_job}')")
        page.goto(HOME, wait_until="domcontentloaded")
        page.get_by_role("link", name="Open Sketchwright").click()
        expect(page.get_by_role("heading", name="Exercise Foundry")).to_be_visible()
        expect(page.get_by_label("Difficulty")).to_have_value("Intermediate")
        if retry_job:
            expect(page.get_by_role("button", name="Retry job")).to_be_visible()
            page.get_by_role("button", name="Retry job").click()
        else:
            page.get_by_role("button", name="Generate Candidates").click()
        finished(page)
        expect(page.locator(".candidate")).to_have_count(16)
        assert page.locator(".candidate img").evaluate_all(
            "elements => elements.every(img => !decodeURIComponent(img.src).includes('<text'))")
        first = job_detail(page)
        assert first["metrics"]["codex"] and len(first["candidates"]) == 16
        report("batch", {"id": first["id"], "metrics": first["metrics"],
                         "titles": [c["title"] for c in first["candidates"]]})
        page.screenshot(path=evidence / "gallery.png", full_page=True)

        for index, number in enumerate((5, 11)):
            page.locator(".candidate").nth(number - 1).click()
            expect(page.locator("#candidate-dialog")).to_be_visible()
            page.get_by_role("button", name="Develop Exercise").click()
            link = page.get_by_role("link", name="Library", exact=True)
            library = context.new_page()
            library.goto(ROUTE + link.get_attribute("href"))
            expect(library.get_by_text("Asymmetric tri-lobe bracket")).to_be_visible()
            library.close()
            finished(page)
            completed = job_detail(page)
            page.get_by_role("link", name="Open " + completed["exercise"]).click()
            url = page.url
            verification = verify_exercise(context, page, url, index, evidence)
            report("exercise", {"id": completed["exercise"], "number": number, "metrics": completed["metrics"],
                                "verification": verification})
            page.reload()
            expect(page.locator("#drawing svg")).to_be_visible()
            page.goto(ROUTE + "#" + first["id"])
            expect(page.locator(".candidate")).to_have_count(16)
            expect(page.locator(".candidate").nth(number - 1)).to_contain_text(completed["exercise"])

        page.get_by_role("button", name="Regenerate Candidates").click()
        page.get_by_role("button", name="Cancel job").click()
        expect(page.get_by_role("button", name="Retry job")).to_be_visible(timeout=30_000)
        cancellation = job_detail(page)
        assert cancellation["status"] == "cancelled"
        expect(page.locator(".candidate")).to_have_count(16)
        report("cancel", {"id": cancellation["id"], "events": cancellation["events"]})
        for name, expected in SW001.items():
            assert hashlib.sha256(asset(ROUTE + name)).hexdigest() == expected
        assert not errors, errors
        report("passed", {"chromium": browser.version, "batch": first["id"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--retry-job")
    args = parser.parse_args()
    main(args.evidence, args.retry_job)
