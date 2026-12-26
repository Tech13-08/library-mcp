import pytest
from cryptography.exceptions import InvalidTag

from src import vault


def test_vault_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "VAULT_DIR", tmp_path)
    monkeypatch.setattr(vault, "VAULT_PATH", tmp_path / "vault.json")
    monkeypatch.setattr(vault, "KEY_PATH", tmp_path / "vault.key")

    vault.set_credentials("la-county-library", "123456789", "1234")

    assert vault.list_credentials() == ["la-county-library"]
    assert vault.has_credentials("la-county-library")
    assert vault.get_credentials("la-county-library") == {
        "username": "123456789",
        "password": "1234",
    }
    raw = (tmp_path / "vault.json").read_text()
    assert "123456789" not in raw
    assert '"1234"' not in raw

    assert vault.remove_credentials("la-county-library")
    assert vault.get_credentials("la-county-library") is None


def test_vault_entry_cannot_move_between_libraries(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "VAULT_DIR", tmp_path)
    monkeypatch.setattr(vault, "VAULT_PATH", tmp_path / "vault.json")
    monkeypatch.setattr(vault, "KEY_PATH", tmp_path / "vault.key")

    vault.set_credentials("la-county-library", "123456789", "1234")
    data = vault._load_vault()
    data["libraries"]["cerritos-library"] = data["libraries"]["la-county-library"]
    vault._save_vault(data)

    with pytest.raises(InvalidTag):
        vault.get_credentials("cerritos-library")
