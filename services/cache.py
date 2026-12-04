"""경로 조회 결과를 짧게 캐싱한다.

같은 출발지·도착지·이동수단을 반복하는 사용자는 대부분 캐시에서 답이 나온다.
Redis 를 붙이기 전 단계의 프로세스 메모리 캐시이며, 서버를 재시작하면 비워진다.
"""

from __future__ import annotations

import threading
import time
from typing import Any

DEFAULT_TTL_SECONDS = 300  # 5분


class TTLCache:
    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS, max_items: int = 512) -> None:
        self._ttl = ttl_seconds
        self._max_items = max_items
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, value = item
            if expires_at < time.monotonic():
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if len(self._store) >= self._max_items:
                now = time.monotonic()
                self._store = {k: v for k, v in self._store.items() if v[0] >= now}
                if len(self._store) >= self._max_items:
                    oldest = min(self._store, key=lambda k: self._store[k][0])
                    self._store.pop(oldest, None)
            self._store[key] = (time.monotonic() + self._ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
