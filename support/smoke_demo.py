"""Exercise the synthetic Compose demo only."""
import os
from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

settings = dotenv_values(Path(__file__).resolve().parents[1] / ".demo.env")
origin = "http://localhost:" + os.getenv("DEMO_PORT", "18800")
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1280, "height": 860})
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: print(r.status, r.url.split("?")[0]) if r.status >= 400 else None)
    page.goto(origin + "/login")
    page.locator('[name=username]').fill("demo")
    page.locator('[name=password]').fill(settings["DEMO_PASSWORD"])
    page.locator("button[type=submit]").click()
    page.get_by_text("模拟数据", exact=True).first.wait_for()
    page.locator("a[href='#recommend']").first.click()
    page.locator("form[data-form=assist]").wait_for()
    page.locator("input[name=share]").check()
    page.get_by_text("分析所选岗位",exact=True).click()
    page.locator(".analysis-fact").first.wait_for()
    assert "结合当前简历" in page.locator("form[data-form=assist]").inner_text()
    print(page.locator("form[data-form=assist] section strong").first.inner_text())
    page.locator("a[href='#settings']").first.click()
    page.locator("form[data-form=settings]").wait_for()
    page.locator("a[href='#recommend']").first.click()
    page.locator("form[data-form=assist]").wait_for()
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    assert not errors, errors
    print("Passed login, selected job analysis, preferences, mobile width.")
    browser.close()
