# blender_mcp_bridge/config.py

import json
import os

from dotenv import load_dotenv

load_dotenv()


def _get_int_env(*names: str, default: int) -> int:
    """Read the first set int env var, or the default.

    A non-integer value used to crash at import time with a bare
    ``ValueError: invalid literal for int()`` traceback; now it names the
    variable and the offending value. Still fails fast — a bad port must
    never silently fall back to a default the operator did not choose.
    """
    for name in names:
        raw = os.getenv(name)
        if raw is None or raw == "":
            continue
        try:
            return int(raw)
        except ValueError:
            raise ValueError(f"{name} must be an integer, got {raw!r}") from None
    return default


class Config:
    def __init__(self):
        # 1. MCP Bridge Server (Python Gateway)
        # CDT fork: loopback-first default (was 0.0.0.0 upstream). Bind a wider
        # interface only behind an authenticated edge, with BLENDER_MCP_TOKEN set.
        # Naming: MCP_BRIDGE_HOST (Strict) -> BRIDGE_HOST (Previous) -> 127.0.0.1 (Default)
        self.bridge_host = os.getenv("MCP_BRIDGE_HOST") or os.getenv("BRIDGE_HOST") or "127.0.0.1"

        # Naming: MCP_BRIDGE_PORT (Strict) -> BRIDGE_PORT (Previous) -> 8008 (Default)
        self.bridge_port = _get_int_env("MCP_BRIDGE_PORT", "BRIDGE_PORT", default=8008)

        # CDT fork: fail-closed Bearer token for /mcp (see auth.py). Unset +
        # no MCP_ALLOW_UNAUTHENTICATED=1 means the server refuses to serve.
        self.mcp_token = os.getenv("BLENDER_MCP_TOKEN", "").strip()

        # CDT fork: path allow-roots (os.pathsep-separated). File arguments
        # outside these roots are rejected before reaching Blender.
        self.allow_roots = [
            root
            for root in (
                os.getenv("BLENDER_ALLOW_ROOTS", "") or os.getenv("BLENDER_ASSETS_DIR", "") or ""
            ).split(os.pathsep)
            if root.strip()
        ]

        roots_json = os.getenv("BLENDER_ALLOW_ROOTS_JSON")
        if roots_json:
            roots = json.loads(roots_json)
            if not isinstance(roots, list) or not all(isinstance(root, str) for root in roots):
                raise ValueError("BLENDER_ALLOW_ROOTS_JSON must be an array of strings")
            self.allow_roots = roots
        self.runtime_mode = os.getenv("BLENDER_RUNTIME_MODE", "local")
        # Explicit opt-in: allow the MCP control plane to remain discoverable
        # when the workstation runtime is not attached. Never authorize native
        # dispatch without an independently verified generation and token.
        self.runtime_on_demand = os.getenv("BLENDER_RUNTIME_ON_DEMAND") == "1"
        self.runtime_url = os.getenv("BLENDER_RUNTIME_URL", "")
        self.runtime_generation = os.getenv("BLENDER_RUNTIME_GENERATION", "").strip()
        self.runtime_platform = os.getenv("BLENDER_RUNTIME_PLATFORM", "")
        self.runtime_token_fd = os.getenv("BLENDER_RUNTIME_TOKEN_FD", "")
        self.mcp_transport = "http"

        # 2. Blender MCP Addon (Inside Blender)
        # Naming: BLENDER_ADDON_HOST (Strict) -> BLENDER_MCP_HOST (Previous) -> 127.0.0.1 (Default)
        self.addon_host = (
            os.getenv("BLENDER_ADDON_HOST") or os.getenv("BLENDER_MCP_HOST") or "127.0.0.1"
        )

        # Naming: BLENDER_ADDON_PORT (Strict) -> BLENDER_MCP_PORT (Previous) -> 8888 (Default)
        self.addon_port = _get_int_env("BLENDER_ADDON_PORT", "BLENDER_MCP_PORT", default=8888)

        # 3. Assets
        self.assets_dir = os.getenv("BLENDER_ASSETS_DIR")

    @property
    def bridge_url(self):
        """URL used by clients (n8n, Session Editor, Playback) to connect to the Bridge"""
        host = "localhost" if self.bridge_host == "0.0.0.0" else self.bridge_host
        return f"http://{host}:{self.bridge_port}"


settings = Config()
