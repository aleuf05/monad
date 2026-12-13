"""Verify live drawing-first exercises and the opt-in coordinates panel."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HOME = "https://cameronlampley.com/sketchwright/"
CASES = {
    "SW-007": ("Crank link", "exercise.html?id=SW-007"),
    "SW-002": ("Cross Indexer", "exercise.html?id=SW-002"),
    "SW-004": ("Tapered Link", "exercise.html?id=SW-004"),
    "SW-001": ("Asymmetric tri-lobe bracket", "sw-001.html"),
}


def main(evidence):
    results = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1170}, accept_downloads=True)
        for identifier, (title, route) in CASES.items():
            page.goto(HOME + route)
            expect(page.get_by_role("heading",name=title)).to_be_visible()
            expect(page.locator("#verification-status")).to_contain_text("printed drawing checks passed")
            svg = page.locator("#drawing svg")
            expect(svg).to_be_visible()
            labels = svg.locator("[data-dimension], [data-detail]")
            count = labels.count()
            assert count > 7
            assert svg.evaluate("""svg => {
                const view = svg.getBoundingClientRect();
                return [...svg.querySelectorAll('#dimensions text')].every(label => {
                  const r = label.getBoundingClientRect();
                  return r.left >= view.left - 1 && r.top >= view.top - 1
                    && r.right <= view.right + 1 && r.bottom <= view.bottom + 1;
                });
            }"""), f"{identifier} drawing annotation clips"
            expect(svg.locator("[data-driving]")).to_have_count(0)
            table = page.locator("#coordinate-panel")
            expect(table).to_be_hidden()
            page.get_by_role("checkbox",name="Coordinate table").check()
            expect(table).to_be_visible()
            assert table.locator("tbody tr").count() >= 7
            page.get_by_role("checkbox",name="Coordinate table").uncheck()
            expect(table).to_be_hidden()
            page.get_by_role("checkbox",name="Construction").check()
            expect(svg.locator("#construction")).to_have_attribute("visibility","visible")
            page.get_by_role("checkbox",name="Construction").uncheck()
            page.get_by_role("checkbox",name="Dimensions").uncheck()
            expect(svg.locator("#dimensions")).to_have_attribute("visibility","hidden")
            expect(svg.locator(".part").first).to_be_visible()
            page.get_by_role("checkbox",name="Dimensions").check()
            if evidence:
                evidence.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=evidence / f"{identifier.lower()}-dimensioned.png",full_page=True)
            with page.expect_download() as download:
                page.get_by_role("link",name="Download SVG").click()
            assert '[data-driving]' not in Path(download.value.path()).read_text()
            results[identifier] = {"visible_callouts":count}
        page.set_viewport_size({"width":390,"height":844})
        page.goto(HOME+CASES["SW-007"][1])
        expect(page.locator("#drawing svg")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        print(json.dumps({"chromium":browser.version,"desktop":[1600,1170],"mobile":[390,844],"passed":results},indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence",type=Path)
    main(parser.parse_args().evidence)
