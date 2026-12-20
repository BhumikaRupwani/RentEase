"""V1 accessibility and session UX regression using an isolated demo server."""
import os
from playwright.sync_api import sync_playwright, expect

BASE = os.getenv("RENTEASE_TEST_URL", "http://127.0.0.1:8102")
CHROME = os.getenv("CHROMIUM_EXECUTABLE")

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=CHROME,
        args=["--no-sandbox", "--disable-dev-shm-usage", "--single-process", "--no-zygote"] if CHROME else [],
    )
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE, wait_until="networkidle")
    room = page.get_by_role("button", name="View details").first
    room.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    assert page.evaluate("document.activeElement.getAttribute('role')") == "dialog"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Close"
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.closest('[role=dialog]') !== null")
    dialog.get_by_role("button", name="Message owner").click()
    # The auth dialog is above the listing detail, which should be inert.
    expect(page.get_by_role("dialog")).to_have_count(1)
    assert page.evaluate("document.querySelectorAll('.modal-overlay').length") == 2
    assert page.evaluate("document.querySelector('.modal-overlay').inert")
    page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    assert page.evaluate("document.querySelectorAll('.modal-overlay').length") == 1
    assert page.evaluate("document.activeElement.textContent").strip() == "Message owner"
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert page.evaluate("document.activeElement.textContent").strip() == "View details"
    assert page.evaluate("document.body.style.overflow") == ""
    assert page.evaluate("document.getElementById('root').inert") is False

    page.get_by_role("button", name="Sign in", exact=True).click()
    page.get_by_role("button", name="Room seeker demo").click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    # Simulate an invalidated local session, not a production account or token.
    page.evaluate("localStorage.setItem('rentease-token','expired-fixture')")
    page.get_by_role("button", name="Notifications", exact=True).click()
    expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
    assert page.evaluate("localStorage.getItem('rentease-token')") is None
    expect(page.get_by_text("Your session expired. Please sign in again.")).to_be_visible()

    page.set_viewport_size({"width": 390, "height": 844})
    toggle = page.get_by_role("button", name="Toggle navigation")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert page.evaluate("document.activeElement.id") == "nav-toggle"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors, errors
    browser.close()
    print("V1 browser regression passed: modal keyboard focus, stacked dialog, session expiry and mobile navigation.")
