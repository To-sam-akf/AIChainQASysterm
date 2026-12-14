"""Shared isolated Vite/Chrome fixture with intercepted application APIs."""
import base64
import json
import os
import shutil
import pytest

@pytest.fixture
def page():
    url = os.getenv("AIKA_WEB_TEST_URL")
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not url or not chrome:
        pytest.skip("set AIKA_WEB_TEST_URL and install Chrome/Chromium to run browser checks")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True, args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        node_id = base64.urlsafe_b64encode(json.dumps(["IndustryConcept", "液冷"]).encode()).decode().rstrip("=")
        node = {"id": node_id, "name": "液冷", "type": "IndustryConcept"}
        conversation = {"id": "fixture-session", "title": "测试对话", "created_at": "2026-11-27T10:00:00", "updated_at": "2026-11-27T10:00:00", "turn_count": 0, "preview": "", "turns": [], "pinned": False}
        doc = {"document_id": "fixture", "title": "测试资料", "source_type": "text", "source_url": "", "filename": "", "status": "ready", "semantic_status": "not_configured", "error": "", "active_version": 1, "tags": [], "topic": "", "company": "", "raw_text": "测试资料原文", "created_at": "2026-11-27"}

        def api(route):
            path = route.request.url.split("/api/", 1)[-1]
            if path.startswith("knowledge/documents?"):
                data = {"documents": [doc]}
            elif path.startswith("knowledge/documents/fixture"):
                data = doc
            elif path.startswith("graph/entities?"):
                data = {"items": [node]}
            elif path.startswith("graph/entities/"):
                data = {"node": node, "items": [], "total": 0, "offset": 0}
            elif path.startswith("graph/summary"):
                data = {"relation_options": {"全部关系": ""}}
            elif path == "status":
                data = {"settings": {"thinking_enabled": False, "reasoning_effort": "low", "reasoning_efforts": ["low", "medium", "high"]}}
            elif path == "examples":
                data = {"examples": []}
            elif path == "conversations":
                data = {"conversations": [conversation]}
            elif path == "conversations/fixture-session/pin":
                conversation["pinned"] = json.loads(route.request.post_data)["pinned"]
                data = conversation
            elif path == "conversations/fixture-session":
                data = conversation
            elif path == "agent/roles":
                data = {"roles": []}
            else:
                route.fulfill(status=404, content_type="application/json", body="{}")
                return
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data))

        page.route("**/api/**", api)
        page.goto(url, wait_until="networkidle")
        yield page
        browser.close()
        assert not errors, "browser errors: " + "; ".join(errors)
