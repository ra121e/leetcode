"""OpenAI互換分類APIのクライアントとレート制御。"""

import json
import os
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError


class DailyQuotaExceeded(RuntimeError):
    """日次quota超過。呼出側が任意でリセット待ちを制御する。"""


class OpenAICompatibleClassifier:
    """APIキー、base_url、RPM制御、429/一時障害の再試行をまとめる。"""

    def __init__(self, config: dict) -> None:
        self.model = config["model"]
        self.base_url = config.get("base_url")
        key_name = config.get("api_key_env", "OPENAI_API_KEY")
        api_key = os.getenv(key_name)
        if not api_key:
            raise RuntimeError(f"分類用APIキー {key_name} がありません")
        requests_per_minute = float(config.get("requests_per_minute", 10))
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute は正数にしてください")
        self.min_interval = 60.0 / requests_per_minute
        self.last_request = 0.0
        self.client = OpenAI(api_key=api_key, base_url=self.base_url, max_retries=0, timeout=120)

    def complete_json(self, prompt: str, max_tokens: int = 1000) -> dict:
        """JSON objectを返す。429/5xx/接続障害は指数バックオフで再試行する。"""
        for attempt in range(6):
            now = time.monotonic()
            wait = self.min_interval - (now - self.last_request)
            if wait > 0:
                time.sleep(wait)
            self.last_request = time.monotonic()
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    temperature=0,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                    messages=[{"role": "user", "content": prompt}],
                )
                content = response.choices[0].message.content or "{}"
                return json.loads(content)
            except (RateLimitError, APIConnectionError, APITimeoutError, APIStatusError) as exc:
                status_code = getattr(exc, "status_code", None)
                if status_code not in (None, 429, 500, 502, 503, 504):
                    raise
                retry_after = self._retry_after(exc)
                if retry_after is not None and retry_after > 3600:
                    raise DailyQuotaExceeded("分類APIの日次quota上限を検出しました") from exc
                if attempt == 5:
                    raise RuntimeError("分類APIの再試行上限に達しました") from exc
                backoff = min(2**attempt + random.random(), 300)
                time.sleep(max(backoff, retry_after or 0))
        raise RuntimeError("分類APIの再試行上限に達しました")

    @staticmethod
    def _retry_after(exc: Exception) -> float | None:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", {}) or {}
        value = headers.get("retry-after") or headers.get("Retry-After")
        if value is None:
            try:
                payload = json.loads(response.text)
                errors = payload if isinstance(payload, list) else [payload]
                for item in errors:
                    message = str(item.get("error", {}).get("message", "")).lower()
                    details = item.get("error", {}).get("details", [])
                    metrics = " ".join(
                        str(detail.get("quotaMetric", "")).lower()
                        for detail in details
                        if isinstance(detail, dict)
                    )
                    if "per day limit exceeded" in message or "free_tier_requests" in metrics:
                        return 86400.0
            except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
                pass
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                retry_time = parsedate_to_datetime(str(value))
                if retry_time.tzinfo is None:
                    retry_time = retry_time.replace(tzinfo=UTC)
                return max(0.0, (retry_time - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None
