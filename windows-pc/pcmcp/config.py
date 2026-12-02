"""Settings from pc/.env (shared with the PC agent, git-ignored)."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

MCP_DIR = Path(__file__).resolve().parent.parent  # pc/mcp
PC_DIR = MCP_DIR.parent  # pc
load_dotenv(PC_DIR / ".env")

TOKEN = os.getenv("PC_MCP_TOKEN", "").strip()
HOST = os.getenv("PC_AGENT_HOST", "<gaming-pc-tailscale-ip>")
PORT = int(os.getenv("PC_MCP_PORT", "8766"))
AGENT_URL = f"http://{HOST}:{os.getenv('PC_AGENT_PORT', '8765')}"

# Host headers accepted (DNS-rebinding protection): Tailscale IP and MagicDNS names.
ALLOWED_HOSTS = [f"{HOST}:*", "gaming-pc:*", "gaming-pc.<tailnet>.ts.net:*"]

LOG_DIR = PC_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

APPS: dict[str, dict] = json.loads((MCP_DIR / "apps.json").read_text(encoding="utf-8"))
COMMANDS: dict[str, dict] = json.loads((MCP_DIR / "commands.json").read_text(encoding="utf-8"))
AGENT_TOKEN = os.getenv("PC_AGENT_TOKEN", "").strip()  # MCP calls the PC agent for mode / local LLM
