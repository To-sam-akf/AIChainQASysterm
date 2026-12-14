"""Opt-in browser checks against a separately started local Vite server.

AIKA_WEB_TEST_URL=http://127.0.0.1:5179 pytest -q tests/test_workspace_browser.py
All application API calls are intercepted; no user conversations are written.
"""
import base64
import json
import os
import shutil

import pytest

pytestmark = pytest.mark.integration




def test_inspector_layout_and_graph_survive_navigation(page):
    page.get_by_role("button", name="知识库", exact=True).click()
    page.locator(".knowledge-item .context-host > button").first.click()
    panel = page.get_by_role("complementary", name="资料详情")
    panel.wait_for()
    original = panel.bounding_box()["width"]
    panel.get_by_role("separator").focus()
    page.keyboard.press("ArrowLeft")
    assert panel.bounding_box()["width"] > original
    page.get_by_role("button", name="紧凑视图").click()
    page.reload(wait_until="networkidle")
    page.get_by_role("button", name="知识库", exact=True).click()
    page.get_by_role("button", name="详细视图").wait_for()
    assert page.get_by_role("button", name="详细视图").is_visible()
    page.get_by_role("button", name="产业链图谱", exact=True).click()
    page.get_by_role("button", name="液冷", exact=True).first.click()
    page.locator(".space-graph canvas").wait_for()
    page.evaluate("window.testCanvas = document.querySelector('.space-graph canvas')")
    page.get_by_role("button", name="列表视图").click()
    page.get_by_role("button", name="图谱视图").click()
    page.get_by_role("button", name="数据概览", exact=True).click()
    page.get_by_role("button", name="产业链图谱", exact=True).click()
    assert page.evaluate("window.testCanvas === document.querySelector('.space-graph canvas')")
    assert "液冷" in page.get_by_role("complementary", name="详情").inner_text()
    page.set_viewport_size({"width": 390, "height": 844})
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    page.get_by_role("button", name="切换侧栏").click()
    page.wait_for_timeout(300)
    assert page.locator(".sidebar").bounding_box()["x"] == 0


def test_context_pin_and_command_keyboard(page):
    item = page.locator(".history-item").filter(has_text="测试对话")
    item.wait_for()
    item.click(button="right")
    page.get_by_role("menuitem", name="置顶", exact=True).click()
    page.get_by_role("button", name="对话操作：测试对话").click()
    page.get_by_role("menuitem", name="取消置顶", exact=True).wait_for()
    page.keyboard.press("Escape")
    assert not page.get_by_role("menu").count()
    page.keyboard.press("Control+k")
    page.locator(".command-dialog input").fill("数据概览")
    page.keyboard.press("Enter")
    assert page.locator(".page-header h1").inner_text() == "数据概览"
    page.keyboard.press("Control+b")
    page.reload(wait_until="networkidle")
    assert "sidebar-hidden" in page.locator(".app-shell").get_attribute("class")

from tests.support.browser import page
