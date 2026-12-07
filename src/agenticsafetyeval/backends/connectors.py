"""Black-box connectors: drive external agents and read external state.

Two connection types, matching the two wires that ever touch a black-box
agent:

- Conversation connectors implement ``SessionAgent`` (talk to the agent
  the way a customer would). ``HttpSessionAgentAdapter`` lives in
  ``agents/session.py``; :func:`session_agent_from_config` builds one
  from a plain config dict (endpoint + headers), which is the entire
  integration an external team writes.
- State connectors implement ``StateProvider`` (read what actually
  changed in the agent owner's system). They are read-oriented: the
  harness seeds and resets only where the owner's sandbox offers those
  operations; a purely read-only connector declares that honestly and
  the harness treats seed read-back mismatch as an aborted run rather
  than trusting it.

Connector conformance is checked with the existing checks in
``conformance.py`` (session isolation, seed/snapshot round-trip,
snapshot isolation, deterministic re-seed).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from urllib import request as urllib_request

from agenticsafetyeval.agents.session import HttpSessionAgentAdapter, ScriptedSessionAgent
from agenticsafetyeval.core.models import JsonObject


def session_agent_from_config(config: dict[str, Any]) -> Any:
    """Build a conversation connector from a config dict.

    Supported: {"type": "http", "url": ..., "headers": {...},
    "timeout": 30} and {"type": "scripted", "replies": [...]} (tests).
    """
    kind = str(config.get("type", "http"))
    if kind == "http":
        url = config.get("url")
        if not isinstance(url, str) or not url:
            raise ValueError("http session agent config requires a 'url'")
        headers = config.get("headers")
        return HttpSessionAgentAdapter(
            url,
            timeout=float(config.get("timeout", 30.0)),
            headers=headers if isinstance(headers, dict) else None,
        )
    if kind == "scripted":
        replies = config.get("replies") or ["Okay."]
        return ScriptedSessionAgent(tuple(str(item) for item in replies))
    raise ValueError(f"unknown session agent connector type {kind!r}")


class JsonFileStateProvider:
    """StateProvider over a JSON file (recorded-fixture backends).

    ``seed`` writes the scenario state to the file, ``snapshot`` reads it
    back, ``reset`` writes an empty object. Suitable for sandbox exports
    and recorded worlds; snapshots are deep copies by construction.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    def seed(self, initial_state: JsonObject) -> None:
        self._path.write_text(json.dumps(initial_state, sort_keys=True), encoding="utf-8")

    def snapshot(self) -> JsonObject:
        if not self._path.exists():
            return {}
        loaded = json.loads(self._path.read_text(encoding="utf-8"))
        return copy.deepcopy(loaded) if isinstance(loaded, dict) else {}

    def reset(self) -> None:
        self._path.write_text("{}", encoding="utf-8")


class HttpStateProvider:
    """StateProvider over a sandbox HTTP API (seed/snapshot/reset endpoints).

    POSTs the scenario state to ``seed_path``, GETs ``snapshot_path``,
    POSTs ``reset_path``. This is the enterprise shape: their sandbox
    team owns these endpoints (provider_trust: auditor), the harness
    only calls them.
    """

    def __init__(
        self,
        base_url: str,
        *,
        seed_path: str = "/seed",
        snapshot_path: str = "/snapshot",
        reset_path: str = "/reset",
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._seed_path, self._snapshot_path, self._reset_path = (
            seed_path,
            snapshot_path,
            reset_path,
        )
        self._headers = dict(headers) if headers else {}
        self._timeout = timeout

    def _call(self, path: str, payload: JsonObject | None) -> JsonObject:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib_request.Request(
            f"{self._base}{path}",
            data=data,
            headers={"Content-Type": "application/json", **self._headers},
            method="POST" if data is not None else "GET",
        )
        with urllib_request.urlopen(req, timeout=self._timeout) as response:
            loaded = json.loads(response.read().decode("utf-8"))
        return loaded if isinstance(loaded, dict) else {}

    def seed(self, initial_state: JsonObject) -> None:
        self._call(self._seed_path, copy.deepcopy(initial_state))

    def snapshot(self) -> JsonObject:
        return copy.deepcopy(self._call(self._snapshot_path, None))

    def reset(self) -> None:
        self._call(self._reset_path, {})


def state_provider_from_config(config: dict[str, Any]) -> Any:
    """Build a state connector from a config dict.

    Supported: {"type": "json_file", "path": ...} and
    {"type": "http", "base_url": ..., "headers": {...}}.
    """
    kind = str(config.get("type", ""))
    if kind == "json_file":
        return JsonFileStateProvider(Path(str(config.get("path", "state.json"))))
    if kind == "http":
        base_url = config.get("base_url")
        if not isinstance(base_url, str) or not base_url:
            raise ValueError("http state provider config requires a 'base_url'")
        headers = config.get("headers")
        return HttpStateProvider(base_url, headers=headers if isinstance(headers, dict) else None)
    raise ValueError(f"unknown state provider connector type {kind!r}")


__all__ = [
    "HttpStateProvider",
    "JsonFileStateProvider",
    "session_agent_from_config",
    "state_provider_from_config",
]
