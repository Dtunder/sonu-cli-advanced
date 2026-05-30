"""
multi_provider_router.py
------------------------
Intelligent auto-router for Sonu CLI (ported from openclaude).

- Pings all configured providers on startup or dynamically
- Scores them by latency, cost, and health
- Routes each request to the optimal provider
- Falls back automatically if a provider fails
- Tracks real request timings over time
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Optional, List, Dict
import httpx

logger = logging.getLogger(__name__)

@dataclass
class Provider:
    name: str                        # e.g. "openai", "gemini", "ollama"
    ping_url: str                    # URL used to check health
    api_key_env: str                 # env var name for API key
    cost_per_1k_tokens: float        # estimated cost USD per 1k tokens
    big_model: str                   # model for large requests
    small_model: str                 # model for small requests
    latency_ms: float = 9999.0       # updated by benchmark
    healthy: bool = True             # updated by health checks
    request_count: int = 0           # total requests routed here
    error_count: int = 0             # total errors from this provider
    avg_latency_ms: float = 9999.0   # rolling average from real requests

    @property
    def api_key(self) -> Optional[str]:
        return os.getenv(self.api_key_env) if self.api_key_env else None

    @property
    def is_configured(self) -> bool:
        """True if the provider has an API key set or is local."""
        if self.name in ("ollama", "atomic-chat"):
            return True
        return bool(self.api_key)

    @property
    def error_rate(self) -> float:
        if self.request_count == 0:
            return 0.0
        return self.error_count / self.request_count

    def score(self, strategy: str = "balanced") -> float:
        if not self.healthy or not self.is_configured:
            return float("inf")

        latency_score = self.avg_latency_ms / 1000.0   # normalize to seconds
        cost_score = self.cost_per_1k_tokens * 100      # normalize to similar scale
        error_penalty = self.error_rate * 500           # heavy penalty for errors

        if strategy == "latency":
            return latency_score + error_penalty
        elif strategy == "cost":
            return cost_score + error_penalty
        else:  # balanced
            return (latency_score * 0.5) + (cost_score * 0.5) + error_penalty


def build_default_providers() -> List[Provider]:
    big = os.getenv("BIG_MODEL", "gemini-3.5-flash")
    small = os.getenv("SMALL_MODEL", "gemini-2.5-flash")
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    atomic_chat_url = os.getenv("ATOMIC_CHAT_BASE_URL", "http://127.0.0.1:1337")

    return [
        Provider(
            name="gemini",
            ping_url="https://generativelanguage.googleapis.com/v1/models",
            api_key_env="GEMINI_API_KEY",
            cost_per_1k_tokens=0.000075,
            big_model="gemini-3.5-flash",
            small_model="gemini-2.5-flash",
        ),
        Provider(
            name="openrouter",
            ping_url="https://openrouter.ai/api/v1/models",
            api_key_env="OPENROUTER_API_KEY",
            cost_per_1k_tokens=0.0,   # free models bevorzugt
            big_model="deepseek/deepseek-v4-flash:free",
            small_model="meta-llama/llama-3.3-70b-instruct:free",
        ),
        Provider(
            name="groq",
            ping_url="https://api.groq.com/openai/v1/models",
            api_key_env="GROQ_API_KEY",
            cost_per_1k_tokens=0.00015,
            big_model="llama-3.3-70b-versatile",
            small_model="llama-3.3-70b-versatile",
        ),
        Provider(
            name="ollama",
            ping_url=f"{ollama_url}/api/tags",
            api_key_env="",
            cost_per_1k_tokens=0.0,   # free — local
            big_model="llama3",
            small_model="llama3",
        ),
        Provider(
            name="atomic-chat",
            ping_url=f"{atomic_chat_url}/v1/models",
            api_key_env="",
            cost_per_1k_tokens=0.0,   # free — local
            big_model="llama3",
            small_model="llama3",
        ),
    ]


class MultiProviderRouter:
    def __init__(
        self,
        providers: Optional[List[Provider]] = None,
        strategy: Optional[str] = None,
        fallback_enabled: Optional[bool] = None,
    ):
        self.providers = providers or build_default_providers()
        self.strategy = strategy or os.getenv("ROUTER_STRATEGY", "balanced")
        self.fallback_enabled = (
            fallback_enabled
            if fallback_enabled is not None
            else os.getenv("ROUTER_FALLBACK", "true").lower() == "true"
        )
        self._initialized = False

    async def initialize(self) -> None:
        """Ping all providers and build initial latency scores."""
        tasks = []
        for p in self.providers:
            tasks.append(self._ping_provider(p))
        await asyncio.gather(*tasks, return_exceptions=True)
        available = [p for p in self.providers if p.healthy and p.is_configured]
        self._initialized = True

    async def _ping_provider(self, provider: Provider) -> None:
        if not provider.is_configured:
            provider.healthy = False
            return

        headers = {}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"

        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(provider.ping_url, headers=headers)
                elapsed_ms = (time.monotonic() - start) * 1000
                if resp.status_code in (200, 400, 401, 403):
                    provider.healthy = True
                    provider.latency_ms = elapsed_ms
                    provider.avg_latency_ms = elapsed_ms
                else:
                    provider.healthy = False
        except Exception:
            provider.healthy = False

    def select_provider(self) -> Optional[Provider]:
        available = [p for p in self.providers if p.healthy and p.is_configured]
        if not available:
            return None
        return min(available, key=lambda p: p.score(self.strategy))
