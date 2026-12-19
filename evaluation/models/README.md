# Model Comparison (`evaluation/models/`, E4)

Runs the **fixed full ATLAS harness** (`full_batch`, `max_rounds=3`, `enable_critic=True`, shared settings from [ablation_common.json](../configs/ablation_common.json)) across two orthogonal axes defined in [models_matrix.json](./models_matrix.json):

### Axis 1 — Cross-provider portability (`M1`, `M2`, `M3`)

| Slot | Role | Transport | Default status |
|---|---|---|---|
| **`M1`** | Primary economical model (`gpt-6-luna`) | `openai_responses` | `reused_from_e1: true` (0 new runs) |
| **`M2`** | Frontier model from a different family (e.g., Gemini, Claude) | `openai_compatible_chat` | Edit `model_id`, `base_url`, `api_key_env`, pricing |
| **`M3`** | Open-weight model (OpenRouter, Together, Groq, vLLM, Ollama) | `openai_compatible_chat` | Edit `model_id`, `base_url`, `api_key_env`, pricing |

### Axis 2 — Same-provider OpenAI capability scaling (`O1`, `O2`, `O3`)

Holds provider, Responses API transport, and instruction style constant to cleanly isolate **model capability** (`small` → `mid` → `frontier`):

| Slot | Capability tier | Transport | Default status |
|---|---|---|---|
| **`O1`** | Low (`gpt-5.4-mini`) | `openai_responses` | Ready (fill pricing for cost plots) |
| **`O2`** | Mid / primary low-cost (`gpt-6-luna`, `= M1`) | `openai_responses` | `reused_from_e1: true` (0 new runs) |
| **`O3`** | High / frontier (`gpt-6.1-sol`) | `openai_responses` | Ready (fill pricing for cost plots) |

> **Cost-profile comparison:** Highlights the three real deployment profiles — **open-weight** (e.g., Kimi/Qwen, `M3`), **proprietary low-cost** (`gpt-6-luna`, `M1`/`O2`), and **proprietary high-cost / frontier** (`gpt-6.1-sol`, `O3`, and alternative provider `M2`). Note that `openai_response.py` omits `temperature` for `gpt-6*` (reasoning-default) while sending `temperature=0.0` for `gpt-5.4-mini`.

## Notes
- `openai_compatible_chat` uses the OpenAI SDK against any OpenAI-compatible Chat Completions endpoint **without modifying `atlas/`**.
- `eval_manifest.json` logs exact tokens (`input`, `cached`, `output`), retries, errors, wall-clock duration, and `estimated_cost_usd` (once `pricing_usd_per_1m` is filled).
- Outputs are saved to `evaluation/outputs/models/<slot>/<dataset-id>/<seed-label>/` (gitignored).

## Usage (from `nids-smell-audit/`)

```powershell
# Validate slot config, API-key presence, CSV, and ATLAS signature (0 LLM calls)
..\.venv\Scripts\python.exe .\evaluation\models\run_model_comparison.py `
    --slot M2 `
    --dataset-id D01 `
    --csv .\data\UNSW_NB15\UNSW_NB15_testing-set.csv `
    --config-name unsw_nb15 `
    --seed-label s1 `
    --dry-run
```

Remove `--dry-run` once `M2`/`M3` model IDs, pricing, and API keys are set in `models_matrix.json` / `.env`.
