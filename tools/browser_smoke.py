import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description="Smoke-check all FHIRForge console views against a temporary database.")
parser.add_argument("--browser-executable", help="Optional path to an installed Chrome or Chromium executable")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
os.chdir(root)

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
url = f"http://127.0.0.1:{port}"
with TemporaryDirectory() as temp:
    environment = os.environ | {"FORGE_DB": str(Path(temp) / "browser.sqlite"), "FORGE_MLLP_PORT": "0",
                                "FORGE_HTTP_PORT": str(port), "FORGE_EXTERNAL_DELIVERY": "0"}
    server = subprocess.Popen([sys.executable, "-m", "forge"], env=environment)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and server.poll() is None:
            try:
                if httpx.get(url + "/api/stats", timeout=.25, trust_env=False).is_success:
                    break
            except httpx.RequestError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError("FHIRForge did not become ready")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.browser_executable)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            expect(page.get_by_role("heading", name="Integration overview")).to_be_visible()
            page.get_by_role("link", name="Routing and Destinations").click()
            page.get_by_role("button", name="Enable", exact=True).click()
            expect(page.get_by_role("button", name="Disable", exact=True)).to_be_visible()
            page.get_by_role("link", name="HL7 Message Sender").click()
            page.get_by_label("Synthetic message type").select_option("ORU^R01")
            page.get_by_role("button", name="Generate sample").click()
            message_entry = page.locator("textarea")
            expect(message_entry).not_to_be_empty()
            message_entry.fill(message_entry.input_value().replace("13.4", "13.400"))
            page.get_by_role("button", name="Submit message").click()
            expect(page.locator(".code")).to_contain_text("DiagnosticReport")
            page.get_by_role("button", name="Delivery", exact=True).click()
            expect(page.get_by_role("cell", name="delivered", exact=True)).to_be_visible()
            page.get_by_role("button", name="Submit message").click()
            expect(page.get_by_text("Original submission already recorded.")).to_be_visible()
            page.get_by_role("button", name="Generate invalid").click()
            page.get_by_role("button", name="Submit message").click()
            expect(page.get_by_text("Exactly one PID with PID-3 is required")).to_be_visible()
            page.get_by_role("link", name="Failed Message Queue").click()
            expect(page.get_by_role("cell", name="failed", exact=True)).to_be_visible()
            page.get_by_role("link", name="FHIR Resource Explorer").click()
            page.get_by_label("Filter resource types").fill("Observation")
            expect(page.get_by_role("cell", name="Observation", exact=True)).to_be_visible()
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
            observation_row = page.get_by_role("row").filter(
                has=page.get_by_role("cell", name="Observation", exact=True)
            )
            expect(observation_row).to_have_count(1)
            observation_row.get_by_role("button", name="Inspect bundle", exact=True).click()
            page.get_by_role("button", name="Copy", exact=True).click()
            expect(page.get_by_role("button", name="Copied", exact=True)).to_be_visible()
            assert "DiagnosticReport" in page.evaluate("navigator.clipboard.readText()")
            with page.expect_download() as pending:
                page.get_by_role("button", name="Download", exact=True).click()
            assert pending.value.suggested_filename.endswith(".json")
            assert '"type": "collection"' in pending.value.path().read_text()
            assert '"value": 13.400' in pending.value.path().read_text()
            links = ["Overview", "Message Explorer", "HL7 Message Sender", "HL7 Parser",
                     "FHIR Transformation Workbench", "Validation Centre", "Routing and Destinations",
                     "Failed Message Queue", "FHIR Resource Explorer", "Audit Logs", "Settings",
                     "Documentation and Help"]
            for width in (1280, 820, 390):
                page.set_viewport_size({"width": width, "height": 900})
                for name in links:
                    page.get_by_role("link", name=name, exact=True).click()
                    heading = "Integration overview" if name == "Overview" else name
                    expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), (name, width)
            page.set_viewport_size({"width": 1280, "height": 900})
            page.get_by_role("link", name="Message Explorer", exact=True).click()
            page.get_by_label("Search messages").fill("zzz-audit-missing")
            expect(page.get_by_text("No messages match this view.")).to_be_visible()
            page.get_by_label("Search messages").fill("")
            page.get_by_label("Message type").select_option("ORU^R01")
            page.get_by_label("Status").select_option("transformed")
            expect(page.get_by_role("cell", name="transformed", exact=True)).to_be_visible()
            page.get_by_role("link", name="HL7 Message Sender", exact=True).click()
            page.locator("input[type=file]").set_input_files("examples/ADT-A01.hl7")
            expect(page.locator(".code")).to_contain_text("Encounter")
            page.get_by_role("button", name="Clear", exact=True).click()
            expect(page.get_by_role("button", name="Submit message")).to_be_disabled()
            page.get_by_role("link", name="FHIR Resource Explorer", exact=True).click()
            page.get_by_role("button", name="Toggle theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="Toggle sidebar").click()
            expect(page.get_by_role("heading", name="FHIR Resource Explorer")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            assert not errors, errors
            browser.close()
            print("Browser audit passed: all 12 routes at 3 widths, ORU delivery, duplicate and invalid input, clipboard and download, filtering, file upload, editor clear, and dark mode.")
    finally:
        server.terminate()
        server.wait(timeout=10)
