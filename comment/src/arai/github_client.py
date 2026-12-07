"""GitHub APIクライアント。"""

import os
import time

import httpx
from dotenv import load_dotenv


class GitHubClient:
    def __init__(self) -> None:
        load_dotenv()
        token = os.getenv("GITHUB_TOKEN")
        if not token:
            raise RuntimeError("GITHUB_TOKEN が設定されていません")
        self.client = httpx.Client(
            base_url="https://api.github.com",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            timeout=30,
        )

    def get(self, path: str, params: dict | None = None):
        for attempt in range(6):
            try:
                response = self.client.get(path, params=params)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                if attempt == 5:
                    raise RuntimeError("GitHub API通信の再試行上限に達しました") from exc
                time.sleep(2**attempt)
                continue
            if response.status_code == 401:
                raise RuntimeError("GitHub API認証に失敗しました (401)")
            if response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0":
                reset = int(response.headers.get("X-RateLimit-Reset", "0"))
                wait = max(0, reset - int(time.time()))
                if wait > 3600:
                    raise RuntimeError("レート制限解除まで60分を超えるため停止します")
                time.sleep(wait)
                continue
            if response.status_code >= 500:
                time.sleep(2**attempt)
                continue
            response.raise_for_status()
            return response
        raise RuntimeError("GitHub APIの再試行上限に達しました")
