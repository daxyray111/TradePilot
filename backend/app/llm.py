"""Optional plain-language commentary. It cannot change signal numbers or place orders."""
import json, logging
import httpx
from .config import settings

SYSTEM = ("You are TradePilot Intelligence, an analytical trading assistant. Explain the supplied signal in under "
          "150 words using only the supplied data. Never invent prices, indicators or events, never promise "
          "profit, never change the direction or levels, and name the main risks and missing information.")


def commentary(signal: dict, transport=None) -> str | None:
    if not settings.llm_api_key:
        return None
    try:
        with httpx.Client(timeout=30, transport=transport) as client:
            r = client.post("https://api.anthropic.com/v1/messages",
                            headers={"x-api-key": settings.llm_api_key, "anthropic-version": "2023-06-01"},
                            json={"model": settings.llm_model, "max_tokens": 1000, "system": SYSTEM,
                                  "messages": [{"role": "user", "content": json.dumps(signal)}]})
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"]) or None
    except (httpx.HTTPError, KeyError, ValueError):
        logging.warning("AI commentary unavailable")  # never log the key or request
        return None
