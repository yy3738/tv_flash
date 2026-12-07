"""实测前端自动刷新节奏：Playwright 开页面 → 自动刷新 → 超快档 → 统计 10 秒内画面更新次数。

前置：服务端运行、电视端在线。
运行：python tools/measure_refresh.py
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
    page.wait_for_timeout(1500)

    # 先开自动刷新（关闭时频率选择是禁用的），再切"超快"
    page.click(".el-switch")
    page.wait_for_timeout(500)
    page.click("text=超快")
    page.wait_for_timeout(500)

    page.evaluate(
        """() => {
            window.__frames = [];
            const img = document.querySelector('.shot');
            if (!img) { window.__frames = null; return; }
            const obs = new MutationObserver(() => window.__frames.push(performance.now()));
            obs.observe(img, { attributes: true, attributeFilter: ['src'] });
        }"""
    )
    page.wait_for_timeout(10000)
    frames = page.evaluate("window.__frames")
    if frames is None:
        print("没有找到画面元素（可能未选设备成功）")
    elif len(frames) < 2:
        print("10 秒内画面更新次数:", len(frames) if frames else 0)
    else:
        gaps = [frames[i + 1] - frames[i] for i in range(len(frames) - 1)]
        print(f"10s 内更新 {len(frames)} 帧；平均间隔 {sum(gaps)/len(gaps):.0f} ms；"
              f"最大间隔 {max(gaps):.0f} ms")
    browser.close()
