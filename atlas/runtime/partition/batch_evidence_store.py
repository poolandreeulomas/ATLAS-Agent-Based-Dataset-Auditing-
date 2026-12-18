"""Thread-safe factual evidence memory store shared across one Phase 3A batch.

Stores ONLY deterministic empirical tool outputs (metrics, signals, support,
and origin_call_id) — never interpretive conclusions or hypothesis prose —
preserving the anti-leakage boundary while eliminating redundant tool calls
and keeping agent prompt contexts strictly bounded.
"""

from __future__ import annotations

from copy import deepcopy
import json
import threading
from typing import Any

from atlas.tools.contracts import extract_compact_tool_summary
from atlas.components.worker.contracts import (
    canonical_action_signature,
    canonical_tool_key,
    format_compact_fact_line,
)


_ACTION_PRIORITY: dict[str, int] = {
    "shortcut_verification": 1,
    "conditional_contribution_verification": 2,
    "distribution_verification": 3,
    "duplication_verification": 4,
    "order_structure_verification": 5,
    "relation_verification": 6,
    "distribution_distance_verification": 7,
    "local_consistency_verification": 8,
    "structural_summary": 9,
    "cardinality_verification": 10,
    "dependency_contextualization": 11,
    "label_association_verification": 12,
}


class BatchEvidenceStore:
    """Thread-safe factual evidence store and telemetry accumulator for one batch."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._cache_hits = 0
        self._batch_memory_citations = 0
        self._redundant_actions_prevented = 0
        self._worker_early_finishes = 0
        self._prompt_chars: dict[str, list[int]] = {}
        self._tool_access_counts: dict[str, int] = {}
        self._feature_access_counts: dict[str, int] = {}

    def get(
        self,
        tool_name: str,
        feature_name: str | None,
        related_feature_name: str | None = None,
    ) -> dict[str, Any] | None:
        key = canonical_tool_key(tool_name, feature_name, related_feature_name)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._cache_hits += 1
            tname = str(entry.get("tool_name") or tool_name or "").strip()
            if tname:
                self._tool_access_counts[tname] = self._tool_access_counts.get(tname, 0) + 1
            fname = str(entry.get("feature_name") or feature_name or "").strip()
            if fname and fname != "__dataset__":
                self._feature_access_counts[fname] = self._feature_access_counts.get(fname, 0) + 1
            return deepcopy(entry)

    def put(
        self,
        *,
        tool_name: str,
        action_class: str,
        feature_name: str | None,
        related_feature_name: str | None,
        call_id: str,
        tool_result: dict[str, Any],
    ) -> None:
        if not isinstance(tool_result, dict) or tool_result.get("status") != "ok":
            return
        observations = tool_result.get("observations") or {}
        if not isinstance(observations, dict):
            return
        key = canonical_tool_key(tool_name, feature_name, related_feature_name)
        compact = extract_compact_tool_summary(tool_name, observations)
        signals = [str(s) for s in (observations.get("signals") or []) if str(s).strip()]
        support = deepcopy(observations.get("support") or {})
        entry = {
            "canonical_key": key,
            "action_signature": canonical_action_signature(
                action_class, feature_name, related_feature_name
            ),
            "tool_name": str(tool_name),
            "action_class": str(action_class),
            "feature_name": str(feature_name or "__dataset__"),
            "related_feature_name": str(related_feature_name or "") or None,
            "origin_call_id": str(call_id),
            "tool_result": deepcopy(tool_result),
            "compact_summary": compact,
            "signals": signals,
            "support": support,
        }
        with self._lock:
            if key not in self._entries:
                self._entries[key] = entry
            tname = str(tool_name or "").strip()
            if tname:
                self._tool_access_counts[tname] = self._tool_access_counts.get(tname, 0) + 1
            fname = str(feature_name or "").strip()
            if fname and fname != "__dataset__":
                self._feature_access_counts[fname] = self._feature_access_counts.get(fname, 0) + 1

    def record_prompt_chars(self, component: str, char_count: int) -> None:
        with self._lock:
            self._prompt_chars.setdefault(str(component), []).append(int(char_count))

    def record_memory_citations(self, count: int) -> None:
        if count > 0:
            with self._lock:
                self._batch_memory_citations += int(count)

    def record_redundant_prevented(self, count: int = 1) -> None:
        if count > 0:
            with self._lock:
                self._redundant_actions_prevented += int(count)

    def record_worker_early_finish(self) -> None:
        with self._lock:
            self._worker_early_finishes += 1

    def project_for_worker(
        self,
        *,
        target_features: set[str],
        allowed_actions: set[str],
        high_priority_targets: list[str] | None = None,
        exclude_call_ids: set[str] | None = None,
        max_lines: int = 12,
        max_chars: int = 1500,
    ) -> tuple[list[str], set[str], set[tuple[str, str, str]]]:
        """Return strictly scoped, hard-capped prior factual lines for one worker task."""
        priority_set = set(high_priority_targets or [])
        excluded = set(exclude_call_ids or ())
        with self._lock:
            candidates = []
            for entry in self._entries.values():
                if entry["origin_call_id"] in excluded:
                    continue
                ac = entry["action_class"]
                if allowed_actions and ac not in allowed_actions:
                    continue
                f1 = entry["feature_name"]
                f2 = entry.get("related_feature_name") or ""
                is_dataset = f1 == "__dataset__"
                if not is_dataset and f1 not in target_features and f2 not in target_features:
                    continue
                is_hi = 0 if (f1 in priority_set or f2 in priority_set or is_dataset) else 1
                ac_prio = _ACTION_PRIORITY.get(ac, 50)
                candidates.append((is_hi, ac_prio, f1, f2, entry))

        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        lines: list[str] = []
        prior_call_ids: set[str] = set()
        prior_signatures: set[tuple[str, str, str]] = set()
        used_chars = 0

        for _, _, _, _, entry in candidates:
            if len(lines) >= max_lines:
                break
            line = format_compact_fact_line(
                call_id=entry["origin_call_id"],
                action_class=entry["action_class"],
                feature_name=entry["feature_name"],
                related_feature_name=entry.get("related_feature_name"),
                compact_summary=entry["compact_summary"],
                signals=entry["signals"],
                max_line_chars=320 if entry["feature_name"] == "__dataset__" else 260,
            )
            if used_chars + len(line) + 1 > max_chars:
                continue
            lines.append(line)
            used_chars += len(line) + 1
            prior_call_ids.add(entry["origin_call_id"])
            prior_signatures.add(entry["action_signature"])

        return lines, prior_call_ids, prior_signatures

    def lookup_metrics_for_call_ids(self, call_ids: set[str]) -> dict[str, dict[str, Any]]:
        """Resolve compact verified metrics by origin_call_id (for Aggregation on prechecks / cited memory)."""
        wanted = {str(c).strip() for c in call_ids if str(c).strip()}
        if not wanted:
            return {}
        out: dict[str, dict[str, Any]] = {}
        with self._lock:
            for entry in self._entries.values():
                cid = str(entry.get("origin_call_id") or "")
                if cid in wanted:
                    out[cid] = {
                        "tool": entry["tool_name"],
                        "feature_name": entry["feature_name"],
                        "signals": list(entry.get("signals") or []),
                        "metrics": deepcopy(entry.get("compact_summary") or {}),
                    }
        return out

    def project_for_router(
        self,
        *,
        target_features: set[str],
        max_chars: int = 1000,
    ) -> dict[str, Any]:
        """Return compact verified action classes & exact verified pairs bounded to <= max_chars."""
        grouped: dict[str, set[str]] = {}
        exact_pairs: list[str] = []
        seen_pairs: set[str] = set()
        with self._lock:
            for entry in self._entries.values():
                f1 = entry["feature_name"]
                f2 = entry.get("related_feature_name") or ""
                ac = entry["action_class"]
                if f1 == "__dataset__" or f1 in target_features:
                    grouped.setdefault(f1, set()).add(ac)
                if f2 and f2 in target_features:
                    grouped.setdefault(f2, set()).add(ac)
                if f2 and (f1 in target_features or f2 in target_features):
                    pair_tag = f"{f1}|{f2}:{ac}"
                    if pair_tag not in seen_pairs:
                        seen_pairs.add(pair_tag)
                        exact_pairs.append(pair_tag)

        result: dict[str, Any] = {}
        for feat in sorted(grouped.keys()):
            candidate = dict(result)
            candidate[feat] = sorted(grouped[feat])
            if len(json.dumps(candidate, ensure_ascii=True)) > max_chars - (200 if exact_pairs else 0):
                break
            result = candidate

        if exact_pairs:
            kept_pairs: list[str] = []
            for ptag in sorted(exact_pairs):
                trial = dict(result)
                trial["verified_pairs"] = [*kept_pairs, ptag]
                if len(json.dumps(trial, ensure_ascii=True)) > max_chars:
                    break
                kept_pairs.append(ptag)
            if kept_pairs:
                result["verified_pairs"] = kept_pairs
        return result

    def build_verified_metrics_digest(
        self,
        *,
        target_features: set[str] | None = None,
        priority_features: set[str] | None = None,
        partition_class_summary: dict[str, Any] | None = None,
        auxiliary_class_distribution: dict[str, Any] | None = None,
        auxiliary_categorical_concentration: list[str] | None = None,
        max_chars: int = 7500,
    ) -> dict[str, Any]:
        """Build a salience-ranked, deduplicated quantitative digest for final_batch_report."""
        digest: dict[str, Any] = {}
        if isinstance(partition_class_summary, dict) and partition_class_summary:
            digest["partition_class_summary"] = deepcopy(partition_class_summary)
        if isinstance(auxiliary_class_distribution, dict) and auxiliary_class_distribution:
            digest["auxiliary_class_distribution"] = deepcopy(auxiliary_class_distribution)
        if isinstance(auxiliary_categorical_concentration, list) and auxiliary_categorical_concentration:
            digest["auxiliary_categorical_concentration"] = [
                str(line)[:350] for line in auxiliary_categorical_concentration[:6] if str(line).strip()
            ]

        feature_metrics: dict[str, dict[str, Any]] = {}
        class_support_once: dict[str, int] = {}
        with self._lock:
            entries = list(self._entries.values())

        for entry in entries:
            tname = entry["tool_name"]
            f1 = entry["feature_name"]
            f2 = entry.get("related_feature_name")
            compact = deepcopy(entry["compact_summary"])
            if not class_support_once and isinstance(compact.get("n_per_class"), dict) and compact["n_per_class"]:
                class_support_once = {str(k): int(v) for k, v in compact["n_per_class"].items()}
            if tname == "duplication_analysis":
                digest["duplication_summary"] = compact
                continue
            if tname == "row_order_leakage_analysis":
                digest["row_order_summary"] = compact
                continue
            if target_features is not None and f1 not in target_features and (not f2 or f2 not in target_features):
                continue
            # Strip per-feature repeated class support counts (hoisted once to dataset root)
            compact.pop("n_per_class", None)
            if tname == "distribution_analysis":
                # Keep highest-signal compact distribution fields so many features fit in budget
                compact.pop("entropy", None)
            key_name = f"{f1}|{f2}" if f2 else f1
            bucket = feature_metrics.setdefault(key_name, {})
            bucket[tname] = compact

        if class_support_once:
            digest["class_support"] = class_support_once

        prio_set = {str(f).strip() for f in (priority_features or ()) if str(f).strip()}

        _discriminating_tools = {
            "conditional_feature_analysis",
            "shortcut_analysis",
            "subgroup_stratified_analysis",
        }

        def _salience_key(feat_key: str) -> tuple[int, int, int, float, str]:
            parts = feat_key.split("|")
            is_prio = 0 if any(p in prio_set for p in parts) else 1
            tools_map = feature_metrics[feat_key]
            has_disc = 0 if any(t in _discriminating_tools for t in tools_map) else 1
            n_tools = len(tools_map)
            strength = 0.0
            for tdata in tools_map.values():
                if not isinstance(tdata, dict):
                    continue
                for mk in ("cv_balanced_acc", "dedup_cv_balanced_acc", "js_divergence", "norm_wasserstein"):
                    val = tdata.get(mk)
                    if isinstance(val, (int, float)):
                        strength = max(strength, float(val))
                for mk in ("delta_acc", "dedup_delta_acc", "pearson_corr", "label_corr"):
                    val = tdata.get(mk)
                    if isinstance(val, (int, float)):
                        strength = max(strength, abs(float(val)))
            return (is_prio, has_disc, -n_tools, -round(strength, 4), feat_key)

        # Enforce hard char cap on feature_metrics (skipping oversized single items instead of stopping early)
        bounded_features: dict[str, dict[str, Any]] = {}
        base_len = len(json.dumps(digest, ensure_ascii=True, default=str)) + 32
        for feat_key in sorted(feature_metrics.keys(), key=_salience_key):
            trial = dict(bounded_features)
            trial[feat_key] = feature_metrics[feat_key]
            if base_len + len(json.dumps(trial, ensure_ascii=True, default=str)) > max_chars:
                continue
            bounded_features = trial

        if bounded_features:
            digest["verified_feature_metrics"] = bounded_features
        return digest

    def telemetry_summary(self) -> dict[str, Any]:
        with self._lock:
            prompt_stats: dict[str, dict[str, int]] = {}
            for comp, lengths in sorted(self._prompt_chars.items()):
                if not lengths:
                    continue
                sorted_l = sorted(lengths)
                mid = sorted_l[len(sorted_l) // 2]
                prompt_stats[comp] = {
                    "count": len(sorted_l),
                    "p50": int(mid),
                    "max": int(sorted_l[-1]),
                }
            return {
                "stored_facts": len(self._entries),
                "cache_hits": self._cache_hits,
                "batch_memory_citations": self._batch_memory_citations,
                "redundant_actions_prevented": self._redundant_actions_prevented,
                "worker_early_finishes": self._worker_early_finishes,
                "prompt_chars_by_component": prompt_stats,
            }

    def known_call_ids(self) -> set[str]:
        """Return all verified origin_call_ids recorded in this batch store."""
        with self._lock:
            return {
                str(entry.get("origin_call_id") or "").strip()
                for entry in self._entries.values()
                if str(entry.get("origin_call_id") or "").strip()
            }

    def cumulative_coverage_summary(self) -> dict[str, Any]:
        """Return cumulative, uneditorialized tool and feature coverage across the batch."""
        dataset_level_tools = ("duplication_analysis", "row_order_leakage_analysis")
        with self._lock:
            unique_by_tool: dict[str, int] = {}
            touched_features: set[str] = set()
            dataset_tools_run: list[str] = []
            for entry in self._entries.values():
                tname = str(entry.get("tool_name") or "").strip()
                if tname:
                    unique_by_tool[tname] = unique_by_tool.get(tname, 0) + 1
                    if tname in dataset_level_tools and tname not in dataset_tools_run:
                        dataset_tools_run.append(tname)
                fname = str(entry.get("feature_name") or "").strip()
                if fname and fname != "__dataset__":
                    touched_features.add(fname)
                rfname = str(entry.get("related_feature_name") or "").strip()
                if rfname and rfname != "__dataset__":
                    for part in rfname.split(","):
                        cleaned = part.strip()
                        if cleaned and cleaned != "__dataset__":
                            touched_features.add(cleaned)
            return {
                "unique_stored_facts": len(self._entries),
                "unique_counts_by_tool": dict(sorted(unique_by_tool.items())),
                "tool_counts_by_name": dict(sorted(self._tool_access_counts.items())),
                "feature_counts_by_name": dict(
                    sorted(self._feature_access_counts.items(), key=lambda kv: (-kv[1], kv[0]))
                ),
                "touched_features": sorted(touched_features),
                "touched_feature_count": len(touched_features),
                "dataset_tools_status": {
                    name: (name in dataset_tools_run) for name in dataset_level_tools
                },
                "cache_hits": self._cache_hits,
                "redundant_actions_prevented": self._redundant_actions_prevented,
            }
