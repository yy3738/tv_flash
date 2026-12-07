"""响应式布局冒烟（Playwright）：手机 375x812 与桌面 1280 宽各走一遍。

前置：服务端运行（127.0.0.1:8080）、`python -m playwright install chromium` 已执行。
运行：python tools/verify_mobile.py
截图输出到系统临时目录的 tvflash_shots/。
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = Path(tempfile.gettempdir()) / "tvflash_shots"
OUT.mkdir(exist_ok=True)


def login(page):
    page.goto(BASE)
    page.fill('input[placeholder="密码"]', "admin123")
    page.click('button:has-text("登录")')
    page.wait_for_timeout(1500)


with sync_playwright() as p:
    browser = p.chromium.launch()

    # ---- 手机竖屏 ----
    page = browser.new_page(viewport={"width": 375, "height": 812})
    login(page)
    page.screenshot(path=str(OUT / "mobile-home.png"))
    print("mobile: aside=", page.locator(".aside").count(),
          "topbar=", page.locator(".topbar").count())

    page.click("text=☰")
    page.wait_for_timeout(800)
    page.screenshot(path=str(OUT / "mobile-drawer.png"))

    page.click("text=客厅电视")
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / "mobile-remote.png"))
    page.close()

    # ---- 桌面回归 ----
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    login(page)
    page.screenshot(path=str(OUT / "desktop-home.png"))
    print("desktop: aside=", page.locator(".aside").count(),
          "topbar=", page.locator(".topbar").count())
    page.close()

    browser.close()

print("SHOTS:", OUT)
