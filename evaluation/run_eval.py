"""
Commands (from nids-smell-audit/)
---------------------------------
  python evaluation/run_eval.py list      [--stage E1]
  python evaluation/run_eval.py estimate  [--stage E1 ...]
  python evaluation/run_eval.py status
  python evaluation/run_eval.py run --stage CANARY --dry-run
  python evaluation/run_eval.py run --stage E3B
  python evaluation/run_eval.py run --stage E1 --limit 3 --max-cost-eur 5
  python evaluation/run_eval.py run --stage E1 --only E1:D01:s1 --force

Stages (recommended order): CANARY -> E3B -> E3A -> E1 -> E6 -> E2 -> E4
(E2 progressive 01-03 are `optional`: add `--include-optional`.)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
OUT = HERE / "outputs"
STATE_PATH = OUT / "pipeline_state.json"
LOG_DIR = OUT / "pipeline_logs"
PROFILE_PATH = HERE / "pipeline_profile.json"
DATASETS_MANIFEST = HERE / "data_prep" / "manifests" / "datasets_manifest.json"
MODELS_MATRIX = HERE / "models" / "models_matrix.json"
FLOOD_PY = HERE / "baselines" / "flood_et_al" / ".venv" / "Scripts" / "python.exe"

PY = sys.executable
STAGE_ORDER = ["CANARY", "E3B", "E3A", "E1", "E3B_EXT", "E3A_EXT", "E1_EXT", "E6", "E2", "E4"]
_state_lock = threading.Lock()

# dataset_id -> (builtin config name | None, evaluation/configs json | None, flood metadata json)
CORE_DATASET_IDS = ["D01", "D02", "D03", "D04", "D05", "D06"]
EXTENDED_DATASET_IDS = ["D06b", "D07", "D08", "D09", "D11", "D12"]

DATASETS: dict[str, dict[str, Any]] = {
    "D01": {"config_name": "unsw_nb15", "flood": "d01_unsw_nb15_train.json"},
    "D02": {"config_name": "cic_ids_2017", "flood": "d02_cicids2017_wed_raw.json"},
    "D03": {"config_json": "d03_cicids2017_repaired_config.json", "flood": "d03_cicids2017_repaired.json"},
    "D04": {"config_json": "d04_bot_iot_config.json", "flood": "d04_bot_iot.json"},
    "D05": {"config_json": "d05_ton_iot_config.json", "flood": "d05_ton_iot.json"},
    "D06": {"config_json": "d06_clean_synth_config.json", "flood": "d06_clean_synth.json"},
    "D06b": {"config_json": "d06_clean_synth_config.json", "flood": "d06_clean_synth.json"},
    "D07": {"config_json": "d07_cicids2018_config.json", "flood": "d07_cicids2018.json"},
    "D08": {"config_json": "d08_ciciot2023_config.json", "flood": "d08_ciciot2023.json"},
    "D09": {"config_json": "d09_ctu13_neris1_config.json", "flood": "d09_ctu13_neris1.json"},
    "D11": {"config_json": "d11_kdd99_config.json", "flood": "d11_kdd99.json"},
    "D12": {"config_json": "d12_nsl_kdd_config.json", "flood": "d12_nsl_kdd.json"},
}


@dataclass
class Job:
    job_id: str
    stage: str
    kind: str  # "free" | "llm"
    cmd: list[str]
    out_dir: Path
    est_minutes: float
    est_eur: float
    env_required: list[str] = field(default_factory=list)
    inputs: list[Path] = field(default_factory=list)
    done_kind: str = "manifest"  # manifest | e3b | e3a
    optional: bool = False
    gate: str | None = None  # stage that must be fully done first
    dry_cmd: list[str] | None = None
    placeholder_slot: str | None = None


# ----------------------------------------------------------------------------- helpers
def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(p)


def _load_profile() -> dict[str, Any]:
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def _dataset_csv(ds: str) -> Path:
    m = json.loads(DATASETS_MANIFEST.read_text(encoding="utf-8"))["datasets"]
    return REPO_ROOT / m[ds]["csv_path"]


def _ds_args(ds: str) -> list[str]:
    d = DATASETS[ds]
    if d.get("config_name"):
        return ["--config-name", d["config_name"]]
    return ["--dataset-config", _rel(HERE / "configs" / d["config_json"])]


def _ds_input_files(ds: str) -> list[Path]:
    files = [_dataset_csv(ds)]
    if DATASETS[ds].get("config_json"):
        files.append(HERE / "configs" / DATASETS[ds]["config_json"])
    return files


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_state() -> dict[str, Any]:
    if STATE_PATH.is_file():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"schema_version": "1.0", "jobs": {}}


def save_state(state: dict[str, Any]) -> None:
    with _state_lock:
        _atomic_write(STATE_PATH, json.dumps(state, indent=2) + "\n")


# ----------------------------------------------------------------------------- done checks
def is_done(job: Job) -> bool:
    """Filesystem is the source of truth (dry-run / failed / partial never count as done)."""
    if job.done_kind == "manifest":
        mp = job.out_dir / "eval_manifest.json"
        if not mp.is_file():
            return False
        try:
            return json.loads(mp.read_text(encoding="utf-8")).get("status") == "completed"
        except json.JSONDecodeError:
            return False
    if job.done_kind == "e3b":
        lp = job.out_dir / "latest_alerts.json"
        if not lp.is_file():
            return False
        try:
            d = json.loads(lp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        return not d.get("is_partial_sweep", True) and "alerts" in d
    if job.done_kind == "e3a":
        lp = job.out_dir / "latest.json"
        if not lp.is_file():
            return False
        try:
            d = json.loads(lp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        return bool(d.get("results"))
    return False


def read_run_facts(job: Job) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    mp = job.out_dir / "eval_manifest.json"
    if mp.is_file():
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
            facts["status"] = m.get("status")
            facts["duration_s"] = m.get("duration_s")
            usage = m.get("api_usage") or m.get("token_usage") or {}
            if usage:
                facts["input_tokens"] = usage.get("input_tokens")
                facts["output_tokens"] = usage.get("output_tokens")
            if m.get("estimated_cost_usd") is not None:
                facts["estimated_cost_usd"] = m["estimated_cost_usd"]
        except json.JSONDecodeError:
            pass
    return facts


def archive_failed(job: Job, attempt: int) -> None:
    if job.out_dir.exists() and any(job.out_dir.iterdir()):
        dst = job.out_dir.with_name(job.out_dir.name + f"__failed_{attempt}")
        n = 0
        while dst.exists():
            n += 1
            dst = job.out_dir.with_name(job.out_dir.name + f"__failed_{attempt}_{n}")
        shutil.move(str(job.out_dir), str(dst))


# ----------------------------------------------------------------------------- job registry
def build_jobs() -> list[Job]:
    prof = _load_profile()
    var = prof["variants"]
    eur_anchor = float(prof["luna_full_run_eur_anchor"])
    full_tokens = var["04_added_3_rounds"]["in_k"] + var["04_added_3_rounds"]["out_k"]
    seeds = ["s1", "s2", "s3"]
    jobs: list[Job] = []

    def abl_cmd(script: str, ds: str, seed: str, out_dir: Path, extra: list[str] | None = None) -> list[str]:
        return [
            PY, _rel(HERE / "ablations" / f"{script}.py"),
            "--dataset-id", ds, "--csv", _rel(_dataset_csv(ds)), *_ds_args(ds),
            "--seed-label", seed, "--log-dir", _rel(out_dir), *(extra or []),
        ]

    def abl_job(stage: str, script: str, ds: str, seed: str, *, optional=False, gate=None,
                l0=False) -> Job:
        v = var[script]
        tag = f"{ds}-L0" if l0 else ds
        out_dir = OUT / "ablations" / script / (f"{ds}_L0" if l0 else ds) / seed
        if l0:
            csv = _rel(REPO_ROOT / "data" / "anonymized" / "partition_p02.csv")
            cmd = [
                PY, _rel(HERE / "ablations" / f"{script}.py"),
                "--dataset-id", ds, "--csv", csv,
                "--dataset-config", _rel(HERE / "configs" / "l0_p02_config.json"),
                "--representation", "L0", "--seed-label", seed, "--log-dir", _rel(out_dir),
            ]
            inputs = [REPO_ROOT / csv, HERE / "configs" / "l0_p02_config.json"]
        else:
            cmd = abl_cmd(script, ds, seed, out_dir)
            inputs = _ds_input_files(ds)
        tok = v["in_k"] + v["out_k"]
        return Job(
            job_id=f"{stage}:{script}:{tag}:{seed}", stage=stage, kind="llm", cmd=cmd,
            dry_cmd=cmd + ["--dry-run"], out_dir=out_dir, est_minutes=float(v["minutes"]),
            est_eur=round(eur_anchor * tok / full_tokens, 3), env_required=["OPENAI_API_KEY"],
            inputs=inputs, optional=optional, gate=gate,
        )

    # --- CANARY: cheapest live end-to-end check (1 cognitive-only run on the clean synthetic set)
    jobs.append(abl_job("CANARY", "01_only_cognitive", "D06", "canary"))

    # --- E3b / E3a: free baselines on core D01-D06 and extended D06b, D07-D09, D11-D12
    for stage_prefix, ds_list in [("", CORE_DATASET_IDS), ("_EXT", EXTENDED_DATASET_IDS)]:
        for ds in ds_list:
            out_dir = OUT / "baselines" / "deterministic_pipeline" / ds
            jobs.append(Job(
                job_id=f"E3B{stage_prefix}:{ds}", stage=f"E3B{stage_prefix}", kind="free",
                cmd=[PY, _rel(HERE / "baselines" / "deterministic_pipeline" / "run_deterministic.py"),
                     "--dataset-id", ds, "--csv", _rel(_dataset_csv(ds)), *_ds_args(ds), "--mode", "full",
                     "--results", _rel(out_dir)],
                out_dir=out_dir, est_minutes=prof["e3b_minutes"].get(ds, 5), est_eur=0.0,
                inputs=_ds_input_files(ds), done_kind="e3b",
            ))
            out_dir = OUT / "baselines" / "flood_et_al" / ds
            jobs.append(Job(
                job_id=f"E3A{stage_prefix}:{ds}", stage=f"E3A{stage_prefix}", kind="free",
                cmd=[str(FLOOD_PY), _rel(HERE / "baselines" / "flood_et_al" / "run_flood.py"),
                     "--dataset-id", ds, "--csv", _rel(_dataset_csv(ds)),
                     "--metadata", _rel(HERE / "baselines" / "flood_et_al" / "metadata_adapted" / DATASETS[ds]["flood"]),
                     "--results", _rel(out_dir)],
                out_dir=out_dir, est_minutes=prof["e3a_minutes"].get(ds, 15), est_eur=0.0,
                inputs=[_dataset_csv(ds), FLOOD_PY], done_kind="e3a",
            ))

    # --- E1: full ATLAS (3 rounds + critic) — D01..D06 once + 2 extra seeds on anchors D01,D02,D04
    for ds in CORE_DATASET_IDS:
        jobs.append(abl_job("E1", "04_added_3_rounds", ds, "s1", gate="CANARY"))
    for ds in ["D01", "D02", "D04"]:
        for sd in ["s2", "s3"]:
            jobs.append(abl_job("E1", "04_added_3_rounds", ds, sd, gate="CANARY"))

    # --- E1_EXT: extended benchmark (D06b, D07, D08, D09, D11, D12 x 1 seed)
    for ds in EXTENDED_DATASET_IDS:
        jobs.append(abl_job("E1_EXT", "04_added_3_rounds", ds, "s1", gate="CANARY"))

    # --- E6: L0 vs L1 on D02 (P02)
    for sd in seeds:
        jobs.append(abl_job("E6", "04_added_3_rounds", "D02", sd, gate="CANARY", l0=True))

    # --- E2: A1-A4 (core) + progressive 01-03 (optional)
    for script in ["00_a1_direct_react", "05_a2_sequential", "06_a3_no_critic", "07_a4_one_round_full_batch"]:
        for sd in seeds:
            jobs.append(abl_job("E2", script, "D01", sd, gate="CANARY"))
    for script in ["01_only_cognitive", "02_added_workers", "03_added_critic"]:
        for sd in seeds:
            jobs.append(abl_job("E2", script, "D01", sd, optional=True, gate="CANARY"))

    # --- E4: capability ladder (O1, O3) + cross-provider (M2, M3) on D01
    matrix = json.loads(MODELS_MATRIX.read_text(encoding="utf-8"))["models"]
    mult = prof["model_multipliers"]
    full_min = var["04_added_3_rounds"]["minutes"]
    for slot in ["O1", "O3", "M2", "M3"]:
        m = matrix[slot]
        for sd in seeds:
            out_dir = OUT / "models" / slot / "D01" / sd
            ds = "D01"
            cmd = [PY, _rel(HERE / "models" / "run_model_comparison.py"), "--slot", slot,
                   "--dataset-id", ds, "--csv", _rel(_dataset_csv(ds)), *_ds_args(ds),
                   "--seed-label", sd, "--log-dir", _rel(out_dir)]
            jobs.append(Job(
                job_id=f"E4:{slot}:{ds}:{sd}", stage="E4", kind="llm", cmd=cmd,
                dry_cmd=cmd + ["--dry-run"], out_dir=out_dir,
                est_minutes=round(full_min * mult[slot]["time"], 1),
                est_eur=round(eur_anchor * mult[slot]["cost_vs_luna"], 2),
                env_required=[m["api_key_env"]], inputs=_ds_input_files(ds),
                gate="CANARY", placeholder_slot=slot,
            ))
    return jobs


# ----------------------------------------------------------------------------- preflight
def preflight(job: Job) -> list[str]:
    problems: list[str] = []
    for p in job.inputs:
        if not p.exists():
            problems.append(f"missing input: {_rel(p)}")
    for env in job.env_required:
        if not os.environ.get(env):
            problems.append(f"env var not set: {env} (loaded from .env if present)")
    if job.placeholder_slot:
        m = json.loads(MODELS_MATRIX.read_text(encoding="utf-8"))["models"][job.placeholder_slot]
        if "REPLACE_ME" in json.dumps(m):
            problems.append(f"models_matrix.json slot {job.placeholder_slot} still has REPLACE_ME placeholders")
    return problems


def load_dotenv() -> None:
    p = REPO_ROOT / ".env"
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ----------------------------------------------------------------------------- execution
def run_job(job: Job, state: dict[str, Any], args: argparse.Namespace) -> tuple[str, str]:
    js = state["jobs"].setdefault(job.job_id, {"attempts": 0, "history": []})
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    last = "failed"
    for local_try in range(1, args.max_attempts + 1):
        js["attempts"] += 1
        attempt = js["attempts"]
        js.update(status="running", started_at=datetime.now(timezone.utc).isoformat())
        save_state(state)
        if args.dry_run and job.dry_cmd is None:
            print(f"   [dry-run] would run: {' '.join(job.cmd)}")
            js["status"] = "pending"
            save_state(state)
            return job.job_id, "dry_run"
        job.out_dir.mkdir(parents=True, exist_ok=True)
        cmd = job.dry_cmd if args.dry_run else job.cmd
        log_path = LOG_DIR / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', job.job_id)}__a{attempt}.log"
        t0 = time.time()
        with log_path.open("w", encoding="utf-8") as lf:
            lf.write("$ " + " ".join(cmd) + "\n\n")
            lf.flush()
            proc = subprocess.run(cmd, cwd=REPO_ROOT, stdout=lf, stderr=subprocess.STDOUT, text=True)
        dt = time.time() - t0
        if args.dry_run:
            ok = proc.returncode == 0
            js["status"] = "pending"
            save_state(state)
            return job.job_id, "dry_run_ok" if ok else "dry_run_FAILED"
        ok = proc.returncode == 0 and is_done(job)
        facts = read_run_facts(job)
        js["history"].append({"attempt": attempt, "returncode": proc.returncode, "ok": ok,
                              "wall_s": round(dt, 1), "log": _rel(log_path), **facts})
        if ok:
            facts.pop("status", None)
            js.update(status="done", finished_at=datetime.now(timezone.utc).isoformat(), **facts)
            save_state(state)
            return job.job_id, "done"
        last = "failed"
        js["status"] = "failed"
        save_state(state)
        archive_failed(job, attempt)
        if local_try < args.max_attempts:
            time.sleep(args.retry_wait_s)
    return job.job_id, last


def select_jobs(jobs: list[Job], args: argparse.Namespace) -> list[Job]:
    sel = [j for j in jobs if (not args.stage or j.stage in args.stage)]
    if args.only:
        sel = [j for j in sel if any(re.fullmatch(o.replace("*", ".*"), j.job_id) for o in args.only)]
    if not getattr(args, "include_optional", False) and not args.only:
        sel = [j for j in sel if not j.optional]
    return sel


def stage_complete(jobs: list[Job], stage: str) -> bool:
    return all(is_done(j) for j in jobs if j.stage == stage and not j.optional)


def cmd_list(args: argparse.Namespace) -> int:
    jobs = select_jobs(build_jobs(), args)
    for j in jobs:
        flag = "DONE " if is_done(j) else "todo "
        print(f"{flag} {j.job_id:<46} {j.kind:<4} ~{j.est_minutes:>5.1f} min  ~EUR {j.est_eur:>5.2f}"
              f"{'  [optional]' if j.optional else ''}")
    print(f"\n{len(jobs)} jobs ({sum(is_done(j) for j in jobs)} done)")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    jobs = build_jobs()
    state = load_state()
    print(f"{'stage':<7}{'done':>6}{'todo':>6}{'failed-in-state':>17}{'~min left':>11}{'~EUR left':>11}")
    for st in STAGE_ORDER:
        sj = [j for j in jobs if j.stage == st and not j.optional]
        done = [j for j in sj if is_done(j)]
        todo = [j for j in sj if not is_done(j)]
        failed = [j for j in todo if state["jobs"].get(j.job_id, {}).get("status") == "failed"]
        print(f"{st:<7}{len(done):>6}{len(todo):>6}{len(failed):>17}"
              f"{sum(j.est_minutes for j in todo):>11.0f}{sum(j.est_eur for j in todo):>11.2f}")
    return 0


def cmd_estimate(args: argparse.Namespace) -> int:
    jobs = select_jobs(build_jobs(), args)
    todo = [j for j in jobs if not is_done(j)]
    by_stage: dict[str, list[Job]] = {}
    for j in todo:
        by_stage.setdefault(j.stage, []).append(j)
    tot_min = tot_eur = 0.0
    print(f"{'stage':<8}{'jobs':>5}{'seq. hours':>12}{'EUR (central)':>15}")
    for st in STAGE_ORDER:
        if st not in by_stage:
            continue
        mins = sum(j.est_minutes for j in by_stage[st])
        eur = sum(j.est_eur for j in by_stage[st])
        tot_min += mins
        tot_eur += eur
        print(f"{st:<8}{len(by_stage[st]):>5}{mins / 60:>12.1f}{eur:>15.2f}")
    print(f"{'TOTAL':<8}{len(todo):>5}{tot_min / 60:>12.1f}{tot_eur:>15.2f}")
    print("\nCentral estimates; see evaluation/pipeline_profile.json for assumptions (esp. O3/M2/M3 prices).")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    load_dotenv()
    all_jobs = build_jobs()
    sel = select_jobs(all_jobs, args)
    state = load_state()
    todo: list[Job] = []
    for j in sel:
        if is_done(j) and not args.force:
            state["jobs"].setdefault(j.job_id, {"attempts": 0, "history": []})["status"] = "done"
            continue
        todo.append(j)
    if args.limit:
        todo = todo[: args.limit]
    print(f"[run_eval] selected={len(sel)} | already done={len(sel) - len([j for j in sel if not is_done(j)])}"
          f" | to run={len(todo)} | dry_run={args.dry_run}")

    runnable: list[Job] = []
    spent = 0.0
    for j in todo:
        if j.gate and not args.skip_gates and not args.dry_run and not stage_complete(all_jobs, j.gate):
            print(f"  SKIP {j.job_id}: gate stage {j.gate} not complete (use --skip-gates to override)")
            continue
        problems = preflight(j)
        if problems:
            print(f"  BLOCKED {j.job_id}: " + "; ".join(problems))
            continue
        if args.max_cost_eur is not None and not args.dry_run and spent + j.est_eur > args.max_cost_eur:
            print(f"  BUDGET STOP before {j.job_id}: est. EUR {spent + j.est_eur:.2f} > cap {args.max_cost_eur}")
            break
        spent += j.est_eur
        runnable.append(j)

    print(f"[run_eval] runnable={len(runnable)} | est. wall={sum(j.est_minutes for j in runnable):.0f} min"
          f" | est. cost=EUR {spent:.2f}")
    results: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(run_job, j, state, args): j for j in runnable}
        for fut in as_completed(futs):
            try:
                jid, res = fut.result()
            except Exception as exc:  # a crashing worker must never abort the whole queue
                jid, res = futs[fut].job_id, "failed"
                print(f"  [EXCEPTION] {jid}: {exc!r}")
            results[jid] = res
            print(f"  [{res.upper():<10}] {jid}")
    save_state(state)
    failed = [k for k, v in results.items() if v in {"failed", "dry_run_FAILED"}]
    print(f"[run_eval] finished: ok={len(results) - len(failed)} failed={len(failed)}")
    if failed:
        print("  Re-run the same command to retry only these (logs in evaluation/outputs/pipeline_logs/):")
        for k in failed:
            print("   -", k)
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Resumable ATLAS evaluation orchestrator")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("list", "estimate", "status", "run"):
        sp = sub.add_parser(name)
        sp.add_argument("--stage", nargs="*", choices=STAGE_ORDER, default=None)
        sp.add_argument("--only", nargs="*", default=None, help="job ids / wildcards, e.g. 'E1:*:D01:*'")
        sp.add_argument("--include-optional", action="store_true")
        if name == "run":
            sp.add_argument("--dry-run", action="store_true")
            sp.add_argument("--force", action="store_true", help="re-run even if done")
            sp.add_argument("--limit", type=int, default=None, help="max jobs this invocation")
            sp.add_argument("--jobs", type=int, default=1, help="parallel jobs (mind API rate limits)")
            sp.add_argument("--max-attempts", type=int, default=2)
            sp.add_argument("--retry-wait-s", type=float, default=20.0)
            sp.add_argument("--max-cost-eur", type=float, default=None)
            sp.add_argument("--skip-gates", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    return {"list": cmd_list, "estimate": cmd_estimate, "status": cmd_status, "run": cmd_run}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
