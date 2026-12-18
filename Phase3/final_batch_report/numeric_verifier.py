"""Deterministic numeric fidelity verifier for Final Batch Report outputs."""

from __future__ import annotations

import re
from typing import Any


_NUMBER_PATTERN = re.compile(r"(?<![A-Za-z0-9_.])[-−]?\d{1,3}(?:,\d{3})*(?:\.\d+)?(?![A-Za-z0-9_.])")
_SCORE_OUT_OF_100_PATTERN = re.compile(r"\b\d{1,3}/100\b")
_SECTION_HEADING_NUM_PATTERN = re.compile(r"(?m)^#{1,4}\s+\d+(?:\.\d+)?\b")
_KNOWN_ALLOWED_CONSTANTS = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "10", "50", "100"}


def _collect_digest_numbers(obj: Any, *, _numbers: set[float] | None = None, _strings: list[str] | None = None) -> tuple[set[float], list[str]]:
    if _numbers is None:
        _numbers = set()
    if _strings is None:
        _strings = []
    if isinstance(obj, bool):
        return _numbers, _strings
    if isinstance(obj, (int, float)):
        fval = float(obj)
        _numbers.add(fval)
        _numbers.add(round(fval, 4))
        _numbers.add(round(fval, 3))
        _numbers.add(round(fval, 2))
        _numbers.add(round(fval, 1))
        if abs(fval) <= 1.0:
            pct = fval * 100.0
            _numbers.add(round(pct, 2))
            _numbers.add(round(pct, 1))
        return _numbers, _strings
    if isinstance(obj, str):
        _strings.append(obj)
        for m in _NUMBER_PATTERN.findall(obj):
            try:
                v = float(m.replace(",", "").replace("−", "-"))
                _numbers.add(v)
                _numbers.add(round(v, 2))
                _numbers.add(round(v, 1))
            except ValueError:
                pass
        return _numbers, _strings
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_digest_numbers(v, _numbers=_numbers, _strings=_strings)
    elif isinstance(obj, list):
        for item in obj:
            _collect_digest_numbers(item, _numbers=_numbers, _strings=_strings)
    return _numbers, _strings


def verify_report_numeric_fidelity(
    report_markdown: str,
    verified_metrics_digest: dict[str, Any] | None = None,
    *,
    extra_grounded_texts: list[str] | None = None,
) -> dict[str, Any]:
    """Contrast concrete decimal/count numbers in report_markdown against the grounded ledger."""
    if not report_markdown or not verified_metrics_digest:
        return {
            "checked": False,
            "cited_verified_count": 0,
            "unmatched_decimal_count": 0,
            "unmatched_samples": [],
            "fidelity_ratio": 1.0,
            "digest_key_values_cited": [],
        }

    grounded_nums, _ = _collect_digest_numbers(verified_metrics_digest)
    if extra_grounded_texts:
        _collect_digest_numbers(extra_grounded_texts, _numbers=grounded_nums)

    # Strip rubric X/100 scores and section numbering like "## 3.1" before scanning decimals/counts
    cleaned_md = _SCORE_OUT_OF_100_PATTERN.sub(" ", report_markdown)
    cleaned_md = _SECTION_HEADING_NUM_PATTERN.sub(" ", cleaned_md)

    raw_tokens = _NUMBER_PATTERN.findall(cleaned_md)
    checked_tokens = 0
    matched_tokens = 0
    unmatched_samples: list[str] = []

    for tok in raw_tokens:
        norm = tok.replace(",", "").replace("−", "-")
        if norm in _KNOWN_ALLOWED_CONSTANTS and "." not in norm:
            continue
        # Focus checks on decimals and large integers (>= 100) to avoid trivial prose ordinals
        is_decimal = "." in norm
        try:
            fval = float(norm)
        except ValueError:
            continue
        if not is_decimal and abs(fval) < 100:
            continue
        checked_tokens += 1
        # Match either exact or rounded within relative/absolute tolerance (1e-3 or 0.06 percentage point)
        is_match = any(
            abs(fval - g) <= max(0.06 if (is_decimal and abs(fval) <= 100) else 0.002, abs(g) * 0.005)
            for g in grounded_nums
        )
        if is_match:
            matched_tokens += 1
        elif tok not in unmatched_samples and len(unmatched_samples) < 15:
            unmatched_samples.append(tok)

    # Check whether key decoded top_values tokens present in VMD were actually surfaced
    digest_key_values_cited: list[str] = []
    vfm = verified_metrics_digest.get("verified_feature_metrics") or {}
    lower_md = report_markdown.lower()
    for feat_name, tools_map in vfm.items():
        if not isinstance(tools_map, dict):
            continue
        dist = tools_map.get("distribution_analysis") or {}
        tops = dist.get("top_values") or {}
        if isinstance(tops, dict):
            for val_str in tops.values():
                if not isinstance(val_str, str):
                    continue
                first_tok = val_str.split("(")[0].strip()
                if first_tok and first_tok not in _KNOWN_ALLOWED_CONSTANTS and first_tok.lower() in lower_md:
                    if first_tok not in digest_key_values_cited:
                        digest_key_values_cited.append(first_tok)

    fidelity_ratio = round(float(matched_tokens / checked_tokens), 4) if checked_tokens > 0 else 1.0
    return {
        "checked": True,
        "checked_numeric_tokens": checked_tokens,
        "cited_verified_count": matched_tokens,
        "unmatched_decimal_count": checked_tokens - matched_tokens,
        "unmatched_samples": unmatched_samples,
        "fidelity_ratio": fidelity_ratio,
        "digest_key_values_cited": digest_key_values_cited[:20],
    }
