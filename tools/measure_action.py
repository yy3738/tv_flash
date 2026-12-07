"""测量"交互 -> 画面更新"延迟：点画面中心后，首次画面更新距今用时。

前置：服务端运行、电视端在线。
运行：python tools/measure_action.py
"""

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(BASE)
    page.fill('input[placeholder="密码"]', "admin123")
    page.click('button:has-text("登录")')
    page.wait_for_timeout(1500)
    page.click("text=客厅电视")
    page.wait_for_timeout(2500)

    # 真实场景：自动刷新 + 超快档下交互
    page.click(".el-switch")
    page.wait_for_timeout(300)
    page.click("text=超快")
    page.wait_for_timeout(2000)

    if page.locator(".shot").count() == 0:
        print("画面未出现（设备离线？）")
        browser.close()
        raise SystemExit

    page.evaluate(
        """() => {
            window.__marks = { t0: 0, changes: [] };
            const img = document.querySelector('.shot');
            const obs = new MutationObserver(() => window.__marks.changes.push(performance.now()));
            obs.observe(img, { attributes: true, attributeFilter: ['src'] });
        }"""
    )
    page.evaluate("window.__marks.t0 = performance.now()")
    box = page.locator(".shot").bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
    page.wait_for_timeout(2500)

    result = page.evaluate("window.__marks")
    changes = result["changes"]
    print("点击后画面更新次数:", len(changes))
    if changes:
        print("首次更新延迟: %.0f ms" % (changes[0] - result["t0"]))
    browser.close()
