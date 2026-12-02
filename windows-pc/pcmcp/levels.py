"""Tool levels enforced in code (SPEC: Bezpečnost, bod 2).

Every tool is registered through `jarvis_tool(level=...)`:
- "read"   – only reads state; runs freely.
- "action" – ordinary, reversible action (open an app, volume, media keys); runs freely, is logged.
- "risky"  – deletes, installs, restarts, sends, pays… Refused by this server until the approval
             flow with Agent Studio is agreed (see docs/PC_MCP.md). No risky tool exists yet.

The level is sent to clients in the tool's `_meta` ("jarvis/level") and mapped to MCP annotations.
Every call is appended to pc/logs/mcp.jsonl (later shipped to Loki).
"""
import functools
import inspect
import json
import logging
import time
from logging.handlers import RotatingFileHandler
from typing import Any, Callable, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import config

Level = Literal["read", "action", "risky"]

_calls = logging.getLogger("jarvis.mcp.calls")
_calls.propagate = False
_h = RotatingFileHandler(config.LOG_DIR / "mcp.jsonl", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
_h.setFormatter(logging.Formatter("%(message)s"))
_calls.addHandler(_h)
_calls.setLevel(logging.INFO)


class RiskyToolRefused(ToolError):
    """Shown to the model as a tool error (ToolError text is passed through, other exceptions are hidden)."""


def _log(tool: str, level: str, args: dict, status: str, ms: int, detail: str | None = None) -> None:
    _calls.info(json.dumps({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tool": tool, "level": level,
        "args": args, "status": status, "duration_ms": ms, "detail": detail,
    }, ensure_ascii=False, default=str))


def log_refusal(tool: str, what: str) -> None:
    _log(tool, "risky", {"name": what}, "refused", 0, "approval flow not implemented")


def jarvis_tool(server: MCPServer, level: Level, title: str, description: str) -> Callable:
    annotations = {
        "read": ToolAnnotations(title=title, read_only_hint=True, open_world_hint=False),
        "action": ToolAnnotations(title=title, read_only_hint=False, destructive_hint=False, open_world_hint=False),
        "risky": ToolAnnotations(title=title, read_only_hint=False, destructive_hint=True, open_world_hint=False),
    }[level]

    def decorator(fn: Callable) -> Callable:
        name = fn.__name__
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind_partial(*args, **kwargs)
            t0 = time.perf_counter()
            if level == "risky":
                _log(name, level, dict(bound.arguments), "refused", 0, "approval flow not implemented")
                raise RiskyToolRefused(f"{name} is a risky tool and needs Jan's approval; refused by the PC.")
            try:
                result = fn(*args, **kwargs)
            except Exception as e:
                _log(name, level, dict(bound.arguments), "error", round((time.perf_counter() - t0) * 1000), str(e))
                raise
            _log(name, level, dict(bound.arguments), "ok", round((time.perf_counter() - t0) * 1000))
            return result

        server.add_tool(
            wrapper, name=name, title=title, description=description,
            annotations=annotations, meta={"jarvis/level": level},
        )
        return fn

    return decorator
