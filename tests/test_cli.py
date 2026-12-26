"""Tests for CLI commands without live catalog access"""

from types import SimpleNamespace

import pytest

from src import cli, library_config as config, library_service as service
from src.library_setup import UnknownSystem

VALID_CONFIG = """
slug: cerritos-library
name: Cerritos Library
system: innovative
tools:
  search_catalog:
    url_template: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result_selector: ".result"
    fields:
      title: {selector: "a.title", required: true}
      availability: {selector: ".avail", required: true}
"""


def test_cmd_prompt_creates_prompt_and_draft(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(service, "fetch_url", lambda url: "<html>Steelheart</html>")
    monkeypatch.setattr(service, "snapshot_tree", lambda html, query: "Steelheart " * 40)
    monkeypatch.setattr(
        service, "build_snapshot_prompt", lambda name, url, html, query: "compile prompt"
    )
    args = SimpleNamespace(
        name="New Library",
        search_url="https://example.org/search?q=Steelheart",
        query="Steelheart",
        out=None,
    )

    cli.cmd_prompt(args)

    prompt_path = tmp_path / "new-library.prompt.txt"
    draft_path = tmp_path / "new-library.yaml"
    assert prompt_path.read_text() == "compile prompt"
    draft = draft_path.read_text()
    assert "slug: new-library" in draft
    assert "https://example.org/search?q={query}" in draft
    assert "TODO" in draft
    out = capsys.readouterr().out
    assert "draft config:" in out
    assert "cli save" in out

    draft_path.write_text("model output, do not overwrite")
    cli.cmd_prompt(args)
    assert draft_path.read_text() == "model output, do not overwrite"
    assert "existing, kept" in capsys.readouterr().out


def test_cmd_save_valid(tmp_path, monkeypatch, capsys):
    draft_path = tmp_path / "new-library.yaml"
    draft_path.write_text("slug: new-library\n")
    monkeypatch.setattr(
        service,
        "save_validated_config",
        lambda cfg: {"path": "library_configs/new-library.yaml", "coverage": {"availability": 0.9}},
    )

    cli.cmd_save(SimpleNamespace(path=str(draft_path)))

    out = capsys.readouterr().out
    assert "saved: library_configs/new-library.yaml" in out
    assert "availability" in out


def test_cmd_save_invalid_writes_repair_prompt(tmp_path, monkeypatch):
    draft_path = tmp_path / "new-library.yaml"
    draft_path.write_text(
        "slug: new-library\n"
        "name: New Library\n"
        "tools:\n"
        "  search_catalog:\n"
        "    url_template: 'https://example.org/search?q={query}'\n"
    )
    monkeypatch.setattr(cli, "DRAFTS_DIR", tmp_path)

    def fake_save(cfg):
        raise ValueError("availability coverage too low")

    monkeypatch.setattr(service, "save_validated_config", fake_save)
    monkeypatch.setattr(service, "fetch_url", lambda url: "<html>Steelheart</html>")
    monkeypatch.setattr(
        service,
        "build_repair_prompt",
        lambda config_text, error, html: f"repair: {error}\n{html}\n{config_text}",
    )

    with pytest.raises(SystemExit, match="invalid config"):
        cli.cmd_save(SimpleNamespace(path=str(draft_path)))

    repair = (tmp_path / "new-library.repair.txt").read_text()
    assert "availability coverage too low" in repair
    assert "Steelheart" in repair
    assert draft_path.exists()


def test_cmd_setup_known_system(monkeypatch, capsys):
    monkeypatch.setattr(
        service,
        "setup_from_template",
        lambda name, search_url: {
            "system": "bibliocommons",
            "results": {"Steelheart": [{"title": "Steelheart"}]},
            "coverage": {"availability": 1.0},
        },
    )
    args = SimpleNamespace(name="Glendale Library", search_url="https://example.org")

    cli.cmd_setup(args)

    out = capsys.readouterr().out
    assert "detected: bibliocommons" in out
    assert 'test query on the book "Steelheart"' in out
    assert "model calls: 0" in out


def test_cmd_setup_unknown_system(monkeypatch, capsys):
    def fake_setup(name, search_url):
        raise UnknownSystem("<html>results</html>")

    monkeypatch.setattr(service, "setup_from_template", fake_setup)
    monkeypatch.setattr(service, "build_snapshot_prompt", lambda name, url, html: "compile prompt")
    args = SimpleNamespace(name="New Library", search_url="https://example.org")

    cli.cmd_setup(args)

    assert "compile prompt" in capsys.readouterr().out


def test_cmd_list_and_search(tmp_path, monkeypatch, capsys):
    (tmp_path / "cerritos-library.yaml").write_text(VALID_CONFIG)
    monkeypatch.setattr(config, "LIBRARY_CONFIGS_DIR", tmp_path)
    monkeypatch.setattr(service, "LIBRARY_CONFIGS_DIR", tmp_path)
    monkeypatch.setattr(
        service, "fetch_html", lambda cfg, tool_name, query: "<html>Steelheart</html>"
    )
    monkeypatch.setattr(
        service,
        "run_tool",
        lambda cfg, tool_name, html: [{"title": "Steelheart", "availability": "CHECK SHELF"}],
    )

    cli.cmd_list(SimpleNamespace())
    cli.cmd_search(SimpleNamespace(library="cerritos-library", query="Steelheart"))

    out = capsys.readouterr().out
    assert "cerritos-library: Cerritos Library (innovative)" in out
    assert "CHECK SHELF" in out


def test_cmd_save_missing_draft(tmp_path):
    with pytest.raises(SystemExit, match="draft config not found"):
        cli.cmd_save(SimpleNamespace(path=str(tmp_path / "missing.yaml")))
