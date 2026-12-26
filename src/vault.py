"""Encrypted local credential vault"""

import base64
import json
import os
import pathlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = pathlib.Path(__file__).resolve().parents[1]
VAULT_DIR = ROOT / ".library-mcp"
VAULT_PATH = VAULT_DIR / "vault.json"
KEY_PATH = VAULT_DIR / "vault.key"


def _b64encode(value: bytes) -> str:
    """Encode bytes for JSON storage"""
    return base64.b64encode(value).decode()


def _b64decode(value: str) -> bytes:
    """Decode JSON-stored bytes"""
    return base64.b64decode(value.encode())


def _load_key(create: bool = False) -> bytes:
    """Load or create the local vault key"""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    if KEY_PATH.exists():
        return _b64decode(KEY_PATH.read_text().strip())
    if not create:
        raise ValueError("credential vault key missing")
    key = AESGCM.generate_key(bit_length=256)
    KEY_PATH.write_text(_b64encode(key) + "\n")
    KEY_PATH.chmod(0o600)
    return key


def _load_vault() -> dict:
    """Load encrypted vault file"""
    if not VAULT_PATH.exists():
        return {"version": 1, "libraries": {}}
    return json.loads(VAULT_PATH.read_text())


def _save_vault(vault: dict) -> None:
    """Save encrypted vault file"""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    VAULT_PATH.write_text(json.dumps(vault, indent=2) + "\n")
    VAULT_PATH.chmod(0o600)


def list_credentials() -> list[str]:
    """List library slugs with stored credentials"""
    return sorted(_load_vault().get("libraries", {}).keys())


def has_credentials(slug: str) -> bool:
    """Check whether credentials exist for one library"""
    return slug in _load_vault().get("libraries", {})


def set_credentials(slug: str, username: str, password: str) -> None:
    """Encrypt and store credentials for one library"""
    key = _load_key(create=True)
    nonce = os.urandom(12)
    plaintext = json.dumps({"username": username, "password": password}).encode()
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, slug.encode())
    vault = _load_vault()
    vault.setdefault("libraries", {})[slug] = {
        "nonce": _b64encode(nonce),
        "ciphertext": _b64encode(ciphertext),
    }
    _save_vault(vault)


def get_credentials(slug: str) -> dict | None:
    """Decrypt credentials for local login code only"""
    entry = _load_vault().get("libraries", {}).get(slug)
    if entry is None:
        return None
    key = _load_key()
    plaintext = AESGCM(key).decrypt(
        _b64decode(entry["nonce"]),
        _b64decode(entry["ciphertext"]),
        slug.encode(),
    )
    return json.loads(plaintext.decode())


def remove_credentials(slug: str) -> bool:
    """Remove stored credentials for one library"""
    vault = _load_vault()
    libraries = vault.setdefault("libraries", {})
    if slug not in libraries:
        return False
    del libraries[slug]
    _save_vault(vault)
    return True
