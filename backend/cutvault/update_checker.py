"""GitHub Releases auto-update checker (macOS + Windows).

Queries the public GitHub Releases Latest API silently with a short timeout
and certifi CA bundle (safe inside frozen PyInstaller binaries). Never raises
to break app startup when offline.
"""

from __future__ import annotations

import json
import re
import ssl
import threading
import time
from typing import Any
from urllib.request import Request, urlopen

DEFAULT_REPO = "Mmmmarvin/Cutvault"
CACHE_TTL_SECONDS = 600


def parse_semver(version_str: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(version_str or ""))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer_version(latest: str, current: str) -> bool:
    return parse_semver(latest) > parse_semver(current)


def select_platform_asset(assets: list[dict[str, Any]], platform_name: str) -> tuple[str, str]:
    """Return (download_url, asset_name) matching the user's OS."""
    if not isinstance(assets, list):
        return "", ""
    if platform_name == "windows":
        patterns = (r"setup.*\.exe$", r"\.exe$", r"win.*\.zip$")
    else:
        patterns = (r"arm64\.dmg$", r"\.dmg$", r"mac\.zip$")
    for pat in patterns:
        for asset in assets:
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if url.startswith("https://") and re.search(pat, name, re.I):
                return url, name
    return "", ""


class UpdateChecker:
    def __init__(self, repo: str = DEFAULT_REPO) -> None:
        self.repo = repo
        self._lock = threading.RLock()
        self._cached_at = 0.0
        self._cached_result: dict[str, Any] | None = None

    def check(self, current_version: str, platform_name: str, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if not force and self._cached_result and (time.time() - self._cached_at) < CACHE_TTL_SECONDS:
                return dict(self._cached_result)

        releases_page = f"https://github.com/{self.repo}/releases"
        result: dict[str, Any] = {
            "checked": False,
            "currentVersion": current_version,
            "latestVersion": current_version,
            "hasUpdate": False,
            "releaseName": "",
            "releaseUrl": releases_page,
            "downloadUrl": releases_page,
            "assetName": "",
            "publishedAt": "",
            "notes": "",
            "error": "",
        }
        try:
            ctx = self._ssl_context()
            req = Request(
                f"https://api.github.com/repos/{self.repo}/releases/latest",
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": f"CutVault/{current_version}",
                },
            )
            with urlopen(req, timeout=5, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))

            tag = str(data.get("tag_name") or "").strip()
            latest = tag.lstrip("vV") or current_version
            html_url = str(data.get("html_url") or releases_page)
            dl_url, asset_name = select_platform_asset(data.get("assets") or [], platform_name)

            result.update({
                "checked": True,
                "latestVersion": latest,
                "hasUpdate": is_newer_version(latest, current_version),
                "releaseName": str(data.get("name") or tag or f"v{latest}"),
                "releaseUrl": html_url,
                "downloadUrl": dl_url or html_url,
                "assetName": asset_name,
                "publishedAt": str(data.get("published_at") or ""),
                "notes": str(data.get("body") or "").strip()[:3000],
            })
        except Exception as exc:
            result["error"] = f"无法连接 GitHub 检查更新：{exc}"

        with self._lock:
            if result["checked"]:
                self._cached_at = time.time()
                self._cached_result = dict(result)
        return result

    @staticmethod
    def _ssl_context() -> ssl.SSLContext:
        try:
            import certifi
            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            return ssl.create_default_context()
