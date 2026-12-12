"""Logger shim.

Inside KiraAI the plugin logs through the host logger so console, file and WebUI
output stay consistent. When the core modules are imported standalone (tests,
tooling) a stdlib logger is used instead.
"""

from __future__ import annotations

try:  # pragma: no cover - depends on the host import environment
    from core.plugin import logger
except Exception:  # noqa: BLE001  # pragma: no cover
    import logging

    logger = logging.getLogger("kira_plugin_worldbook")
