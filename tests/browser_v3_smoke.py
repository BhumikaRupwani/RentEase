"""V0.3 end-to-end checks on a disposable server containing fictional data only."""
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

    def signin(role):
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_role("button", name=role + " demo").click()
        expect(page.get_by_role("button", name="Sign out")).to_be_visible()

    def signout():
        page.get_by_role("button", name="Sign out").click()

    page.goto(BASE, wait_until="networkidle")
    cards = page.locator(".room-card")
    expect(cards).to_have_count(6)
    compare_buttons = page.get_by_role("button", name="Add to comparison:", exact=False)
    title1 = compare_buttons.nth(0).get_attribute("aria-label").split(": ", 1)[1]
    title2 = compare_buttons.nth(1).get_attribute("aria-label").split(": ", 1)[1]
    compare_buttons.first.click()
    page.get_by_role("button", name=f"Add to comparison: {title2}", exact=True).click()
    title3 = compare_buttons.first.get_attribute("aria-label").split(": ", 1)[1]
    compare_buttons.first.click()
    compare_buttons.first.click()
    expect(page.get_by_role("region", name="Room comparison selection")).to_contain_text("3 of 3 rooms selected")
    page.get_by_role("button", name=f"Remove comparison room: {title3}").click()
    page.get_by_role("button", name="Compare rooms", exact=True).click()
    comparison = page.get_by_role("dialog", name="Compare rooms")
    expect(comparison).to_contain_text(title1)
    expect(comparison).to_contain_text(title2)
    expect(comparison).to_contain_text("Monthly rent")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Comparison mobile overflow"
    comparison.get_by_role("button", name=f"Remove comparison room: {title2}").click()
    expect(comparison).not_to_contain_text(title2)
    comparison.get_by_role("button", name="Clear comparison").click()
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1440, "height": 1000})
    expect(comparison).to_have_count(0)

    cards.filter(has_text=title1).get_by_role("button", name="View details").click()
    page.get_by_role("button", name="Monthly cost calculator").click()
    calculator = page.get_by_role("dialog", name="Monthly cost calculator")
    for label, amount in [
        ("Monthly rent (₹)", "4000"), ("Utilities (₹/month)", "500"),
        ("Food (₹/month)", "1200"), ("Travel (₹/month)", "300"),
        ("Other expenses (₹/month)", "250"), ("Security deposit (₹)", "6000"),
    ]:
        calculator.get_by_label(label, exact=True).fill(amount)
    expect(calculator).to_contain_text("6,250")
    expect(calculator).to_contain_text("12,250")
    page.keyboard.press("Escape")
    page.reload(wait_until="networkidle")

    signin("Owner")
    owner_item = page.locator(".owner-item").filter(has_text=title1)
    expect(owner_item).to_be_visible()
    owner_item.get_by_role("button", name=f"Confirm availability: {title1}").click()
    expect(owner_item).to_contain_text("Recently confirmed")
    signout()
    page.get_by_role("button", name="Explore", exact=True).click()
    page.get_by_label("Recently confirmed (7 days)").check()
    expect(cards.filter(has_text=title1)).to_be_visible()
    expect(cards.filter(has_text=title1)).to_contain_text("Recently confirmed")
    page.get_by_role("button", name="Reset", exact=True).click()
    signin("Room seeker")
    cards.filter(has_text=title1).get_by_role("button", name="View details").click()
    page.get_by_role("button", name="Message owner").click()
    page.get_by_role("textbox", name="Message").fill("Fictional V0.3 safety test message")
    page.get_by_role("button", name="Send message").click()
    expect(page.locator(".message-body")).to_contain_text("Fictional V0.3 safety test message")
    page.get_by_role("button", name="Block user", exact=True).click()
    page.get_by_role("button", name="Confirm block", exact=True).click()
    expect(page.get_by_role("button", name="Unblock user", exact=True)).to_be_visible()
    expect(page.locator(".message-body")).to_contain_text("Fictional V0.3 safety test message")
    expect(page.get_by_role("button", name="Send message")).to_have_count(0)
    page.get_by_role("button", name="Unblock user", exact=True).click()
    page.get_by_role("textbox", name="Message").fill("Fictional message after unblock")
    page.get_by_role("button", name="Send message").click()
    expect(page.locator(".message-body")).to_contain_text("Fictional message after unblock")
    assert not errors, errors
    browser.close()
    print("V0.3 browser regression passed: comparison, mobile, cost estimates, availability, blocking, unblocking.")
