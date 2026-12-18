"""Helpers for extracting text from OpenAI Responses API objects."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import threading
from typing import Any, Callable, Iterator


def load_local_dotenv(start_path: str | Path | None = None) -> Path | None:
    """Load the nearest repo-local .env file without overriding shell vars."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return None

    anchor = Path(start_path or __file__).resolve()
    search_root = anchor if anchor.is_dir() else anchor.parent

    for candidate_dir in (search_root, *search_root.parents):
        candidate = candidate_dir / ".env"
        if candidate.is_file():
            load_dotenv(candidate, override=False)
            return candidate
    return None


_LOADED_DOTENV_PATH = load_local_dotenv()


_RESPONSES_MODELS_WITHOUT_TEMPERATURE_PREFIXES = (
    # Exclude reasoning-default model families that reject the `temperature`
    # parameter at the transport layer unless reasoning effort is explicitly
    # disabled. GPT-5.4 and GPT-5-mini continue to accept temperature.
    "gpt-5-nano",
    "gpt-5.5",
    "gpt-5.6",
    "gpt-6",
)


def build_responses_create_kwargs(
    *,
    model_name: str,
    prompt_text: str | list[dict[str, Any]],
    temperature: float | None = None,
) -> dict[str, Any]:
    """Build OpenAI Responses API kwargs with model-specific compatibility.

    Some models reject parameters that older models accept. Keep the request
    shape minimal for those cases so runs fail less often on transport-level
    incompatibilities.
    """

    kwargs: dict[str, Any] = {
        "model": model_name,
        "input": prompt_text,
    }
    if temperature is None:
        return kwargs

    normalized_model = model_name.strip().lower()
    if normalized_model.startswith(_RESPONSES_MODELS_WITHOUT_TEMPERATURE_PREFIXES):
        return kwargs

    kwargs["temperature"] = temperature
    return kwargs


def _iter_output_text_blocks(response: Any) -> list[str]:
    blocks: list[str] = []

    for output in list(getattr(response, "output", []) or []):
        if getattr(output, "type", None) != "message":
            continue

        for content in list(getattr(output, "content", []) or []):
            if getattr(content, "type", None) != "output_text":
                continue

            text = getattr(content, "text", None)
            if isinstance(text, str) and text.strip():
                blocks.append(text)

    return blocks


_USAGE_LISTENERS_LOCK = threading.Lock()
_USAGE_LISTENERS: list[Callable[[dict[str, Any]], None]] = []
_ACTIVE_USAGE_COMPONENT: ContextVar[str] = ContextVar(
    "atlas_usage_component", default="unknown"
)


@contextmanager
def usage_component_scope(component_name: str) -> Iterator[None]:
    """Bind the active ATLAS component name for thread/async-safe usage attribution."""
    normalized = str(component_name or "unknown").strip() or "unknown"
    token = _ACTIVE_USAGE_COMPONENT.set(normalized)
    try:
        yield
    finally:
        _ACTIVE_USAGE_COMPONENT.reset(token)


def register_usage_listener(listener: Callable[[dict[str, Any]], None]) -> None:
    """Register a thread-safe callback notified when a response with usage is extracted."""
    with _USAGE_LISTENERS_LOCK:
        if listener not in _USAGE_LISTENERS:
            _USAGE_LISTENERS.append(listener)


def unregister_usage_listener(listener: Callable[[dict[str, Any]], None]) -> None:
    """Unregister a previously registered usage listener."""
    with _USAGE_LISTENERS_LOCK:
        if listener in _USAGE_LISTENERS:
            _USAGE_LISTENERS.remove(listener)


def _extract_usage_record(response: Any) -> dict[str, Any] | None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
    output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", input_tokens + output_tokens) or 0)
    details = getattr(usage, "input_tokens_details", None)
    cached_tokens = int(getattr(details, "cached_tokens", 0) or 0) if details is not None else 0
    model = str(getattr(response, "model", "") or "").strip() or "unknown"
    return {
        "component": _ACTIVE_USAGE_COMPONENT.get(),
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_tokens": cached_tokens,
        "total_tokens": total_tokens,
    }


def _notify_usage_listeners(response: Any) -> None:
    record = _extract_usage_record(response)
    if record is None:
        return
    with _USAGE_LISTENERS_LOCK:
        listeners = list(_USAGE_LISTENERS)
    for listener in listeners:
        try:
            listener(dict(record))
        except Exception:
            pass


def extract_response_text(response: Any) -> str:
    """Return text content while collapsing exact duplicate text blocks.

    The SDK's ``response.output_text`` concatenates every ``output_text`` block
    from every message output with no separator. For strict text protocols, that
    can turn a duplicated assistant reply into an unparsable flat string.
    """
    _notify_usage_listeners(response)

    text_blocks = _iter_output_text_blocks(response)
    if not text_blocks:
        output_text = getattr(response, "output_text", "")
        return output_text if isinstance(output_text, str) else ""

    normalized_blocks = [block.strip() for block in text_blocks]
    if len(normalized_blocks) > 1 and len(set(normalized_blocks)) == 1:
        return text_blocks[0]

    return "".join(text_blocks)
