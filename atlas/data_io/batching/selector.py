"""Budget-aware, diversity-driven batch scheduler & saturation stopping (Capa 2)."""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np

from atlas.components.coverage_builder.aggregator import (
    _extract_artifact_families,
    _extract_finding_names,
)
from atlas.data_io.batching.models import StagedBatchEntry


def _contrast_score(entry: StagedBatchEntry) -> float:
    """Measure how balanced/informative a batch's class mix is (higher is better)."""
    counts = [cnt for cnt in entry.label_counts.values() if cnt > 0]
    if len(counts) <= 1 or entry.row_count <= 0:
        return 0.0
    probs = np.asarray(counts, dtype=np.float64) / float(sum(counts))
    # Normalized Shannon entropy in [0, 1]
    entropy = -float(np.sum(probs * np.log2(probs)))
    max_ent = float(np.log2(len(counts)))
    return entropy / max_ent if max_ent > 0 else 0.0


def _distance(a: StagedBatchEntry, b: StagedBatchEntry) -> float:
    if not a.fingerprint_vector or not b.fingerprint_vector:
        return 0.0
    va = np.asarray(a.fingerprint_vector, dtype=np.float64)
    vb = np.asarray(b.fingerprint_vector, dtype=np.float64)
    if va.shape != vb.shape:
        n = min(va.size, vb.size)
        va, vb = va[:n], vb[:n]
    return float(np.linalg.norm(va - vb))


class BatchScheduler:
    """Ranks staged batches for maximum coverage & diversity and detects saturation."""

    @staticmethod
    def rank_batches(batches: list[StagedBatchEntry]) -> list[str]:
        """Return ordered `batch_id`s prioritizing coverage, centroid, and max-min diversity."""
        if not batches:
            return []
        if len(batches) == 1:
            return [batches[0].batch_id]

        by_id = {b.batch_id: b for b in batches}
        selected: list[str] = []
        selected_set: set[str] = set()
        covered_labels: set[str] = set()

        def _pick(batch_id: str) -> None:
            selected.append(batch_id)
            selected_set.add(batch_id)
            entry = by_id[batch_id]
            for lbl, cnt in entry.stratify_counts.items():
                if cnt > 0:
                    covered_labels.add(lbl)
            for lbl, cnt in entry.label_counts.items():
                if cnt > 0:
                    covered_labels.add(lbl)

        # 1a. Always start with rare-class spotlight batches (deterministic order)
        for entry in sorted(batches, key=lambda b: b.batch_id):
            if entry.is_rare_spotlight and entry.batch_id not in selected_set:
                _pick(entry.batch_id)

        # 1b. Class-coverage anchors (rarest classes first)
        global_counts: Counter[str] = Counter()
        for entry in batches:
            global_counts.update(entry.stratify_counts or entry.label_counts)
        labels_by_rarity = sorted(global_counts.keys(), key=lambda lbl: (global_counts[lbl], lbl))

        for lbl in labels_by_rarity:
            if lbl in covered_labels:
                continue
            candidates = [
                b for b in batches
                if b.batch_id not in selected_set
                and (b.stratify_counts.get(lbl, 0) > 0 or b.label_counts.get(lbl, 0) > 0)
            ]
            if not candidates:
                continue
            # Prefer non-monoclass, high-contrast, then highest count of target label
            best = max(
                candidates,
                key=lambda b: (
                    0 if b.is_monoclass else 1,
                    round(_contrast_score(b), 6),
                    b.stratify_counts.get(lbl, 0) or b.label_counts.get(lbl, 0),
                    -b.drift_from_centroid,
                ),
            )
            _pick(best.batch_id)

        # 2. Centroid anchor (most representative mixed batch if not yet selected)
        remaining = [b for b in batches if b.batch_id not in selected_set]
        if remaining:
            mixed_remaining = [b for b in remaining if not b.is_monoclass]
            pool = mixed_remaining if mixed_remaining else remaining
            centroid_pick = min(pool, key=lambda b: (b.drift_from_centroid, b.batch_id))
            _pick(centroid_pick.batch_id)

        # 3. Max-min diversity greedy (k-center) with monoclass penalty unless high-drift
        drifts = [b.drift_from_centroid for b in batches]
        mean_drift = float(np.mean(drifts)) if drifts else 0.0
        high_drift_threshold = 1.5 * mean_drift if mean_drift > 0 else 0.0

        while len(selected) < len(batches):
            remaining = [b for b in batches if b.batch_id not in selected_set]
            best_id = None
            best_score = -1.0
            for cand in remaining:
                if selected:
                    min_dist = min(_distance(cand, by_id[sid]) for sid in selected)
                else:
                    min_dist = cand.drift_from_centroid
                # Penalize redundant monoclass blocks unless they exhibit strong drift
                is_redundant_mono = (
                    cand.is_monoclass and cand.drift_from_centroid <= high_drift_threshold
                )
                penalty = 0.25 if is_redundant_mono else 1.0
                score = (min_dist + 1e-9) * penalty
                if score > best_score or (score == best_score and (best_id is None or cand.batch_id < best_id)):
                    best_score = score
                    best_id = cand.batch_id
            if best_id is None:
                break
            _pick(best_id)

        return selected

    @staticmethod
    def should_stop_early(
        partition_memories: list[dict[str, Any]],
        *,
        covered_labels: set[str] | None = None,
        required_labels: set[str] | None = None,
        patience: int = 2,
        min_batches: int = 2,
        families_only: bool = False,
    ) -> tuple[bool, list[int]]:
        """Evaluate discovery saturation across completed partition memories.

        When `families_only=True`, tracks only normalized `artifact_families`
        so free-text per-partition `canonical_name` variations do not prevent
        saturation from triggering.
        """
        seen_families: set[str] = set()
        seen_findings: set[str] = set()
        novelty_curve: list[int] = []

        for pm in partition_memories:
            if not isinstance(pm, dict) or "error" in pm:
                continue
            fams = {f.lower() for f in _extract_artifact_families(pm)}
            new_count = len(fams - seen_families)
            seen_families |= fams
            if not families_only:
                finds = {f.lower() for f in _extract_finding_names(pm)}
                new_count += len(finds - seen_findings)
                seen_findings |= finds
            novelty_curve.append(new_count)

        if patience <= 0 or len(novelty_curve) < max(min_batches, patience):
            return False, novelty_curve

        if required_labels:
            cov = covered_labels or set()
            if not required_labels.issubset(cov):
                return False, novelty_curve

        tail = novelty_curve[-patience:]
        return all(delta == 0 for delta in tail), novelty_curve
