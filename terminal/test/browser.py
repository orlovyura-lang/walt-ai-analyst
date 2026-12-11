"""Optional local smoke test (Python Playwright + Chromium), no remote services."""

import json
from pathlib import Path
import shutil
import subprocess
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2]
with (
    subprocess.Popen(
        ["node", "terminal/test/bridge.mjs"],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as bridge,
    sync_playwright() as pw,
):
    browser = pw.chromium.launch(
        executable_path=shutil.which("chromium") or shutil.which("google-chrome"),
        args=["--no-sandbox"],
    )
    for width, height in [(1024, 768), (390, 844)]:
        page = browser.new_page(
            viewport={"width": width, "height": height}, is_mobile=True, has_touch=True
        )
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def route(r):
            req = r.request
            if req.url.startswith("https://telegram.org/js/"):
                msg = {"sdk": True}
            elif req.url.startswith("https://test.example/"):
                msg = {
                    "url": req.url,
                    "method": req.method,
                    "headers": req.all_headers(),
                    "body": req.post_data,
                }
            else:
                r.abort()
                return
            bridge.stdin.write(json.dumps(msg) + "\n")
            bridge.stdin.flush()
            resp = json.loads(bridge.stdout.readline())
            r.fulfill(
                status=resp.get("status", 200),
                headers=resp.get("headers", {"content-type": "text/javascript"}),
                body=resp["text"],
            )

        page.route("**/*", route)
        page.goto("https://test.example/app/")
        page.get_by_text("Виртуальный баланс", exact=True).wait_for()
        page.get_by_role("button", name="Сделки", exact=True).click()
        page.get_by_role("button", name="+ Добавить сделку").click()
        form = page.locator("form")
        for label, value in [
            ("Актив", "XAU"),
            ("Площадка", "Journal"),
            ("Цена входа", "100"),
            ("Цена выхода", "102"),
            ("Количество", "1"),
            ("Время входа", "2025-01-03T10:00"),
            ("Время выхода", "2025-01-03T12:00"),
        ]:
            form.get_by_label(label, exact=False).fill(value)
        form.get_by_text("Расширенные поля").click()
        form.get_by_label("Фактический чистый результат").fill("1")
        form.get_by_role("button", name="Сохранить").click()
        page.get_by_role("button", name="Разбор", exact=True).first.wait_for()
        page.get_by_role("button", name="Графики", exact=True).click()
        page.locator("canvas").first.wait_for()
        for section in [
            "Статистика",
            "Исследовательский агент",
            "Настройки",
            "Уведомления",
            "Золото",
            "Анализ ошибок",
        ]:
            page.get_by_role("button", name="Разделы", exact=True).click()
            page.get_by_role("button", name=section, exact=True).click()
            assert page.locator("#title").inner_text() == section
        assert not errors, errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.close()
        print(f"{width}×{height}: launch, journal, chart and navigation OK")
    browser.close()
    bridge.stdin.close()
