"""Cross-platform user data and default media directory resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def platform_name() -> str:
    if sys.platform == "darwin":
        return "macos"
    if os.name == "nt":
        return "windows"
    return "linux"


def cutdesk_data_dir(override: str | Path | None = None) -> Path:
    """Preferences, sound annotations, Eagle config, cleanup history.

    On macOS, seamlessly continues reading ~/Library/Application Support/CutDeskPreview
    so existing sound favorites/overrides/cleanup receipts migrate with zero data loss.
    """
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CutDeskPreview"
    if os.name == "nt":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "CutVault"
    return Path.home() / ".config" / "cutvault"


def medialink_data_dir(override: str | Path | None = None) -> Path:
    """SQLite download/NCM history and settings.

    On macOS, seamlessly shares ~/Library/Application Support/MediaLink Lab.
    """
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MediaLink Lab"
    if os.name == "nt":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "CutVault" / "medialink"
    return Path.home() / ".config" / "cutvault" / "medialink"


def default_download_dir() -> Path:
    return Path.home() / "Downloads" / "CutVault Media"
