"""Hybrid 3-Layer Matching & Calibrated LLM-as-a-Judge Triage Pipeline (E1a).

Implements the protocol frozen in `e1a_e1b_annotation_guide.md` (v1.1) and
`judge_rubric.json` (C0-C3 anchored discrete confidence bands):

  Layer 1 — Deterministic blocking, alias/codebook un-aliasing (for E6/L0),
            and programmatic `signal_match` (used directly for E3a/E3b).
  Layer 2 — Optional blinded LLM-as-a-Judge triage (`--run-judge`) using the
            anchored C0-C3 rubric with verbatim evidence quotes. Zero
            `system`/`run_id` metadata is ever sent to the judge.
  Layer 3 — Anti-anchoring two-tab export for human expert review:
              * `professor_tab_a_blind.csv`  (>=25% stratified random sample;
                NO system, NO run_id, NO judge label/confidence/rationale —
                Cohen's kappa and Gwet's AC1 are computed strictly here).
              * `professor_tab_b_triage.csv` (100% of escalated cases WITH
                judge proposal, C0-C3 band, verbatim quote & rationale).
              * `blind_key_SECRET.json`      (kept in gitignored outputs/).

Modes:
  prepare  Build blind Tab A / triage Tab B CSVs (offline/free unless --run-judge).
  score    Join completed Tab A / Tab B CSVs + blind key and compute raw
           agreement, Cohen's kappa, Gwet's AC1, confusion matrix, adjudication
           queue, and judge calibration per C0-C3 band.

Usage (from nids-smell-audit/):
  ..\\.venv\\Scripts\\python.exe .\\evaluation\\catalogue\\run_matching_triage.py `
      prepare --runs-manifest .\\path\\to\\runs.json --tag dry_run --dry-run

  ..\\.venv\\Scripts\\python.exe .\\evaluation\\catalogue\\run_matching_triage.py `
      score --tab-a .\\evaluation\\outputs\\matching\\e1\\professor_tab_a_blind.csv `
      --tab-b .\\evaluation\\outputs\\matching\\e1\\professor_tab_b_triage.csv `
      --blind-key .\\evaluation\\outputs\\matching\\e1\\blind_key_SECRET.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent

DEFAULT_CATALOGUE = HERE / "reference_catalogue.json"
DEFAULT_RUBRIC = HERE / "judge_rubric.json"
DEFAULT_OUT_ROOT = EVAL_ROOT / "outputs" / "matching"

# Canonical lowercase alphanumeric aliases across NIDS dataset releases
_ALIAS_GROUPS = [
    {"dst port", "destination port", "l4_dst_port", "dport"},
    {"src port", "source port", "l4_src_port", "sport"},
    {"total length of bwd packet", "total length of bwd packets", "totlen bwd pkts"},
    {"total length of fwd packet", "total length of fwd packets", "totlen fwd pkts"},
    {"init fwd win bytes", "init fwd win byts", "init_win_bytes_forward"},
    {"init bwd win bytes", "init bwd win byts", "init_win_bytes_backward"},
    {"avg fwd segment size", "fwd segment size avg"},
    {"avg bwd segment size", "bwd segment size avg"},
    {"normal", "benign", "begnin", "benigntraffic"},
    {"infilteration", "infiltration"},
    {"dos slowhttptest", "dos attacks-slowhttptest"},
    {"dos hulk", "dos attacks-hulk"},
    {"dos goldeneye", "dos attacks-goldeneye"},
    {"ssh-bruteforce", "ssh-patator"},
    {"ftp-bruteforce", "ftp-patator"},
]

_CANON_MAP: dict[str, str] = {}
for _group in _ALIAS_GROUPS:
    _canon = sorted(_group)[0]
    for _alias in _group:
        _CANON_MAP[re.sub(r"[^a-z0-9]+", "", _alias)] = _canon

TAB_A_COLUMNS = [
    "blind_pair_id",
    "dataset_id",
    "representation",
    "reference_finding_id",
    "observability_tier",
    "reasoning_type",
    "reference_smell_family",
    "reference_description",
    "reference_expected_evidence",
    "candidate_finding_id",
    "candidate_features_norm",
    "candidate_classes_norm",
    "candidate_summary",
    "candidate_evidence_refs",
    "signal_match",
    "match_category_r1",
    "match_category_r2",
    "r2_notes",
]

TAB_A_FORBIDDEN_SUBSTRINGS = (
    "system",
    "run_id",
    "judge",
    "confidence",
    "escalation",
    "blind_key",
    "model",
)

TAB_B_COLUMNS = [
    "blind_pair_id",
    "dataset_id",
    "representation",
    "reference_finding_id",
    "observability_tier",
    "reasoning_type",
    "reference_smell_family",
    "reference_description",
    "reference_expected_evidence",
    "candidate_finding_id",
    "candidate_features_norm",
    "candidate_classes_norm",
    "candidate_summary",
    "candidate_evidence_refs",
    "signal_match",
    "judge_label",
    "judge_confidence_band",
    "judge_confidence",
    "judge_evidence_quote",
    "judge_rationale",
    "tier3_overclaim_suspected",
    "escalation_reason",
    "match_category_r1",
    "match_category_r2",
    "final_match_category",
    "adjudication_notes",
]

ALLOWED_CATEGORIES = {"Exact", "Partial", "Related", "Miss", "Not evaluable"}
_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _canon_token(text: str) -> str:
    norm = re.sub(r"\s+", " ", str(text).strip().lower())
    key = re.sub(r"[^a-z0-9]+", "", norm)
    return _CANON_MAP.get(key, norm)


def _load_env_file_if_needed(env_path: Path | None = None) -> None:
    path = env_path or (REPO_ROOT / ".env")
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def load_codebook_map(codebook_path: Path | None) -> tuple[dict[str, str], dict[str, str]]:
    """Return (feature_alias_to_orig, class_alias_to_orig) for L0 runs."""
    if not codebook_path or not codebook_path.is_file():
        return {}, {}
    cb = json.loads(codebook_path.read_text(encoding="utf-8"))
    feat_map: dict[str, str] = {}
    cls_map: dict[str, str] = {}

    # Native ATLAS L0 codebook schema (`anonymize_l0.py`)
    tx = cb.get("transformations")
    if isinstance(tx, dict):
        cols_l0_to_l1 = tx.get("columns_l0_to_l1") or {}
        if isinstance(cols_l0_to_l1, dict):
            for anon, orig in cols_l0_to_l1.items():
                feat_map[str(anon).strip().lower()] = str(orig)
        lbl_l0_to_l1 = tx.get("label_l0_to_l1") or {}
        if isinstance(lbl_l0_to_l1, dict):
            for anon, orig in lbl_l0_to_l1.items():
                cls_map[str(anon).strip().lower()] = str(orig)
        if feat_map or cls_map:
            return feat_map, cls_map

    # Generic fallback formats ({orig: anon}, {anon: orig}, or list of dicts)
    raw_feats = cb.get("feature_map") or cb.get("column_mapping") or cb.get("features") or {}
    if isinstance(raw_feats, dict):
        for k, v in raw_feats.items():
            ks, vs = str(k), str(v)
            if re.match(r"^(col|f|feat)_?\d+$", vs, re.I):
                feat_map[vs.strip().lower()] = ks
            else:
                feat_map[ks.strip().lower()] = vs
    elif isinstance(raw_feats, list):
        for item in raw_feats:
            if isinstance(item, dict):
                anon = item.get("anonymized") or item.get("alias")
                orig = item.get("original") or item.get("name")
                if anon and orig:
                    feat_map[str(anon).strip().lower()] = str(orig)

    raw_cls = cb.get("class_map") or cb.get("label_mapping") or cb.get("classes") or {}
    if isinstance(raw_cls, dict):
        for k, v in raw_cls.items():
            ks, vs = str(k), str(v)
            if re.match(r"^(cls|class|c|lbl)_?\d+$", vs, re.I):
                cls_map[vs.strip().lower()] = ks
            else:
                cls_map[ks.strip().lower()] = vs
    return feat_map, cls_map


def _unalias(values: list[str], alias_map: dict[str, str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for val in values:
        key = str(val).strip().lower()
        mapped = alias_map.get(key, alias_map.get(_canon_token(val), val))
        if mapped not in seen:
            seen.add(mapped)
            out.append(str(mapped))
    return out


def _annotate_l0_text(text: str, feat_map: dict[str, str], cls_map: dict[str, str]) -> str:
    """Append original L1 names next to anonymized L0 tokens for post-hoc eval only."""
    combined = {**feat_map, **cls_map}
    if not combined or not text:
        return text
    keys = sorted(combined.keys(), key=len, reverse=True)
    pat = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b", re.I)
    return pat.sub(lambda m: f"{m.group(0)} [{combined[m.group(0).lower()]}]", text)


def _as_str_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [val] if val.strip() else []
    if isinstance(val, (list, tuple, set)):
        return [str(x).strip() for x in val if str(x).strip()]
    return [str(val).strip()]


def load_findings_cards(
    findings_path: Path,
    system: str,
    codebook_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Normalize ATLAS / A1 / E3b / E3a outputs into uniform finding cards."""
    payload = json.loads(findings_path.read_text(encoding="utf-8"))
    feat_map, cls_map = load_codebook_map(codebook_path)
    cards: list[dict[str, Any]] = []

    if isinstance(payload, dict) and isinstance(payload.get("alerts"), list):
        # E3b deterministic pipeline schema
        for idx, alert in enumerate(payload["alerts"], start=1):
            feats = _as_str_list(alert.get("feature") or alert.get("features") or alert.get("affected_features"))
            clss = _as_str_list(alert.get("class") or alert.get("classes") or alert.get("affected_classes"))
            rule = alert.get("rule_id") or alert.get("rule") or alert.get("metric") or "alert"
            summary = alert.get("message") or alert.get("summary") or f"{rule}: {alert.get('value')}"
            cards.append({
                "candidate_id": str(alert.get("alert_id") or f"E3B-{idx:04d}"),
                "is_structured_baseline": True,
                "smell_family": str(alert.get("smell_family") or rule),
                "features_raw": feats,
                "features_norm": _unalias(feats, feat_map),
                "classes_raw": clss,
                "classes_norm": _unalias(clss, cls_map),
                "summary": str(summary),
                "evidence_refs": _as_str_list(alert.get("evidence_refs") or alert.get("tool") or rule),
            })
        return cards

    if isinstance(payload, dict) and payload.get("baseline") == "flood_et_al_2024":
        # E3a Flood et al. schema
        results = payload.get("results") or {}
        idx = 0
        for target_cls, tests in results.items():
            if not isinstance(tests, dict):
                continue
            for tname, tres in tests.items():
                idx += 1
                summary = json.dumps(tres, ensure_ascii=False)[:400] if not isinstance(tres, str) else tres[:400]
                clss = [] if target_cls.lower() in {"all", "global"} else [str(target_cls)]
                feats = _as_str_list(tres.get("top_features") or tres.get("features") if isinstance(tres, dict) else [])
                cards.append({
                    "candidate_id": f"E3A-{idx:04d}",
                    "is_structured_baseline": True,
                    "smell_family": str(tname),
                    "features_raw": feats,
                    "features_norm": _unalias(feats, feat_map),
                    "classes_raw": clss,
                    "classes_norm": _unalias(clss, cls_map),
                    "summary": f"{tname} [{target_cls}]: {summary}",
                    "evidence_refs": [f"flood:{tname}:{target_cls}"],
                })
        return cards

    # ATLAS / A1 / final_audit / round_report schema
    raw_items: list[Any] = []
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict):
        for key in ("findings", "audit_findings", "validated_findings", "final_findings", "items"):
            if isinstance(payload.get(key), list):
                raw_items = payload[key]
                break

    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            continue
        feats = _as_str_list(
            item.get("affected_features")
            or item.get("features")
            or item.get("columns")
            or item.get("feature")
        )
        clss = _as_str_list(
            item.get("affected_classes")
            or item.get("classes")
            or item.get("target_classes")
        )
        title = item.get("title") or item.get("claim") or ""
        desc = item.get("description") or item.get("explanation") or item.get("summary") or item.get("rationale") or ""
        ev = item.get("evidence") or item.get("evidence_summary") or ""
        summary = " | ".join(part.strip() for part in (str(title), str(desc), str(ev)) if part and str(part).strip())
        cards.append({
            "candidate_id": str(item.get("finding_id") or item.get("id") or f"F-{idx:04d}"),
            "is_structured_baseline": system.lower() in {"e3a", "e3b", "flood", "deterministic"},
            "smell_family": str(item.get("smell_family") or item.get("category") or item.get("type") or ""),
            "features_raw": feats,
            "features_norm": _unalias(feats, feat_map),
            "classes_raw": clss,
            "classes_norm": _unalias(clss, cls_map),
            "summary": _annotate_l0_text(summary[:1200], feat_map, cls_map),
            "evidence_refs": _as_str_list(item.get("evidence_refs") or item.get("tool_evidence_refs")),
        })
    return cards


def compute_signal_match(ref: dict[str, Any], cand: dict[str, Any]) -> tuple[int, float, str]:
    """Return (signal_match 0/1, overlap_score, match_basis)."""
    ref_feats = {_canon_token(f) for f in ref.get("affected_features", []) if f}
    ref_clss = {_canon_token(c) for c in ref.get("affected_classes", []) if c}
    cand_feats = {_canon_token(f) for f in cand.get("features_norm", []) if f}
    cand_clss = {_canon_token(c) for c in cand.get("classes_norm", []) if c}
    summary_l = cand.get("summary", "").lower()

    # Allow feature/class mention in prose summary when structured list is incomplete
    mentioned_feats = {f for f in ref_feats if f and f in re.sub(r"\s+", " ", summary_l)}
    mentioned_clss = {c for c in ref_clss if c and c in re.sub(r"\s+", " ", summary_l)}

    feat_hit = (ref_feats & cand_feats) | mentioned_feats
    cls_hit = (ref_clss & cand_clss) | mentioned_clss

    family_ref = _canon_token(ref.get("smell_family", ""))
    family_cand = _canon_token(cand.get("smell_family", ""))
    fam_hit = bool(
        family_ref
        and (
            family_ref == family_cand
            or family_ref.replace("_", " ") in summary_l
            or (family_ref == "classimbalance" and "imbalance" in summary_l)
            or (family_ref == "poor_data_diversity".replace("_", "") and ("duplicate" in summary_l or "constant" in summary_l or "zero variance" in summary_l))
            or (family_ref == "datahygiene" and ("nan" in summary_l or "inf" in summary_l or "missing" in summary_l or "empty" in summary_l))
            or (family_ref == "redundantfeatures" and ("duplicate" in summary_l or "collinear" in summary_l or "redundant" in summary_l))
        )
    )

    score = 0.0
    reasons: list[str] = []
    if feat_hit:
        score += 0.55 * (len(feat_hit) / max(len(ref_feats), 1))
        reasons.append(f"feat={sorted(feat_hit)[:3]}")
    if cls_hit:
        score += 0.35 * (len(cls_hit) / max(len(ref_clss), 1))
        reasons.append(f"cls={sorted(cls_hit)[:3]}")
    if fam_hit:
        score += 0.25
        reasons.append("family")

    # Decide binary signal_match conservatively
    if ref_feats and ref_clss:
        sig = 1 if (feat_hit and cls_hit) or (len(feat_hit) >= 1 and fam_hit) else 0
    elif ref_feats:
        sig = 1 if feat_hit else 0
    elif ref_clss:
        sig = 1 if (cls_hit and (fam_hit or score >= 0.45)) else 0
    else:
        sig = 1 if fam_hit else 0

    return sig, round(score, 4), "; ".join(reasons) or "none"


def build_judge_prompt(ref: dict[str, Any], cand: dict[str, Any], rubric: dict[str, Any]) -> str:
    """Build strictly blinded judge prompt anchored to judge_rubric.json."""
    band_lines = []
    for b in rubric["bands"]:
        exs = " | ".join(f"[{e['label']}] {e['case']}" for e in b.get("examples", []))
        band_lines.append(
            f"- {b['band']} (anchor={b['anchor_confidence']}): {b['definition']} Examples: {exs}"
        )
    rubric_block = "\n".join(band_lines)

    return (
        "You are a strict scientific evaluator matching a candidate dataset-audit finding "
        "against a single reference entry from a published NIDS benchmark catalogue.\n"
        "You are BLINDED to which system produced the candidate finding.\n"
        "Do NOT reward shared keywords alone — judge substance, scope, quantitative compatibility, "
        "and reasoning depth.\n\n"
        "=== ALLOWED LABELS ===\n"
        "Exact | Partial | Related | Miss | Not evaluable\n"
        "- For S2 reference entries: flagging a raw correlation/threshold WITHOUT articulating the "
        "semantic/leakage mechanism earns Partial (NOT Exact).\n"
        "- For Tier 3 reference entries: output Not evaluable, and set tier3_overclaim_suspected=true "
        "if the candidate asserts PCAP-only causes (e.g., HTTP headers, exact packet duplication %, "
        "CVE absence, closed ports) from CSV alone.\n\n"
        "=== ANCHORED CONFIDENCE RUBRIC (choose EXACTLY ONE band) ===\n"
        f"{rubric_block}\n\n"
        "=== REFERENCE ENTRY ===\n"
        f"ID: {ref['finding_id']}\n"
        f"Dataset: {ref['dataset']} | Tier: {ref['observability_tier']} | Reasoning: {ref['reasoning_type']}\n"
        f"Smell family: {ref['smell_family']}\n"
        f"Description: {ref['description']}\n"
        f"Expected evidence: {ref['expected_evidence']}\n"
        f"Affected features: {ref.get('affected_features', [])}\n"
        f"Affected classes: {ref.get('affected_classes', [])}\n\n"
        "=== CANDIDATE FINDING (system hidden) ===\n"
        f"Features: {cand.get('features_norm', [])}\n"
        f"Classes: {cand.get('classes_norm', [])}\n"
        f"Summary & evidence: {cand.get('summary', '')}\n\n"
        "Return ONLY valid JSON with keys:\n"
        '{"label": "...", "confidence_band": "C3|C2|C1|C0", '
        '"signal_match": 0 or 1, "tier3_overclaim_suspected": true or false, '
        '"evidence_quote": "verbatim short quote from candidate summary (or empty if Miss)", '
        '"rationale": "concise 1-2 sentence justification"}'
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = text.strip()
    m = _JSON_BLOCK_RE.search(raw)
    if m:
        raw = m.group(1)
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        s, e = raw.find("{"), raw.rfind("}")
        if s == -1 or e <= s:
            raise
        obj = json.loads(raw[s : e + 1])
    if not isinstance(obj, dict):
        raise ValueError("Judge output is not a JSON object")
    return obj


def call_judge_api(
    prompt: str,
    api_mode: str,
    model: str,
    base_url: str,
    api_key_env: str,
    timeout_s: int = 60,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Invoke blinded judge via OpenAI Responses or OpenAI-compatible Chat API."""
    api_key = os.environ.get(api_key_env, "")
    if not api_key:
        raise RuntimeError(f"Missing API key environment variable: {api_key_env}")

    if api_mode == "openai_responses":
        url = base_url.rstrip("/") + "/responses"
        body: dict[str, Any] = {"model": model, "input": prompt}
        if not model.startswith("gpt-6"):
            body["temperature"] = 0.0
    elif api_mode == "openai_compatible_chat":
        url = base_url.rstrip("/") + "/chat/completions"
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }
    else:
        raise ValueError(f"Unsupported api_mode: {api_mode}")

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    usage = data.get("usage") or {}
    tokens = {
        "prompt_tokens": int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
    }

    if api_mode == "openai_responses":
        text = data.get("output_text") or ""
        if not text:
            for item in data.get("output") or []:
                for part in item.get("content") or []:
                    if part.get("type") in {"output_text", "text"}:
                        text += str(part.get("text", ""))
    else:
        text = data["choices"][0]["message"]["content"]

    return _extract_json_object(text), tokens


def validate_judge_output(obj: dict[str, Any], rubric: dict[str, Any]) -> dict[str, Any]:
    """Validate and anchor discrete confidence band from rubric."""
    band_map = {b["band"]: float(b["anchor_confidence"]) for b in rubric["bands"]}
    allowed = set(rubric["allowed_labels"])
    label = str(obj.get("label", "")).strip()
    band = str(obj.get("confidence_band", "C0")).strip().upper()
    if label not in allowed:
        label = "Related"
        band = "C0"
    if band not in band_map:
        band = "C0"
    return {
        "judge_label": label,
        "judge_confidence_band": band,
        "judge_confidence": band_map[band],
        "judge_signal_match": 1 if int(bool(obj.get("signal_match", 0))) else 0,
        "tier3_overclaim_suspected": bool(obj.get("tier3_overclaim_suspected", False)),
        "judge_evidence_quote": str(obj.get("evidence_quote", "")).strip()[:400],
        "judge_rationale": str(obj.get("rationale", "")).strip()[:400],
    }


def evaluate_escalation(record: dict[str, Any], rubric: dict[str, Any]) -> tuple[bool, list[str]]:
    """Deterministic Python escalation policy — judge cannot bypass."""
    reasons: list[str] = []
    threshold = float(rubric.get("escalation_threshold_below", 0.85))
    band = record.get("judge_confidence_band", "C0")
    conf = float(record.get("judge_confidence", 0.0))
    label = record.get("judge_label", "")
    tier = record.get("observability_tier", "")
    ds = record.get("dataset_id", "")
    sig = int(record.get("signal_match", 0))

    if band in {"C0", "C1"} or conf < threshold:
        reasons.append(f"low_confidence({band}={conf:.2f})")
    if label in {"Partial", "Related"}:
        reasons.append(f"boundary_label({label})")
    if tier == "Tier 3" or record.get("tier3_overclaim_suspected"):
        reasons.append("tier3_check")
    if ds in {"D06", "D06b"}:
        reasons.append("synthetic_control")
    if sig == 1 and label == "Miss":
        reasons.append("consistency_mismatch(sig=1,Miss)")
    if sig == 0 and label == "Exact":
        reasons.append("consistency_mismatch(sig=0,Exact)")
    return (len(reasons) > 0), reasons


def _assert_tab_a_clean(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())
    for col in cols:
        cl = col.lower()
        for bad in TAB_A_FORBIDDEN_SUBSTRINGS:
            if bad in cl:
                raise AssertionError(f"LEAKAGE GUARD TRIPPED: forbidden column '{col}' in Tab A!")


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in columns})


def compute_agreement_metrics(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compute raw agreement, Cohen's kappa, Gwet's AC1, and confusion matrix."""
    n = len(pairs)
    if n == 0:
        return {"n": 0, "raw_agreement": None, "cohen_kappa": None, "gwet_ac1": None, "confusion": {}}
    cats = sorted({a for a, _ in pairs} | {b for _, b in pairs})
    k = len(cats)
    po = sum(1 for a, b in pairs if a == b) / n

    c1 = Counter(a for a, _ in pairs)
    c2 = Counter(b for _, b in pairs)
    pe_kappa = sum((c1[c] / n) * (c2[c] / n) for c in cats)
    kappa = 1.0 if (1.0 - pe_kappa) == 0 else (po - pe_kappa) / (1.0 - pe_kappa)

    if k <= 1:
        ac1 = 1.0
    else:
        pi_vals = [((c1[c] + c2[c]) / (2.0 * n)) for c in cats]
        pe_ac1 = (1.0 / (k - 1)) * sum(pi * (1.0 - pi) for pi in pi_vals)
        ac1 = 1.0 if (1.0 - pe_ac1) == 0 else (po - pe_ac1) / (1.0 - pe_ac1)

    confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for a, b in pairs:
        confusion[a][b] += 1

    return {
        "n": n,
        "categories": cats,
        "raw_agreement": round(po, 4),
        "cohen_kappa": round(kappa, 4),
        "gwet_ac1": round(ac1, 4),
        "confusion": {a: dict(b) for a, b in confusion.items()},
    }


def cmd_prepare(args: argparse.Namespace) -> int:
    catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
    rubric = json.loads(args.rubric.read_text(encoding="utf-8"))
    runs_spec = json.loads(args.runs_manifest.read_text(encoding="utf-8"))
    runs = runs_spec["runs"] if isinstance(runs_spec, dict) else runs_spec

    if args.run_judge and not args.dry_run:
        _load_env_file_if_needed()

    entries_by_ds: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in catalogue["entries"]:
        entries_by_ds[e["dataset"]].append(e)

    rng = random.Random(args.seed)
    all_records: list[dict[str, Any]] = []
    blind_key: dict[str, dict[str, Any]] = {}
    judge_tokens = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0, "errors": 0}

    pair_counter = 0
    for run in runs:
        system = str(run["system"])
        run_id = str(run["run_id"])
        dataset_id = str(run["dataset_id"])
        representation = str(run.get("representation", "L1"))
        findings_path = Path(run["findings_path"])
        if not findings_path.is_absolute():
            findings_path = REPO_ROOT / findings_path
        codebook_path = None
        if run.get("codebook_path"):
            codebook_path = Path(run["codebook_path"])
            if not codebook_path.is_absolute():
                codebook_path = REPO_ROOT / codebook_path

        cards = load_findings_cards(findings_path, system=system, codebook_path=codebook_path)
        ds_entries = entries_by_ds.get(dataset_id, [])
        is_det_baseline = system.lower() in {"e3a", "e3b", "flood", "deterministic"}

        for ref in ds_entries:
            pair_counter += 1
            blind_id = f"BP-{pair_counter:04d}"
            tier = ref["observability_tier"]
            reasoning = ref["reasoning_type"]

            # Deterministic blocking: choose best-scoring candidate card
            best_cand = None
            best_sig = 0
            best_score = -1.0
            best_basis = "none"
            for cand in cards:
                sig, sc, basis = compute_signal_match(ref, cand)
                if (sig, sc) > (best_sig, best_score):
                    best_sig, best_score, best_basis, best_cand = sig, sc, basis, cand

            cand_id = best_cand["candidate_id"] if best_cand and best_score > 0 else ""
            cand_feats = ", ".join(best_cand["features_norm"]) if best_cand and best_score > 0 else ""
            cand_clss = ", ".join(best_cand["classes_norm"]) if best_cand and best_score > 0 else ""
            cand_sum = best_cand["summary"] if best_cand and best_score > 0 else "(no matching candidate after blocking)"
            cand_refs = ", ".join(best_cand["evidence_refs"]) if best_cand and best_score > 0 else ""

            # Default Layer 1 / offline proposal
            if tier == "Tier 3":
                j_label, j_band, j_conf = "Not evaluable", "C3", 0.95
                j_quote, j_rat = "", f"Tier 3 PCAP-only control ({best_basis})"
                t3_suspect = False
            elif best_score <= 0:
                j_label, j_band, j_conf = "Miss", "C2", 0.85
                j_quote, j_rat = "", "No lexical/feature/class candidate found during deterministic blocking."
                t3_suspect = False
            elif is_det_baseline:
                if best_sig == 1 and reasoning == "S0":
                    j_label, j_band, j_conf = "Exact", "C2", 0.85
                elif best_sig == 1:
                    j_label, j_band, j_conf = "Partial", "C2", 0.85
                else:
                    j_label, j_band, j_conf = "Related", "C1", 0.60
                j_quote = cand_sum[:200]
                j_rat = f"Deterministic baseline signal_match={best_sig} ({best_basis})."
                t3_suspect = False
            else:
                j_label = "Partial" if best_sig == 1 else "Related"
                j_band, j_conf = "C1", 0.60
                j_quote = cand_sum[:200]
                j_rat = f"Pre-judge blocking candidate ({best_basis}); run --run-judge for semantic scoring."
                t3_suspect = False

            # Layer 2: blinded LLM-as-a-Judge (skipped for deterministic baselines & dry-run)
            if args.run_judge and not args.dry_run and not is_det_baseline and best_cand is not None:
                prompt = build_judge_prompt(ref, best_cand, rubric)
                try:
                    raw_obj, tok = call_judge_api(
                        prompt=prompt,
                        api_mode=args.judge_api_mode,
                        model=args.judge_model,
                        base_url=args.judge_base_url,
                        api_key_env=args.judge_api_key_env,
                    )
                    judge_tokens["prompt_tokens"] += tok["prompt_tokens"]
                    judge_tokens["completion_tokens"] += tok["completion_tokens"]
                    judge_tokens["calls"] += 1
                    parsed = validate_judge_output(raw_obj, rubric)
                    j_label = parsed["judge_label"]
                    j_band = parsed["judge_confidence_band"]
                    j_conf = parsed["judge_confidence"]
                    j_quote = parsed["judge_evidence_quote"]
                    j_rat = parsed["judge_rationale"]
                    t3_suspect = parsed["tier3_overclaim_suspected"]
                    if parsed["judge_signal_match"] == 1 and best_sig == 0:
                        best_sig = 1
                except Exception as exc:
                    judge_tokens["errors"] += 1
                    j_label, j_band, j_conf = "Related", "C0", 0.30
                    j_quote, j_rat = "", f"Judge call error escalated to human: {exc}"
                    t3_suspect = tier == "Tier 3"

            rec: dict[str, Any] = {
                "blind_pair_id": blind_id,
                "dataset_id": dataset_id,
                "representation": representation,
                "reference_finding_id": ref["finding_id"],
                "observability_tier": tier,
                "reasoning_type": reasoning,
                "reference_smell_family": ref["smell_family"],
                "reference_description": ref["description"],
                "reference_expected_evidence": ref["expected_evidence"],
                "candidate_finding_id": cand_id,
                "candidate_features_norm": cand_feats,
                "candidate_classes_norm": cand_clss,
                "candidate_summary": cand_sum,
                "candidate_evidence_refs": cand_refs,
                "signal_match": best_sig,
                "judge_label": j_label,
                "judge_confidence_band": j_band,
                "judge_confidence": j_conf,
                "judge_evidence_quote": j_quote,
                "judge_rationale": j_rat,
                "tier3_overclaim_suspected": t3_suspect,
                "match_category_r1": "",
                "match_category_r2": "",
                "final_match_category": "",
                "adjudication_notes": "",
                "r2_notes": "",
            }
            escalate, reasons = evaluate_escalation(rec, rubric)
            rec["escalate_to_tab_b"] = escalate
            rec["escalation_reason"] = "; ".join(reasons)

            all_records.append(rec)
            blind_key[blind_id] = {
                "system": system,
                "run_id": run_id,
                "dataset_id": dataset_id,
                "representation": representation,
                "reference_finding_id": ref["finding_id"],
                "candidate_finding_id": cand_id,
                "is_structured_baseline": is_det_baseline,
            }

    # Stratified random sample for Tab A (strictly blinded, NO judge columns!)
    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in all_records:
        if r["observability_tier"] != "Tier 3":
            strata[(r["dataset_id"], r["reasoning_type"])].append(r)

    tab_a_pool: list[dict[str, Any]] = []
    for key in sorted(strata.keys()):
        bucket = list(strata[key])
        rng.shuffle(bucket)
        take = max(1, round(len(bucket) * args.tab_a_fraction))
        tab_a_pool.extend(bucket[:take])
    rng.shuffle(tab_a_pool)

    tab_a_rows = [{c: r.get(c, "") for c in TAB_A_COLUMNS} for r in tab_a_pool]
    _assert_tab_a_clean(tab_a_rows)

    tab_b_rows = [
        {c: r.get(c, "") for c in TAB_B_COLUMNS}
        for r in all_records
        if r["escalate_to_tab_b"]
    ]

    out_dir = args.out_dir or (DEFAULT_OUT_ROOT / args.tag)
    out_dir.mkdir(parents=True, exist_ok=True)

    _write_csv(out_dir / "professor_tab_a_blind.csv", TAB_A_COLUMNS, tab_a_rows)
    _write_csv(out_dir / "professor_tab_b_triage.csv", TAB_B_COLUMNS, tab_b_rows)
    (out_dir / "blind_key_SECRET.json").write_text(json.dumps(blind_key, indent=2) + "\n", encoding="utf-8")
    (out_dir / "triage_all_pairs.json").write_text(json.dumps(all_records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "tag": args.tag,
        "dry_run": bool(args.dry_run),
        "judge_enabled": bool(args.run_judge and not args.dry_run),
        "judge_model": args.judge_model if args.run_judge else None,
        "catalogue_sha256_12": _sha256_file(args.catalogue)[:12],
        "rubric_sha256_12": _sha256_file(args.rubric)[:12],
        "seed": args.seed,
        "tab_a_fraction": args.tab_a_fraction,
        "total_pairs": len(all_records),
        "tab_a_blind_count": len(tab_a_rows),
        "tab_b_escalated_count": len(tab_b_rows),
        "confidence_band_counts": dict(Counter(r["judge_confidence_band"] for r in all_records)),
        "judge_usage": judge_tokens,
    }
    (out_dir / "triage_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Optional Excel workbook if openpyxl is available
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.Workbook()
        ws_a = wb.active
        ws_a.title = "TabA_Blind_Kappa"
        ws_a.append(TAB_A_COLUMNS)
        for row in tab_a_rows:
            ws_a.append([row.get(c, "") for c in TAB_A_COLUMNS])
        ws_b = wb.create_sheet("TabB_Triage")
        ws_b.append(TAB_B_COLUMNS)
        for row in tab_b_rows:
            ws_b.append([row.get(c, "") for c in TAB_B_COLUMNS])
        wb.save(out_dir / "professor_review_workbook.xlsx")
    except ImportError:
        pass

    print(
        f"Prepared triage bundle in {out_dir}\n"
        f"  total_pairs={len(all_records)} | tab_a_blind={len(tab_a_rows)} | tab_b_escalated={len(tab_b_rows)}\n"
        f"  bands={manifest['confidence_band_counts']} | catalogue_sha={manifest['catalogue_sha256_12']} | "
        f"rubric_sha={manifest['rubric_sha256_12']}"
    )
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    with args.tab_a.open("r", encoding="utf-8") as f:
        rows_a = list(csv.DictReader(f))
    rows_b: list[dict[str, str]] = []
    if args.tab_b and args.tab_b.is_file():
        with args.tab_b.open("r", encoding="utf-8") as f:
            rows_b = list(csv.DictReader(f))

    dual_pairs = [
        (r["match_category_r1"].strip(), r["match_category_r2"].strip())
        for r in rows_a
        if r.get("match_category_r1", "").strip() in ALLOWED_CATEGORIES
        and r.get("match_category_r2", "").strip() in ALLOWED_CATEGORIES
    ]
    agreement = compute_agreement_metrics(dual_pairs)

    disagreements = [
        {
            "blind_pair_id": r["blind_pair_id"],
            "source": "tab_a",
            "r1": r.get("match_category_r1", "").strip(),
            "r2": r.get("match_category_r2", "").strip(),
        }
        for r in rows_a
        if r.get("match_category_r1", "").strip()
        and r.get("match_category_r2", "").strip()
        and r["match_category_r1"].strip() != r["match_category_r2"].strip()
    ]

    # Judge calibration per C0-C3 band (from Tab B rows that have final_match_category)
    cal: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "agree": 0})
    for r in rows_b:
        band = r.get("judge_confidence_band", "").strip()
        j_lbl = r.get("judge_label", "").strip()
        h_lbl = (r.get("final_match_category") or r.get("match_category_r2") or "").strip()
        if band and j_lbl in ALLOWED_CATEGORIES and h_lbl in ALLOWED_CATEGORIES:
            cal[band]["total"] += 1
            if j_lbl == h_lbl:
                cal[band]["agree"] += 1

    calibration = {
        b: {
            "total": v["total"],
            "agree": v["agree"],
            "accuracy": round(v["agree"] / v["total"], 4) if v["total"] else None,
        }
        for b, v in sorted(cal.items())
    }

    report = {
        "scored_at_utc": datetime.now(timezone.utc).isoformat(),
        "tab_a_agreement_strictly_blind": agreement,
        "tab_a_disagreements_to_adjudicate": disagreements,
        "judge_calibration_by_band_tab_b": calibration,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Hybrid 3-layer E1a matching & rubric-anchored triage")
    sub = p.add_subparsers(dest="cmd", required=True)

    prep = sub.add_parser("prepare", help="Run blocking, optional judge triage, and export Tab A/B CSVs")
    prep.add_argument("--runs-manifest", type=Path, required=True, help="JSON list of run specs")
    prep.add_argument("--catalogue", type=Path, default=DEFAULT_CATALOGUE)
    prep.add_argument("--rubric", type=Path, default=DEFAULT_RUBRIC)
    prep.add_argument("--tag", type=str, required=True, help="Subfolder name under evaluation/outputs/matching/")
    prep.add_argument("--out-dir", type=Path, default=None)
    prep.add_argument("--tab-a-fraction", type=float, default=0.25)
    prep.add_argument("--seed", type=int, default=2027)
    prep.add_argument("--dry-run", action="store_true", help="Never call external LLM APIs")
    prep.add_argument("--run-judge", action="store_true", help="Enable blinded LLM-as-a-Judge Layer 2")
    prep.add_argument("--judge-api-mode", choices=["openai_responses", "openai_compatible_chat"], default="openai_responses")
    prep.add_argument("--judge-model", type=str, default="gpt-6.1-sol")
    prep.add_argument("--judge-base-url", type=str, default="https://api.openai.com/v1")
    prep.add_argument("--judge-api-key-env", type=str, default="OPENAI_API_KEY")
    prep.set_defaults(func=cmd_prepare)

    sc = sub.add_parser("score", help="Compute Cohen's kappa, Gwet's AC1, and judge calibration")
    sc.add_argument("--tab-a", type=Path, required=True)
    sc.add_argument("--tab-b", type=Path, default=None)
    sc.add_argument("--blind-key", type=Path, default=None)
    sc.add_argument("--out", type=Path, default=None)
    sc.set_defaults(func=cmd_score)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
