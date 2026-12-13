"""Exercise the live homepage, drawing controls, and downloads in Chromium."""
import argparse
import json
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

HOME = "https://cameronlampley.com/"


def run(home, screenshot):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1180}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(home, wait_until="domcontentloaded")
        launch = page.locator("main, body").get_by_role("link", name="Open Sketchwright").first
        expect(launch).to_have_attribute("href", "/sketchwright/")
        launch.click()
        expect(page).to_have_url(urljoin(home, "sketchwright/"))
        page.get_by_role("link", name="Library", exact=True).click()
        page.get_by_role("link", name="Asymmetric tri-lobe bracket", exact=False).click()
        expect(page).to_have_url(urljoin(home, "sketchwright/sw-001.html"))
        expect(page.get_by_role("heading", name="Asymmetric tri-lobe bracket")).to_be_visible()
        expect(page.locator("#metadata")).to_have_text("SW-001 · Intermediate")
        svg = page.locator("#drawing svg")
        expect(svg).to_be_visible()
        expect(svg.locator(".part")).to_have_count(1)
        expect(svg.locator("[data-dimension]")).to_have_count(17)  # PQ repeats the same Y ordinate
        expect(page.locator("#verification-status")).to_contain_text("0 remaining DoF")
        expect(page.locator("#instructions li")).to_have_count(5)
        assert svg.evaluate("""svg => {
          const box = svg.viewBox.baseVal;
          return [...svg.querySelectorAll("#dimensions text")].every(label => {
            const rect = label.getBBox();
            return rect.x >= box.x && rect.y >= box.y &&
              rect.x + rect.width <= box.x + box.width &&
              rect.y + rect.height <= box.y + box.height;
          });
        }"""), "A dimension label clips the default drawing viewport"

        dims = page.get_by_label("Dimensions", exact=True)
        guides = page.get_by_label("Construction", exact=True)
        dims.uncheck()
        expect(svg.locator("#dimensions")).to_have_attribute("visibility", "hidden")
        expect(svg.locator(".part")).to_be_visible()
        guides.check()
        expect(svg.locator("#construction")).to_have_attribute("visibility", "visible")
        guides.uncheck()
        dims.check()
        expect(svg.locator("#dimensions")).to_have_attribute("visibility", "visible")

        before = svg.get_attribute("viewBox")
        page.get_by_role("button", name="Zoom in").click()
        zoomed = svg.get_attribute("viewBox")
        assert zoomed != before
        page.locator("#drawing").press("ArrowRight")
        assert svg.get_attribute("viewBox") != zoomed
        page.get_by_role("button", name="Reset zoom").click()
        expect(svg).to_have_attribute("viewBox", before)

        with page.expect_download() as download:
            page.get_by_role("link", name="Download SVG").click()
        assert download.value.suggested_filename == "SW-001.svg"
        assert "<svg" in Path(download.value.path()).read_text()
        assert page.locator("#reference").get_attribute("href") is None
        assert not page.get_by_text("Download DXF").is_visible()
        page.get_by_text("Reveal reference DXF").click()
        with page.expect_download() as download:
            page.get_by_role("link", name="Download DXF").click()
        assert download.value.suggested_filename == "SW-001-reference.dxf"
        assert "ENTITIES" in Path(download.value.path()).read_text()
        page.get_by_text("Reveal reference DXF").click()
        expect(page.locator("#reference")).not_to_have_attribute("href", "SW-001-reference.dxf")

        assert not errors, errors
        if screenshot:
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshot, full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        expect(svg).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        result = {"status": "passed", "url": page.url, "chromium": browser.version,
                  "desktop_viewport": [1600, 1180], "mobile_viewport": [390, 844],
                  "checked": ["homepage navigation", "SVG rendering", "dimensions toggle",
                              "construction toggle", "zoom, pan and reset", "verification panel",
                              "reconstruction notes", "SVG download", "answer reveal and DXF download",
                              "mobile horizontal overflow", "browser errors"]}
        browser.close()
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", default=HOME)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.home, args.screenshot), indent=2))
