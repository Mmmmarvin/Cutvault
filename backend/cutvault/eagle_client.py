"""Cross-platform Eagle 4.0 Local API client (http://127.0.0.1:41595)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

EAGLE_BASE = "http://127.0.0.1:41595"


def parse_tags(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        items = raw
    else:
        import re
        items = re.split(r"[,，、;\n]+", raw or "")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        s = str(item).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


class EagleClient:
    def __init__(self, timeout: float = 2.8):
        self.timeout = timeout

    def _url(self, path: str, token: str = "") -> str:
        t = (token or "").strip()
        if t:
            return f"{EAGLE_BASE}{path}?{urlencode({'token': t})}"
        return f"{EAGLE_BASE}{path}"

    @staticmethod
    def is_installed() -> bool:
        if sys.platform == "darwin":
            return Path("/Applications/Eagle.app").exists()
        if os.name == "nt":
            candidates = [
                Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Eagle" / "Eagle.exe",
                Path(os.environ.get("PROGRAMFILES", "")) / "Eagle" / "Eagle.exe",
                Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Eagle" / "Eagle.exe",
            ]
            return any(p.exists() for p in candidates)
        return False

    @staticmethod
    def launch() -> bool:
        try:
            if sys.platform == "darwin":
                app = Path("/Applications/Eagle.app")
                if app.exists():
                    subprocess.Popen(["open", "-g", str(app)])
                    return True
            elif os.name == "nt":
                candidates = [
                    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Eagle" / "Eagle.exe",
                    Path(os.environ.get("PROGRAMFILES", "")) / "Eagle" / "Eagle.exe",
                ]
                for exe in candidates:
                    if exe.exists():
                        subprocess.Popen([str(exe)], creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
                        return True
        except OSError:
            return False
        return False

    def status(self, token: str = "") -> dict[str, Any]:
        installed = self.is_installed()
        try:
            res = requests.get(self._url("/api/application/info", token), timeout=self.timeout)
            body = res.json()
            if res.status_code != 200 or body.get("status") != "success":
                return {
                    "connected": False,
                    "installed": installed,
                    "version": "",
                    "libraryName": "",
                    "folders": [],
                    "error": "Eagle 接口返回异常，如已开启访问令牌请填写 API Token。",
                }
            info = body.get("data") or {}
            version = str(info.get("version") or "")
            lib_name = self._library_name(token)
            folders = self._folders(token)
            return {
                "connected": True,
                "installed": installed,
                "version": version,
                "libraryName": lib_name,
                "folders": folders,
                "error": "",
            }
        except requests.RequestException:
            return {
                "connected": False,
                "installed": installed,
                "version": "",
                "libraryName": "",
                "folders": [],
                "error": "未连接到正版 Eagle（localhost:41595），请先启动 Eagle。",
            }

    def _library_name(self, token: str) -> str:
        try:
            res = requests.get(self._url("/api/library/info", token), timeout=self.timeout)
            data = (res.json().get("data") or {})
            return str((data.get("library") or {}).get("name") or "")
        except Exception:
            return ""

    def _folders(self, token: str) -> list[dict[str, str]]:
        try:
            res = requests.get(self._url("/api/folder/list", token), timeout=self.timeout)
            raw = res.json().get("data") or []
            flat: list[dict[str, str]] = []

            def walk(nodes: list[dict[str, Any]], prefix: str) -> None:
                for node in nodes:
                    fid = str(node.get("id") or "")
                    name = str(node.get("name") or "")
                    if not fid or not name:
                        continue
                    label = f"{prefix} / {name}" if prefix else name
                    flat.append({"id": fid, "name": name, "pathLabel": label})
                    children = node.get("children") or []
                    if isinstance(children, list) and children:
                        walk(children, label)

            walk(raw, "")
            return flat
        except Exception:
            return []

    def create_folder(self, folder_name: str, parent_id: str = "", token: str = "") -> dict[str, str]:
        name = (folder_name or "").strip()
        if not name:
            raise ValueError("文件夹名称不能为空")
        payload: dict[str, Any] = {"folderName": name}
        if parent_id:
            payload["parent"] = parent_id
        try:
            res = requests.post(self._url("/api/folder/create", token), json=payload, timeout=5.0)
            body = res.json()
        except requests.RequestException as exc:
            raise RuntimeError("未检测到正在运行的 Eagle，请先启动 Eagle。") from exc
        if res.status_code != 200 or body.get("status") != "success":
            raise RuntimeError(str(body.get("message") or "创建 Eagle 文件夹失败"))
        data = body.get("data") or {}
        fid = str(data.get("id") or "")
        cname = str(data.get("name") or name)
        return {"id": fid, "name": cname, "pathLabel": cname}

    def add_from_path(
        self,
        file_path: str,
        name: str = "",
        website: str = "",
        tags: list[str] | None = None,
        folder_id: str = "",
        annotation: str = "",
        token: str = "",
    ) -> dict[str, Any]:
        resolved = Path(file_path).expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"本地文件不存在：{resolved}")

        item_name = (name or "").strip() or resolved.stem
        payload: dict[str, Any] = {
            "path": str(resolved),
            "name": item_name,
        }
        clean_tags = parse_tags(tags or [])
        if clean_tags:
            payload["tags"] = clean_tags
        if folder_id:
            payload["folderId"] = folder_id
        if website and website.startswith(("http://", "https://")):
            payload["website"] = website
        if annotation:
            payload["annotation"] = annotation

        try:
            res = requests.post(self._url("/api/item/addFromPath", token), json=payload, timeout=12.0)
            body = res.json()
        except requests.RequestException as exc:
            raise ConnectionError("未检测到正在运行的 Eagle（localhost:41595），请先启动 Eagle。") from exc
        if res.status_code != 200 or body.get("status") != "success":
            raise RuntimeError(str(body.get("message") or "Eagle 导入失败"))
        return body
