"""Property CTA regression. Uses disposable fictional accounts only."""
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
    response = page.goto(BASE, wait_until="networkidle")
    assert response.headers["cache-control"] == "no-cache, must-revalidate"
    assert page.request.get(BASE + "/api/v1/health").headers["cache-control"] == "no-store"
    cta = page.locator(".owner-cta").get_by_role("button", name="List your property")
    # A first-time owner gets a registration form, not generic seeker sign-in.
    cta.click()
    auth = page.get_by_role("dialog", name="List your property")
    expect(auth).to_be_visible()
    auth.get_by_label("Full name").fill("Fictional property owner")
    auth.get_by_label("Email address").fill("owner-entry@test.invalid")
    auth.get_by_label("Password").fill("FixtureOwner123!")
    auth.get_by_role("button", name="Create owner account", exact=True).click()
    form = page.get_by_role("dialog", name="Add a new listing")
    expect(form).to_be_visible()
    form.get_by_label("Title", exact=True).fill("Fictional CTA room")
    form.get_by_label("Room description").fill("Fictional test room; not real accommodation.")
    form.get_by_label("City", exact=True).fill("Nagpur")
    form.get_by_label("Locality").fill("Fixture locality")
    form.get_by_label("Full address").fill("Fictional test address")
    form.get_by_label("Monthly rent (₹)").fill("3600")
    # Client-side validation prevents failed requests and storage waste.
    rent = form.get_by_label("Monthly rent (₹)")
    rent.fill("0")
    assert not rent.evaluate("(el) => el.checkValidity()")
    rent.fill("3600")
    field = form.get_by_label("Upload room photos")
    uploads = []
    page.on("request", lambda req: uploads.append(req.url) if req.method == "POST" and req.url.endswith("/api/v1/uploads") else None)
    sample = {"name":"fixture.jpg", "mimeType":"image/jpeg", "buffer":b"fake"}
    field.set_input_files([dict(sample, name=f"fixture-{i}.jpg") for i in range(11)])
    expect(form.get_by_role("alert")).to_contain_text("up to 10 photos")
    field.set_input_files({"name":"oversized.jpg", "mimeType":"image/jpeg", "buffer":b"x"*(8*1024*1024+1)})
    expect(form.get_by_role("alert")).to_contain_text("8 MB or smaller")
    field.set_input_files({"name":"fixture.txt", "mimeType":"text/plain", "buffer":b"test"})
    expect(form.get_by_role("alert")).to_contain_text("JPEG, PNG or WEBP")
    assert not uploads, uploads
    field.set_input_files("frontend/public/images/room-1.jpg")
    expect(form.locator(".photo-preview img")).to_have_count(1)
    expect(form).to_contain_text("1 of 10 photos")
    form.get_by_label("Latitude (optional)").fill("21.15")
    form.get_by_role("button", name="Save listing").click()
    expect(form.get_by_role("alert")).to_contain_text("Enter both latitude and longitude")
    form.get_by_label("Longitude (optional)").fill("79.08")
    form.get_by_role("button", name="Save listing").click()
    expect(form).to_have_count(0)
    expect(page.locator(".owner-item").filter(has_text="Fictional CTA room")).to_be_visible()
    page.get_by_role("button", name="Explore", exact=True).click()
    cta.click()
    expect(form).to_be_visible()
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)
    page.get_by_role("button", name="Sign out").click()
    # Header and footer both work, including on mobile.
    page.get_by_role("button", name="List your property", exact=True).first.click()
    expect(auth).to_be_visible()
    auth.get_by_role("button", name="Sign in as owner").click()
    login = page.get_by_role("dialog", name="Sign in as a property owner")
    expect(login).to_be_visible()
    login.get_by_label("Email address").fill("owner-entry@test.invalid")
    login.get_by_label("Password").fill("FixtureOwner123!")
    login.get_by_role("button", name="Sign in", exact=True).click()
    expect(form).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Sign out").click()
    # A seeker must use a separate owner account; an incorrect role cannot
    # silently change the active session.
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.get_by_role("button", name="Room seeker demo").click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    cta.click()
    expect(auth).to_contain_text("Your current account is not an owner account")
    auth.get_by_role("button", name="Sign in as owner").click()
    login.get_by_label("Email address").fill("student@example.com")
    login.get_by_label("Password").fill("DemoPass123!")
    login.get_by_role("button", name="Sign in", exact=True).click()
    expect(login).to_contain_text("This is not an owner account")
    login.get_by_label("Email address").fill("owner-entry@test.invalid")
    login.get_by_label("Password").fill("FixtureOwner123!")
    login.get_by_role("button", name="Sign in", exact=True).click()
    expect(form).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".owner-item").filter(has_text="Fictional CTA room")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()
    page.set_viewport_size({"width": 390, "height": 844})
    cta.click()
    expect(auth).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors, errors
    browser.close()
    print("Property CTA passed: guest registration, listing save, direct owner form, role switching and mobile.")
