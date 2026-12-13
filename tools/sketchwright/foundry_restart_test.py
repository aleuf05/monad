"""Interrupt a live development turn, test offline library, and retry it."""
import argparse
import json
import re
import subprocess
import time
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from foundry_browser_test import ROUTE, asset, finished, job_detail, report


def systemctl(verb):
    subprocess.run(["sudo", "-n", "systemctl", verb, "sketchwright"], check=True)


def restart_test(batch, candidate):
    catalog = json.loads(asset(ROUTE + "library-data/catalog.json"))
    next_id = f"SW-{max([int(item['id'][3:]) for item in catalog], default=1) + 1:03}"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1500, "height": 1050})
        page = context.new_page()
        page.goto(ROUTE + "#" + batch)
        expect(page.locator(".candidate")).to_have_count(16)
        page.locator(".candidate").nth(candidate - 1).click()
        page.get_by_role("button", name="Develop Exercise").click()
        expect(page.locator("#activity-status")).to_contain_text("Geometry development")
        interrupted = job_detail(page)
        assert interrupted["status"] == "running"
        collision = page.evaluate("""async () => (await fetch("api/batch", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({difficulty: "Advanced", brief: ""})
        })).status""")
        assert collision == 409
        systemctl("stop")
        try:
            offline = context.new_page()
            offline.goto(ROUTE + "library.html")
            expect(offline.get_by_text("Asymmetric tri-lobe bracket")).to_be_visible()
            if catalog:
                expect(offline.get_by_text(catalog[-1]["title"], exact=True)).to_be_visible()
                offline.get_by_text(catalog[-1]["title"], exact=True).click()
            else:
                offline.get_by_text("Asymmetric tri-lobe bracket", exact=True).click()
            expect(offline.locator("#drawing svg")).to_be_visible()
            assert json.loads(asset(ROUTE + "library-data/catalog.json")) == catalog
            try:
                urlopen(ROUTE + "api/health", timeout=10)
            except URLError as error:
                assert error.code == 502
            else:
                raise AssertionError("generation API was reachable while the worker was stopped")
            report("offline-library", {"status": "passed", "catalog_and_existing_viewer": True})
        finally:
            systemctl("start")
        for _ in range(25):
            try:
                asset(ROUTE + "api/health")
                break
            except URLError:
                time.sleep(.4)
        page.reload()
        expect(page.locator(".candidate")).to_have_count(16, timeout=15_000)
        expect(page.get_by_role("button", name="Retry job")).to_be_visible(timeout=15_000)
        failed = job_detail(page)
        assert failed["id"] == interrupted["id"] and failed["status"] == "failed"
        assert "restarted" in failed["error"]
        report("recovered-interrupted-job", {"status": failed["status"], "message": failed["error"]})
        page.get_by_role("button", name="Retry job").click()
        finished(page)
        published = job_detail(page)
        assert published["candidate"] == candidate and published["id"] != interrupted["id"]
        assert published["exercise"] == next_id
        page.get_by_role("link", name="Open " + next_id).click()
        expect(page.locator("#drawing svg")).to_be_visible()
        verification = json.loads(asset(ROUTE + "library-data/" + next_id + "/verification.json"))
        report("restart-retry-published", {"id": next_id, "metrics": published["metrics"], "verification": verification})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    parser.add_argument("--candidate", type=int, choices=range(1, 17), default=9)
    args = parser.parse_args()
    assert re.fullmatch(r"[a-f0-9]{32}", args.batch)
    restart_test(args.batch, args.candidate)
