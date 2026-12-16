"""Native Windows CF_HDROP clipboard support for copying real file objects.

On Windows, copying files so Ctrl+V works in File Explorer, Premiere Pro,
JianyingPro (剪映专业版), WeChat, and Eagle requires setting Win32 CF_HDROP
(DROPFILES struct + UTF-16LE double-null-terminated file paths), not plain text.
"""

from __future__ import annotations

import os
import struct
import time
from pathlib import Path

CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040
DROPEFFECT_COPY = 1


def build_dropfiles_payload(paths: list[str]) -> bytes:
    """Build a Win32 DROPFILES (Unicode / fWide=1) binary buffer for CF_HDROP."""
    normalized: list[str] = []
    for raw in paths:
        if not raw:
            continue
        p = str(raw).replace("/", "\\") if os.name == "nt" else str(raw)
        normalized.append(p)
    if not normalized:
        raise ValueError("没有可复制的文件路径")
    # typedef struct _DROPFILES { DWORD pFiles; POINT pt; BOOL fNC; BOOL fWide; } (20 bytes)
    header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
    body = ("\x00".join(normalized) + "\x00\x00").encode("utf-16-le")
    return header + body


def copy_files_to_windows_clipboard(paths: list[str]) -> tuple[bool, str]:
    """Place real file objects onto the Windows clipboard via Win32 CF_HDROP."""
    if os.name != "nt":
        return False, "仅 Windows 支持 CF_HDROP 剪贴板写入"

    existing: list[str] = []
    for raw in paths:
        try:
            p = Path(raw).resolve()
            if p.exists():
                existing.append(str(p))
        except OSError:
            continue
    if not existing:
        return False, "目标文件不存在，可能已被移动或删除"

    payload = build_dropfiles_payload(existing)
    drop_effect = struct.pack("<I", DROPEFFECT_COPY)

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT

    def alloc_hglobal(data: bytes):
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
        if not hmem:
            return None
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            return None
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        return hmem

    h_drop = alloc_hglobal(payload)
    if not h_drop:
        return False, "系统内存分配失败（CF_HDROP）"

    h_effect = alloc_hglobal(drop_effect)

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.025)

    if not opened:
        kernel32.GlobalFree(h_drop)
        if h_effect:
            kernel32.GlobalFree(h_effect)
        return False, "剪贴板暂时被其他程序占用，请稍后重试"

    drop_transferred = False
    effect_transferred = False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_HDROP, h_drop):
            err = ctypes.get_last_error()
            return False, f"写入 Windows 文件剪贴板失败（错误码 {err}）"
        drop_transferred = True

        if h_effect:
            cf_effect = user32.RegisterClipboardFormatW("Preferred DropEffect")
            if cf_effect and user32.SetClipboardData(cf_effect, h_effect):
                effect_transferred = True
        return True, ""
    finally:
        user32.CloseClipboard()
        if not drop_transferred:
            kernel32.GlobalFree(h_drop)
        if h_effect and not effect_transferred:
            kernel32.GlobalFree(h_effect)
