"""Unit tests for the pure-Python GitHub deployment helper."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from scripts.deploy_to_github import (
    CLEAN_HISTORY_BYTES,
    CLEAN_MANIFEST_BYTES,
    collect_project_files,
    encrypt_github_secret,
    parse_deploy_env,
)


def test_parse_deploy_env_handles_bom_quotes_and_spaces(tmp_path: Path) -> None:
    env_file = tmp_path / ".deploy.env"
    env_content = (
        "\ufeff# Comment line\n"
        'GITHUB_TOKEN="ghp_test_token_123"\n'
        "GITHUB_REPO_NAME='daily-briefing'\n"
        "GEMINI_API_KEY=AIzaTestKey123\n"
        "GMAIL_USER=student@gmail.com\n"
        "GMAIL_APP_PASSWORD=abcd efgh ijkl mnop\n"
    )
    env_file.write_bytes(env_content.encode("utf-8"))

    parsed = parse_deploy_env(env_file)
    assert parsed["GITHUB_TOKEN"] == "ghp_test_token_123"
    assert parsed["GITHUB_REPO_NAME"] == "daily-briefing"
    assert parsed["GEMINI_API_KEY"] == "AIzaTestKey123"
    assert parsed["GMAIL_USER"] == "student@gmail.com"
    assert parsed["GMAIL_APP_PASSWORD"] == "abcdefghijklmnop"


def test_parse_deploy_env_raises_when_missing_required(tmp_path: Path) -> None:
    env_file = tmp_path / ".deploy.env"
    env_file.write_text(
        "GITHUB_TOKEN=ghp_abc\n"
        "GITHUB_REPO_NAME=daily-briefing\n"
        "GEMINI_API_KEY=\n"
        "GMAIL_USER=student@gmail.com\n"
        "GMAIL_APP_PASSWORD=\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        parse_deploy_env(env_file)


def test_parse_deploy_env_supports_resend_fallback(tmp_path: Path) -> None:
    env_file = tmp_path / ".deploy.env"
    env_file.write_text(
        "GITHUB_TOKEN=ghp_abc\n"
        "GITHUB_REPO_NAME=daily-briefing\n"
        "GEMINI_API_KEY=AQ.testkey\n"
        "GMAIL_USER=student@gmail.com\n"
        "GMAIL_APP_PASSWORD=\n"
        "RESEND_API_KEY=re_12345\n",
        encoding="utf-8",
    )

    parsed = parse_deploy_env(env_file)
    assert parsed["RESEND_API_KEY"] == "re_12345"
    assert "GMAIL_APP_PASSWORD" not in parsed


def test_collect_project_files_posix_paths_and_exclusions() -> None:
    project_root = Path(__file__).resolve().parent.parent
    files = collect_project_files(project_root)

    assert ".github/workflows/daily_briefing.yml" in files
    assert "docs/.nojekyll" in files
    assert "docs/index.html" in files
    assert "src/main.py" in files
    assert files.get("docs/manifest.json") == CLEAN_MANIFEST_BYTES
    assert files.get("data/history.json") == CLEAN_HISTORY_BYTES

    for key in files:
        assert "\\" not in key
        assert not key.endswith(".env")
        assert key != ".deploy.env"
        assert not key.startswith("output/")
        assert not key.startswith("docs/reports/")
        assert "__pycache__/" not in key
        assert ".pytest_cache/" not in key


def test_encrypt_github_secret_roundtrip() -> None:
    nacl_encoding = pytest.importorskip("nacl.encoding")
    nacl_public = pytest.importorskip("nacl.public")

    private_key = nacl_public.PrivateKey.generate()
    public_key_b64 = private_key.public_key.encode(nacl_encoding.Base64Encoder()).decode("utf-8")

    secret_plain = "AIzaSyExampleSecretValue123"
    ciphertext_b64 = encrypt_github_secret(public_key_b64, secret_plain)

    unseal_box = nacl_public.SealedBox(private_key)
    decrypted = unseal_box.decrypt(base64.b64decode(ciphertext_b64)).decode("utf-8")
    assert decrypted == secret_plain
