"""End-to-end adaptive dataset audit pipeline (Phase 3A + real Phase 3B).

Connects:
    Capa 0: profile_dataset_streaming (0 LLM)
        ↓
    Capa 1: stage_dataset_batches (sequential / by_class / stratified / auto)
        ↓
    Capa 2: BatchScheduler (coverage + max-min diversity + saturation stop)
        ↓
    Independent Phase 3A per batch -> Partition Memory Extractor
        ↓
    Coverage Builder (+ GlobalDatasetProfile) -> Dataset Merger
"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from datetime import UTC, datetime
import gc
import json
import logging
from pathlib import Path
import re
import shutil
from time import perf_counter
from typing import Any, Callable

from atlas.batch import build_phase3a_llm_callables
from atlas.components.coverage_builder.runner import run_coverage_builder
from atlas.components.partition_memory.runner import run_partition_memory_extractor
from atlas.components.reporting.runner import run_dataset_merger
from atlas.data_io.batching.models import (
    BatchingConfig,
    BatchManifest,
    GlobalDatasetProfile,
    StagedBatchEntry,
)
from atlas.data_io.batching.partitioner import stage_dataset_batches
from atlas.data_io.batching.profiler import profile_dataset_streaming
from atlas.data_io.batching.selector import BatchScheduler
from atlas.data_io.dataset_config import DatasetConfig, infer_dataset_config
from atlas.runtime.dataset.orchestrator import run_full_dataset
from atlas.runtime.dataset.runtime_artifacts import (
    DatasetRuntimeArtifacts,
    SinglePartitionResult,
    build_dataset_run_path,
)
from atlas.runtime.partition.orchestrator import run_phase3a_batch

logger = logging.getLogger(__name__)
_SAFE_FILE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename(text: str, max_len: int = 80) -> str:
    cleaned = _SAFE_FILE_RE.sub("_", str(text or "batch").strip()).strip("._-")
    return (cleaned or "batch")[:max_len]


def build_batch_context_note(
    profile_summary: dict[str, Any],
    batch_entry: StagedBatchEntry,
) -> str:
    """Build a concise epistemic warning note explaining global dataset context.

    Ensures workers do not misinterpret over-represented rare classes or a shared
    normal reference pool as the true global class distribution.
    """
    total_rows = int(profile_summary.get("total_rows") or 0)
    normal_cnt = int(profile_summary.get("normal_count") or 0)
    attack_cnt = int(profile_summary.get("attack_count") or 0)
    dup_rate = float(profile_summary.get("global_duplicate_rate") or 0.0) * 100.0
    cross_rate = float(profile_summary.get("cross_chunk_duplicate_rate") or 0.0) * 100.0
    exact_tag = "exact" if profile_summary.get("duplication_exact", True) else "sampled estimate"
    const_count = int(profile_summary.get("global_constant_columns_count") or 0)

    parts = [
        f"STAGED BATCH CONTEXT (strategy={batch_entry.strategy}, batch_id={batch_entry.batch_id}): "
        f"This file is a {batch_entry.row_count:,}-row subset of a larger {total_rows:,}-row dataset "
        f"(true global balance: {normal_cnt:,} normal vs. {attack_cnt:,} attack; "
        f"global duplicates: {dup_rate:.2f}% [{exact_tag}], cross-chunk duplicates: {cross_rate:.2f}%; "
        f"global zero-variance columns: {const_count})."
    ]
    if profile_summary.get("inverted_imbalance"):
        parts.append(
            "IMPORTANT: The full dataset exhibits INVERTED IMBALANCE (normal traffic is <5% of rows)."
        )
    if batch_entry.shared_reference_pool:
        parts.append(
            "CAVEAT: Normal/benign rows in this batch come from a shared deterministic reference pool "
            "replicated across batches for contrast — do NOT treat the local normal-to-attack ratio "
            "as the true dataset prevalence or sum normal counts across batches."
        )
    if batch_entry.is_rare_spotlight:
        rare_list = ", ".join(batch_entry.oversampled_rare_classes[:10]) or "unspecified"
        parts.append(
            f"CAVEAT: This is a RARE-CLASS SPOTLIGHT batch containing all rows of rare class(es) "
            f"[{rare_list}] paired with a reference sample — report true global counts, not local ratios."
        )
    elif batch_entry.oversampled_rare_classes:
        rare_list = ", ".join(batch_entry.oversampled_rare_classes[:10])
        parts.append(
            f"CAVEAT: Rare class(es) [{rare_list}] are kept intact in this batch; their local prevalence "
            "is higher than in the full dataset."
        )
    return " ".join(parts)


def run_adaptive_dataset_audit(
    source_paths: str | Path | list[str | Path],
    *,
    dataset_name: str | None = None,
    dataset_config: DatasetConfig | None = None,
    batching_config: BatchingConfig | None = None,
    precomputed_profile: GlobalDatasetProfile | None = None,
    precomputed_manifest: BatchManifest | None = None,
    enable_batching: bool = True,
    force_rebuild_staging: bool = False,
    staging_root: str | Path | None = None,
    max_batches: int | None = 5,
    early_stop_patience: int | None = 2,
    min_batches_before_stop: int = 2,
    max_retries: int = 1,
    model_name: str = "gpt-6-luna",
    temperature: float = 0.0,
    max_rounds: int = 3,
    enable_critic: bool = True,
    component_model_names: dict[str, str] | None = None,
    log_dir: str | Path | None = None,
    caller_mode: str = "dataset_pipeline",
    llm_callables: dict[str, Callable[[str], str]] | None = None,
    synthesis_llm_callable: Callable[[str], str] | None = None,
    on_partition_event: Callable[[str, str, dict[str, Any]], None] | None = None,
    # Injectable runners for deterministic testing
    phase3a_runner: Callable[..., dict[str, Any]] | None = None,
    partition_memory_runner: Callable[..., dict[str, Any]] | None = None,
    coverage_builder_runner: Callable[..., dict[str, Any]] | None = None,
    dataset_merger_runner: Callable[..., Any] | None = None,
) -> DatasetRuntimeArtifacts:
    """Execute a complete, adaptive dataset audit with real Phase 3B synthesis.

    Runs strictly in `independent` mode across batches (no cross-batch warm-start)
    so coverage and reproducibility metrics remain unbiased.
    """
    if isinstance(source_paths, (str, Path)):
        paths = [Path(source_paths).resolve()]
    else:
        paths = [Path(p).resolve() for p in source_paths]
    if not paths:
        raise ValueError("source_paths must contain at least one dataset file.")

    primary_cfg = dataset_config or infer_dataset_config(paths[0])
    resolved_dataset_name = (
        dataset_name
        or primary_cfg.dataset_display_name
        or primary_cfg.dataset_name
        or paths[0].stem
    )
    bcfg = batching_config or BatchingConfig()

    run_id = f"dataset_run_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"
    dataset_run_dir = build_dataset_run_path(run_id, log_dir=log_dir)
    staged_reports_dir = dataset_run_dir / "batch_reports"
    staged_reports_dir.mkdir(parents=True, exist_ok=True)
    merger_output_dir = dataset_run_dir / "final_report"

    manifest: BatchManifest | None = precomputed_manifest
    profile: GlobalDatasetProfile | None = precomputed_profile
    global_profile_summary: dict[str, Any] | None = None
    batch_manifest_path: str | None = None
    global_profile_path: str | None = None
    total_batches_staged: int | None = None

    partition_file_map: dict[str, Path] = {}
    partition_cfg_map: dict[str, DatasetConfig] = {}
    partition_note_map: dict[str, str | None] = {}
    batch_labels_map: dict[str, set[str]] = {}
    required_labels: set[str] | None = None
    ordered_partition_ids: list[str] = []

    if len(paths) == 1 and enable_batching:
        single_path = paths[0]
        if manifest is not None:
            global_profile_summary = manifest.global_profile_summary
            batch_manifest_path = str(Path(manifest.staging_dir) / "batch_manifest.json")
            global_profile_path = manifest.profile_path
        else:
            if profile is None:
                profile = profile_dataset_streaming(single_path, primary_cfg, config=bcfg)
            global_profile_summary = profile.to_compact_summary()
            if profile.total_rows > bcfg.min_rows_to_split or bcfg.strategy != "auto":
                manifest = stage_dataset_batches(
                    single_path,
                    primary_cfg,
                    profile,
                    config=bcfg,
                    staging_root=staging_root,
                    force_rebuild=force_rebuild_staging,
                )
                batch_manifest_path = str(Path(manifest.staging_dir) / "batch_manifest.json")
                global_profile_path = manifest.profile_path

        if manifest is not None and manifest.batches:
            total_batches_staged = len(manifest.batches)
            ranked_ids = BatchScheduler.rank_batches(manifest.batches)
            if max_batches is not None and max_batches > 0:
                selected_ids = ranked_ids[: int(max_batches)]
            else:
                selected_ids = ranked_ids

            by_id = {b.batch_id: b for b in manifest.batches}
            shared_cfg = dataclass_replace(
                primary_cfg,
                global_codebooks_path=manifest.codebooks_path,
            )
            all_strat_labels: set[str] = set()
            for bid in selected_ids:
                entry = by_id[bid]
                ordered_partition_ids.append(bid)
                partition_file_map[bid] = Path(entry.file_path)
                partition_cfg_map[bid] = shared_cfg
                partition_note_map[bid] = build_batch_context_note(
                    manifest.global_profile_summary, entry
                )
                lbls = {
                    lbl for lbl, cnt in (entry.stratify_counts or entry.label_counts).items()
                    if cnt > 0
                }
                batch_labels_map[bid] = lbls
                all_strat_labels |= lbls
            # Require covering labels present in the selected budget before saturation stops early
            required_labels = all_strat_labels or None
        else:
            # Small single file: execute directly without staging overhead
            pid = single_path.name
            ordered_partition_ids = [pid]
            partition_file_map[pid] = single_path
            partition_cfg_map[pid] = primary_cfg
            partition_note_map[pid] = None
            if profile is not None:
                gp_path = dataset_run_dir / "global_profile.json"
                gp_path.write_text(
                    json.dumps(profile.to_compact_summary(), indent=2, ensure_ascii=True),
                    encoding="utf-8",
                )
                global_profile_path = str(gp_path)
    else:
        # Pre-partitioned multi-file run (or batching explicitly disabled)
        for p in paths:
            pid = p.name
            if pid in partition_file_map:
                pid = f"{p.parent.name}_{p.name}"
            ordered_partition_ids.append(pid)
            partition_file_map[pid] = p
            partition_cfg_map[pid] = dataset_config or infer_dataset_config(p)
            partition_note_map[pid] = None
        if max_batches is not None and max_batches > 0 and len(ordered_partition_ids) > max_batches:
            total_batches_staged = len(ordered_partition_ids)
            ordered_partition_ids = ordered_partition_ids[: int(max_batches)]

    resolved_callables = llm_callables
    if resolved_callables is None and phase3a_runner is None:
        resolved_callables = build_phase3a_llm_callables(
            model_name=model_name,
            temperature=temperature,
            component_model_names=component_model_names,
        )

    exec_phase3a = phase3a_runner or run_phase3a_batch
    exec_pm = partition_memory_runner or run_partition_memory_extractor
    exec_cov = coverage_builder_runner or run_coverage_builder
    exec_merger = dataset_merger_runner or run_dataset_merger

    pm_model = (component_model_names or {}).get("partition_memory") or model_name
    pm_run_dirs: list[str] = []
    coverage_file_holder: dict[str, str | None] = {"path": None}
    completed_count_holder: dict[str, int] = {"count": 0}
    completed_memories_holder: list[dict[str, Any]] = []
    stop_state: dict[str, Any] = {"stop_reason": None, "novelty_curve": None}

    def _emit(event: str, pid: str, info: dict[str, Any]) -> None:
        if event == "saturation_stop":
            stop_state["stop_reason"] = "saturation"
            stop_state["novelty_curve"] = list(info.get("novelty_curve") or [])
        if on_partition_event is not None:
            on_partition_event(event, pid, info)

    def _run_single(partition_id: str) -> SinglePartitionResult:
        t0 = perf_counter()
        target_path = partition_file_map[partition_id]
        target_cfg = partition_cfg_map[partition_id]
        context_note = partition_note_map.get(partition_id)
        try:
            batch_result = exec_phase3a(
                target_path,
                dataset_config=target_cfg,
                model_name=model_name,
                temperature=temperature,
                max_rounds=max_rounds,
                execution_mode="full_batch",
                enable_critic=enable_critic,
                caller_mode=caller_mode,
                llm_callables=resolved_callables,
                component_model_names=component_model_names,
                batch_context_note=context_note,
            )
            ap = dict(batch_result.get("artifact_paths") or {})
            comp_run_path = str(ap.get("component_run_path") or "").strip()
            partition_run_dir = (
                str(Path(comp_run_path).parent) if comp_run_path else None
            )
            report_dir = str(ap.get("final_batch_report_run_dir") or "").strip()
            report_path = str(
                ap.get("final_report_path") or ap.get("report_path") or ""
            ).strip()

            if not report_dir and report_path:
                report_dir = str(Path(report_path).parent)

            # Copy markdown report into this dataset run's batch_reports/ folder for Dataset Merger
            staged_md_path: str | None = None
            if report_dir:
                candidate_md = Path(report_dir) / "final_report.md"
                if not candidate_md.is_file():
                    md_files = sorted(Path(report_dir).glob("*.md"))
                    candidate_md = md_files[0] if md_files else candidate_md
                if candidate_md.is_file():
                    dest_md = staged_reports_dir / f"{_safe_filename(partition_id)}.md"
                    shutil.copy2(candidate_md, dest_md)
                    staged_md_path = str(dest_md)

            partition_memory: dict[str, Any] | None = None
            pm_run_dir: str | None = None
            if report_dir and Path(report_dir).is_dir():
                _emit("phase", partition_id, {"phase": "partition_memory"})
                pm_res = exec_pm(
                    report_dir,
                    partition_id=partition_id,
                    llm_callable=synthesis_llm_callable,
                    model_name=pm_model,
                    temperature=temperature,
                )
                pm_dict = pm_res.get("partition_memory")
                if isinstance(pm_dict, dict) and pm_dict and "error" not in pm_dict:
                    partition_memory = pm_dict
                    pm_paths = dict(pm_res.get("artifact_paths") or {})
                    pm_file = pm_paths.get("partition_memory_path") or next(
                        iter(pm_paths.values()), ""
                    )
                    if pm_file:
                        pm_run_dir = str(Path(pm_file).parent)
                        pm_run_dirs.append(pm_run_dir)
                    completed_memories_holder.append(pm_dict)
                else:
                    logger.warning(
                        "Partition Memory Extractor returned error/empty for %s: %s",
                        partition_id,
                        pm_dict,
                    )
            else:
                logger.warning(
                    "No final_batch_report_run_dir found for partition %s; skipping memory extraction.",
                    partition_id,
                )

            completed_count_holder["count"] += 1
            return SinglePartitionResult(
                partition_name=partition_id,
                status="completed",
                batch_report=report_path or report_dir or None,
                partition_run_dir=partition_run_dir,
                partition_memory=partition_memory,
                partition_memory_run_dir=pm_run_dir,
                report_markdown_path=staged_md_path,
                duration_seconds=round(perf_counter() - t0, 3),
            )
        except Exception as exc:
            logger.exception("Partition %s execution failed: %s", partition_id, exc)
            return SinglePartitionResult(
                partition_name=partition_id,
                status="failed",
                error_message=str(exc),
                duration_seconds=round(perf_counter() - t0, 3),
            )
        finally:
            gc.collect()

    def _run_cov(memories: list[dict[str, Any]], total: int) -> dict[str, Any]:
        if not pm_run_dirs:
            return {"dataset_memory": None}
        _emit("phase", resolved_dataset_name, {"phase": "coverage_builder"})
        resolved_stop = stop_state.get("stop_reason") or (
            "budget_reached"
            if total_batches_staged is not None and len(ordered_partition_ids) < int(total_batches_staged)
            else "all_completed"
        )
        res = exec_cov(
            list(pm_run_dirs),
            resolved_dataset_name,
            global_profile_summary=global_profile_summary,
            batches_total=total_batches_staged or total,
            stop_reason=resolved_stop,
            novelty_curve=stop_state.get("novelty_curve"),
        )
        cov_paths = dict(res.get("artifact_paths") or {})
        dm_path = cov_paths.get("dataset_memory_path")
        if dm_path:
            coverage_file_holder["path"] = str(dm_path)
        return res

    def _run_merge(dataset_memory: dict[str, Any]) -> dict[str, Any]:
        _emit("phase", resolved_dataset_name, {"phase": "dataset_merger"})
        md_files = list(staged_reports_dir.glob("*.md"))
        if not md_files:
            logger.warning("No batch markdown reports available for Dataset Merger.")
            return {"final_dataset_report": None}
        cov_file = coverage_file_holder.get("path") or ""
        if not cov_file:
            fallback_cov = dataset_run_dir / "coverage_for_merger.json"
            fallback_cov.write_text(
                json.dumps(dataset_memory, indent=2, ensure_ascii=True, default=str),
                encoding="utf-8",
            )
            cov_file = str(fallback_cov)

        merger_callable = synthesis_llm_callable
        if merger_callable is None and resolved_callables is not None:
            merger_callable = resolved_callables.get("final_batch_report")
        if merger_callable is None:
            merger_callable = build_phase3a_llm_callables(
                model_name=pm_model,
                temperature=temperature,
            )["final_batch_report"]

        merge_artifacts = exec_merger(
            batch_reports_dir=str(staged_reports_dir),
            coverage_file=cov_file,
            output_dir=str(merger_output_dir),
            llm_callable=merger_callable,
        )
        if getattr(merge_artifacts, "success", False) and getattr(merge_artifacts, "parsed_report", None) is not None:
            parsed = merge_artifacts.parsed_report
            report_dict = parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else dict(parsed)
            return {"final_dataset_report": report_dict}
        err = getattr(merge_artifacts, "error_message", "Dataset merger returned no report")
        raise RuntimeError(str(err))

    artifacts = run_full_dataset(
        ordered_partition_ids,
        dataset_name=resolved_dataset_name,
        max_retries=max_retries,
        run_single_batch=_run_single,
        run_coverage_builder=_run_cov,
        run_dataset_merger=_run_merge,
        log_dir=log_dir,
        early_stop_patience=early_stop_patience if len(ordered_partition_ids) > 1 else None,
        min_batches_before_stop=min_batches_before_stop,
        required_labels=required_labels,
        batch_labels_map=batch_labels_map or None,
        total_batches_staged=total_batches_staged,
        batch_manifest_path=batch_manifest_path,
        global_profile_path=global_profile_path,
        run_id=run_id,
        on_partition_event=_emit,
    )
    artifacts.coverage_file_path = coverage_file_holder.get("path")
    if merger_output_dir.is_dir():
        artifacts.final_report_output_dir = str(merger_output_dir)

    # Re-persist record so coverage_file_path and final_report_output_dir are captured
    from atlas.runtime.dataset.runtime_artifacts import save_dataset_run_record

    save_dataset_run_record(dataset_run_dir, artifacts)
    return artifacts
