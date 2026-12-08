"""Thread-safe TTL cache and public-only fallback snapshot storage."""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


class CacheService:
    """In-memory TTL cache with optional public-only JSON fallback snapshot."""

    def __init__(self, ttl_seconds: int = 120, snapshot_path: Optional[str] = None):
        self.ttl_seconds = max(5, int(ttl_seconds))
        self.snapshot_path = snapshot_path
        self._lock = threading.RLock()
        self._store: Dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if time.time() > expires_at:
                self._store.pop(key, None)
                return None
            return copy.deepcopy(value)

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = self.ttl_seconds if ttl_seconds is None else max(1, int(ttl_seconds))
        with self._lock:
            self._store[key] = (time.time() + ttl, copy.deepcopy(value))

    def get_or_load(self, key: str, loader: Callable[[], Any], ttl_seconds: Optional[int] = None) -> Any:
        cached = self.get(key)
        if cached is not None:
            return cached
        value = loader()
        self.set(key, value, ttl_seconds=ttl_seconds)
        return copy.deepcopy(value)

    def invalidate(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._store.keys())

    # Public-only fallback snapshot (never contains drafts/archived/secrets)
    def save_public_snapshot(self, namespace: str, payload: Any) -> None:
        if not self.snapshot_path:
            return
        with self._lock:
            try:
                os.makedirs(os.path.dirname(self.snapshot_path), exist_ok=True)
                data: Dict[str, Any] = {}
                if os.path.exists(self.snapshot_path):
                    with open(self.snapshot_path, "r", encoding="utf-8") as fh:
                        loaded = json.load(fh)
                        if isinstance(loaded, dict):
                            data = loaded
                data[namespace] = payload
                tmp_path = self.snapshot_path + ".tmp"
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp_path, self.snapshot_path)
            except Exception as exc:
                logger.warning("Failed to save public snapshot (%s): %s", namespace, exc)

    def load_public_snapshot(self, namespace: str) -> Optional[Any]:
        if not self.snapshot_path or not os.path.exists(self.snapshot_path):
            return None
        with self._lock:
            try:
                with open(self.snapshot_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and namespace in data:
                    return copy.deepcopy(data[namespace])
            except Exception as exc:
                logger.warning("Failed to load public snapshot (%s): %s", namespace, exc)
            return None
