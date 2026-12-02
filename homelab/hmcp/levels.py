"""Tool levels (same idea as the PC MCP, docs/PC_MCP.md): read / action / risky.

- read, action: registered on /mcp (token HOMELAB_MCP_TOKEN); Agent Studio may run them without asking.
- risky: registered ONLY on /admin/mcp (own token HOMELAB_MCP_ADMIN_TOKEN); Agent Studio requires approval for
  every call of that server. A leaked /mcp token therefore cannot restart or create anything.
Every call is appended to /data/calls.jsonl (tool, level, arguments, status, duration).
"""
import functools
import inspect
import json
import logging
import time
from logging.handlers import RotatingFileHandler
from typing import Any, Callable, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from . import config

Level = Literal["read", "action", "risky"]
config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
_calls = logging.getLogger("hmcp.calls")
_calls.propagate = False
_h = RotatingFileHandler(config.LOG_FILE, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
_h.setFormatter(logging.Formatter("%(message)s"))
_calls.addHandler(_h)
_calls.setLevel(logging.INFO)


def _log(tool: str, level: str, args: dict, status: str, ms: int, detail: str | None = None) -> None:
    safe = {k: (v if len(str(v)) < 300 else str(v)[:300] + "…") for k, v in args.items()}
    _calls.info(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tool": tool, "level": level, "args": safe,
                            "status": status, "duration_ms": ms, "detail": detail}, ensure_ascii=False, default=str))


def tool(server: MCPServer, level: Level, title: str, description: str) -> Callable:
    annotations = {
        "read": ToolAnnotations(title=title, read_only_hint=True, open_world_hint=False),
        "action": ToolAnnotations(title=title, read_only_hint=False, destructive_hint=False, open_world_hint=False),
        "risky": ToolAnnotations(title=title, read_only_hint=False, destructive_hint=True, open_world_hint=False),
    }[level]

    def decorator(fn: Callable) -> Callable:
        name, sig = fn.__name__, inspect.signature(fn)

        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = dict(sig.bind_partial(*args, **kwargs).arguments)
            t0 = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
            except Exception as e:
                _log(name, level, bound, "error", round((time.perf_counter() - t0) * 1000), str(e)[:500])
                raise
            _log(name, level, bound, "ok", round((time.perf_counter() - t0) * 1000))
            return result

        server.add_tool(wrapper, name=name, title=title, description=description, annotations=annotations,
                        meta={"jarvis/level": level})
        return fn

    return decorator
