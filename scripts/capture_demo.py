"""Capture a silent walkthrough from an isolated fictional RentEase demo."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:8103"
OUT = Path(os.environ["RENTEASE_DEMO_FRAMES"])
CHROME = os.getenv("CHROMIUM_EXECUTABLE")

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=CHROME,
        args=["--no-sandbox", "--disable-dev-shm-usage", "--single-process", "--no-zygote"] if CHROME else [])
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
    page.goto(BASE, wait_until="networkidle")
    assert page.request.get(BASE + "/api/v1/health").json()["demo_seed"] is True
    expect(page.locator(".room-card")).to_have_count(6)

    def shot(label):
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        page.screenshot(path=str(OUT / f"{label}.png"))

    def signin(role):
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_role("button", name=role + " demo").click()
        expect(page.get_by_role("button", name="Sign out")).to_be_visible()

    shot("01-explore")
    cards = page.locator(".room-card")
    cards.first.scroll_into_view_if_needed()
    shot("02-listings")
    compare = page.get_by_role("button", name="Add to comparison:", exact=False)
    compare.first.click()
    compare.first.click()
    page.get_by_role("button", name="Compare rooms", exact=True).click()
    expect(page.get_by_role("dialog", name="Compare rooms")).to_be_visible()
    shot("03-compare")
    page.get_by_role("button", name="Clear comparison").last.click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    cards.first.get_by_role("button", name="View details").click()
    page.get_by_role("button", name="Monthly cost calculator").click()
    calculator = page.get_by_role("dialog", name="Monthly cost calculator")
    calculator.get_by_label("Food (₹/month)", exact=True).fill("1200")
    calculator.get_by_label("Utilities (₹/month)", exact=True).fill("500")
    calculator.get_by_label("Travel (₹/month)", exact=True).fill("300")
    shot("04-monthly-budget")
    page.keyboard.press("Escape")
    page.reload(wait_until="networkidle")
    signin("Room seeker")
    page.get_by_role("button", name="Explore", exact=True).click()
    page.get_by_role("button", name="View details").first.click()
    page.get_by_role("button", name="Message owner").click()
    page.get_by_role("textbox", name="Message").fill("Hello! Is a visit possible this week?")
    page.get_by_role("button", name="Send message").click()
    expect(page.locator(".message-body")).to_contain_text("Is a visit possible")
    shot("05-private-chat")
    page.get_by_role("button", name="Roommate matching", exact=True).click()
    page.get_by_label("Show my profile in roommate matching").check()
    page.get_by_label("Preferred city").fill("Nagpur")
    page.get_by_label("Maximum monthly budget (₹)").fill("5000")
    page.get_by_label("Daily schedule").select_option("early")
    page.get_by_label("Cleanliness").select_option("structured")
    page.get_by_label("Noise preference").select_option("quiet")
    fixture = page.request.post(BASE + "/api/v1/auth/register", data={
        "name": "Fictional roommate", "email": "demo-roommate@test.invalid",
        "password": "FictionalDemo123!", "role": "seeker"})
    assert fixture.ok, fixture.text()
    profile = {"enabled": True, "city": "Nagpur", "budget_max": 5500,
               "schedule": "early", "cleanliness": "structured", "quiet": "quiet"}
    assert page.request.post(BASE + "/api/v1/roommate/profile", data=profile,
        headers={"Authorization": "Bearer " + fixture.json()["access_token"]}).ok
    page.get_by_role("button", name="Save roommate preferences").click()
    expect(page.get_by_text("Anonymous roommate 1", exact=True)).to_be_visible()
    shot("06-roommate-matching")
    page.get_by_role("button", name="Sign out").click()
    signin("Owner")
    expect(page.locator(".owner-item").first).to_be_visible()
    shot("07-owner-dashboard")
    page.get_by_role("button", name="View analytics").click()
    expect(page.get_by_text("Saved by seekers", exact=True).first).to_be_visible()
    shot("08-owner-analytics")
    page.get_by_role("button", name="Notifications", exact=True).click()
    expect(page.get_by_text("New message", exact=True).first).to_be_visible()
    shot("09-notifications")
    browser.close()
