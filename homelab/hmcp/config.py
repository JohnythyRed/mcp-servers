"""Settings from the environment (stacks/homelab-mcp/.env, never in Git)."""
import os
from pathlib import Path

E = os.environ.get
TOKEN = E("HOMELAB_MCP_TOKEN", "")              # /mcp: read + reversible actions
ADMIN_TOKEN = E("HOMELAB_MCP_ADMIN_TOKEN", "")  # /admin/mcp: risky tools (Agent Studio approves every call)
CONTROL_URL = E("CONTROL_URL", "http://control-app-1:8000")
CONTROL_READ_TOKEN = E("CONTROL_READ_TOKEN", "")
CONTROL_ACTION_TOKEN = E("CONTROL_ACTION_TOKEN", "")
LOKI_URL = E("LOKI_URL", "http://loki:3100")
LITELLM_URL = E("LITELLM_URL", "http://litellm:4000")
LITELLM_DB = E("LITELLM_DB_DSN", "")            # read-only user grafana_ro
LITELLM_BENCH_KEY = E("LITELLM_BENCH_KEY", "")  # own key: free + gpt-6-luna, small budget
LITELLM_MASTER_KEY = E("LITELLM_MASTER_KEY", "")  # admin only: creating app keys
LITELLM_CONFIG = Path(E("LITELLM_CONFIG", "/litellm/config.yaml"))
BELMONDO_URL = E("BELMONDO_URL", "http://belmondo-app-1:8000")
BELMONDO_TOKEN = E("BELMONDO_API_TOKEN", "")
GIT_DIR = Path(E("GIT_DIR", "/git"))            # read-only .git folders of the repos
LAUNCHER_DIR = Path(E("LAUNCHER_DIR", "/launcher"))
SCAFFOLD_DIR = Path(E("SCAFFOLD_DIR", "/scaffold"))
STACKS_RO = Path(E("STACKS_RO", "/opt/stacks"))  # only scripts/ + a minimal authentik env
LAN_HOSTS = [h for h in E("LAN_HOSTS", "192.0.2.10:homelab,192.0.2.20:herni-pc").split(",") if h]
TS_SERVICES = [s for s in E("TS_SERVICES", "").split(",") if s]
LOG_FILE = Path(E("LOG_FILE", "/data/calls.jsonl"))
PC_AGENT_URL = E("PC_AGENT_URL", "http://<gaming-pc-tailscale-ip>:8765")
PC_MAC = E("PC_MAC", "d8:43:ae:8a:f2:fe")
WOL_TARGETS = [t for t in E("WOL_TARGETS", "192.0.2.255,192.0.2.20").split(",") if t]
