from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..config import Settings


def _get_json(url: str, timeout: float = 3.0) -> object:
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_ollama(settings: Settings) -> dict:
    try:
        tags = _get_json(f"{settings.ollama_url}/api/tags")
        if not isinstance(tags, dict):
            raise ValueError("Ollama returned a non-object tags response")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        return {
            "connected": False,
            "model_available": False,
            "model": settings.ollama_model,
            "available_models": [],
            "error": f"Ollama did not respond on the configured loopback address: {type(exc).__name__}",
            "base_url": settings.ollama_url,
        }

    models = tags.get("models", []) if isinstance(tags.get("models", []), list) else []
    names = [str(item.get("name") or item.get("model") or "") for item in models if isinstance(item, dict)]
    configured = settings.ollama_model
    available = configured in names or (":" not in configured and any(name.split(":", 1)[0] == configured for name in names))
    details = None
    if available:
        try:
            request = urllib.request.Request(
                f"{settings.ollama_url}/api/show",
                data=json.dumps({"name": configured}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            detail_data = payload.get("details") if isinstance(payload, dict) else None
            if not isinstance(detail_data, dict):
                detail_data = {}
            details = {
                "family": detail_data.get("family"),
                "parameter_size": detail_data.get("parameter_size"),
                "quantization": detail_data.get("quantization_level"),
            }
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, TypeError):
            details = None
    return {
        "connected": True,
        "available": available,
        "model_available": available,
        "status": "available" if available else "connected",
        "model": configured,
        "models": names,
        "available_models": names,
        "model_count": len(names),
        "model_details": details,
        "error": None if available else "Configured model is not installed in Ollama.",
        "base_url": settings.ollama_url,
    }
