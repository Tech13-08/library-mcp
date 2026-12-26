"""Tests for compile and repair prompt assembly"""

from src.library_prompt import build_repair_prompt, build_snapshot_prompt

HTML = """
<html><body>
<div class="result">
  <a class="title">Steelheart</a>
  <span class="avail">Available</span>
</div>
</body></html>
"""


def _assert_new_schema(prompt):
    assert "slug:" in prompt
    assert "url_template" in prompt
    assert "result_selector" in prompt
    assert "url_pattern" not in prompt
    assert "version: 2" not in prompt
    assert "\nsite:" not in prompt
    assert "result: {selector" not in prompt


def test_build_snapshot_prompt():
    prompt = build_snapshot_prompt("New Library", "https://example.org/search?q=Steelheart", HTML)

    assert "New Library" in prompt
    assert "https://example.org/search?q=Steelheart" in prompt
    assert "{query}" in prompt
    assert "Steelheart" in prompt
    _assert_new_schema(prompt)


def test_build_repair_prompt():
    config_text = "slug: new-library\nname: New Library\ntools: {}\n"
    prompt = build_repair_prompt(config_text, "availability coverage too low", HTML)

    assert "availability coverage too low" in prompt
    assert config_text in prompt
    assert "Steelheart" in prompt
    _assert_new_schema(prompt)
