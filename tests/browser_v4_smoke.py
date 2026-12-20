"""V0.4 isolated end-to-end workflow using fictional accounts and demo listings."""
import os
from datetime import datetime, timedelta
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

    result = page.goto(BASE, wait_until="networkidle")
    assert result.headers["x-content-type-options"] == "nosniff"
    assert result.headers["x-frame-options"] == "DENY"
    assert page.request.get(BASE + "/api/v1/health").headers["cache-control"] == "no-store"
    expect(page.locator(".room-card")).to_have_count(6)
    signin("Room seeker")
    page.get_by_role("button", name="Roommate matching", exact=True).click()
    expect(page.get_by_role("heading", name="Roommate matching", exact=True)).to_be_visible()
    profile_toggle = page.get_by_label("Show my profile in roommate matching")
    expect(profile_toggle).not_to_be_checked()
    profile_toggle.check()
    page.get_by_label("Preferred city").fill("Nagpur")
    page.get_by_label("Maximum monthly budget (₹)").fill("5000")
    page.get_by_label("Daily schedule").select_option("early")
    page.get_by_label("Cleanliness").select_option("structured")
    page.get_by_label("Noise preference").select_option("quiet")
    with page.expect_response(lambda r: "/api/v1/roommate/profile" in r.url and r.request.method == "POST") as save_info:
        page.get_by_role("button", name="Save roommate preferences").click()
    saved = save_info.value
    assert saved.ok, saved.text()
    expect(page.get_by_role("heading", name="Compatible roommates")).to_be_visible()
    # A second explicitly fictional opted-in seeker with identical preferences.
    fixture = page.request.post(BASE + "/api/v1/auth/register", data={
        "name": "Anonymous Fictional Fixture", "email": "roommate-fixture@test.invalid",
        "password": "FictionalTest123!", "role": "seeker",
    })
    assert fixture.ok, fixture.text()
    token = fixture.json()["access_token"]
    fixture_profile = page.request.post(BASE + "/api/v1/roommate/profile",
        data=saved.request.post_data_json, headers={"Authorization": "Bearer " + token})
    assert fixture_profile.ok, fixture_profile.text()
    page.get_by_role("button", name="Explore", exact=True).click()
    page.get_by_role("button", name="Roommate matching", exact=True).click()
    expect(page.get_by_role("heading", name="Compatible roommates")).to_be_visible()
    expect(page.get_by_text("100%", exact=False).first).to_be_visible()
    expect(page.get_by_text("Anonymous Fictional Fixture", exact=False)).to_have_count(0)
    expect(page.get_by_text("roommate-fixture@test.invalid", exact=False)).to_have_count(0)
    page.get_by_role("button", name="Explore", exact=True).click()
    page.get_by_role("button", name="View details").first.click()
    page.get_by_role("button", name="Message owner").click()
    page.get_by_role("textbox", name="Message").fill("Fictional V0.4 test message")
    page.get_by_role("button", name="Send message").click()
    expect(page.locator(".message-body")).to_contain_text("Fictional V0.4 test message")
    page.get_by_role("button", name="Explore", exact=True).click()
    page.get_by_role("button", name="View details").first.click()
    page.get_by_role("button", name="Request a visit").click()
    page.locator("input[type=datetime-local]").fill((datetime.now()+timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"))
    page.get_by_role("button", name="Send visit request").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    signout()

    signin("Owner")
    page.get_by_role("button", name="View analytics").click()
    expect(page.get_by_role("heading", name="Owner analytics")).to_be_visible()
    for label in ["Saved by seekers", "Conversations", "Visit requests", "Pending visits"]:
        expect(page.get_by_text(label, exact=True).first).to_be_visible()
    page.get_by_role("button", name="Notifications", exact=True).click()
    expect(page.get_by_role("heading", name="Notifications", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Mark as read", exact=True)).to_have_count(2)
    page.get_by_role("button", name="Mark as read", exact=True).first.click()
    expect(page.get_by_role("button", name="Mark as read", exact=True)).to_have_count(1)
    page.get_by_role("button", name="Mark all as read").click()
    expect(page.get_by_role("button", name="Mark as read", exact=True)).to_have_count(0)
    page.get_by_role("button", name="View visits").first.click()
    page.get_by_role("button", name="Accept", exact=True).first.click()
    expect(page.locator(".status.accepted").first).to_be_visible()
    signout()

    signin("Room seeker")
    page.get_by_role("button", name="Notifications", exact=True).click()
    expect(page.get_by_role("heading", name="Notifications", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Mark as read", exact=True)).to_have_count(1)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Notification mobile overflow"
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.get_by_role("button", name="Roommate matching", exact=True).click()
    expect(profile_toggle).to_be_checked()
    profile_toggle.uncheck()
    page.get_by_role("button", name="Save roommate preferences").click()
    expect(profile_toggle).not_to_be_checked()
    assert not errors, errors
    browser.close()
    print("V0.4 browser regression passed: privacy, roommate opt-in/out, owner analytics, message and visit notifications, mobile and headers.")
