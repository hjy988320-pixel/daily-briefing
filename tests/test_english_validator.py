"""Tests for Kaoyan English 1 (20+10) validator and history deduplication."""

from __future__ import annotations

import copy

from src.llm.kaoyan_english import build_mock_english_bundle, validate_english_bundle


def test_valid_mock_english_bundle_passes() -> None:
    bundle = build_mock_english_bundle("工程热力学与联合循环")
    ok, issues, missing = validate_english_bundle(bundle, learned_vocab_lower=set())
    assert ok is True, f"Unexpected issues: {issues}"
    assert issues == []
    assert missing == []


def test_missing_bold_word_is_caught() -> None:
    bundle = copy.deepcopy(build_mock_english_bundle("储能与电网调度"))
    # Remove bold markers around one word
    bundle["passage_en"] = bundle["passage_en"].replace("**mitigate**", "mitigate")
    ok, issues, missing = validate_english_bundle(bundle, learned_vocab_lower=set())
    assert ok is False
    assert "mitigate" in missing
    assert any("mitigate" in msg for msg in issues)


def test_history_collision_is_caught() -> None:
    bundle = build_mock_english_bundle("储能与电网调度")
    ok, issues, _ = validate_english_bundle(
        bundle,
        learned_vocab_lower={"predominantly", "carbon capture"},
    )
    assert ok is False
    assert any("predominantly" in msg for msg in issues)
    assert any("carbon capture" in msg for msg in issues)


def test_inflected_used_form_passes() -> None:
    bundle = build_mock_english_bundle("热电联产")
    # Confirm inflected phrases like giving rise to / combined-cycle gas turbines work
    assert any(
        w["term"] == "give rise to" and w["used_form"] == "giving rise to"
        for w in bundle["kaoyan_words"]
    )
    assert any(
        w["term"] == "combined-cycle gas turbine"
        and w["used_form"] == "combined-cycle gas turbines"
        for w in bundle["energy_words"]
    )
    ok, _, _ = validate_english_bundle(bundle, learned_vocab_lower=set())
    assert ok is True
