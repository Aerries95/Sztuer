"""Batch calls into the native Sztuer core. Input order is preserved."""
import ctypes
import json
from pathlib import Path

_dll = ctypes.CDLL(str(Path(__file__).resolve().parent / "native/bin/sztuer_core.dll"))
_dll.sztuer_v1.argtypes = [ctypes.c_char_p]
_dll.sztuer_v1.restype = ctypes.c_void_p
_dll.sztuer_free.argtypes = [ctypes.c_void_p]
_dll.sztuer_free.restype = None


def compute(command, *args):
    request = json.dumps([command, args], ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    pointer = _dll.sztuer_v1(request)
    if not pointer:
        raise RuntimeError("Sztuer 计算失败。")
    try:
        error, result = json.loads(ctypes.string_at(pointer))
    finally:
        _dll.sztuer_free(pointer)
    if error:
        raise ValueError(error)
    return result


def file_tree(rows, root=None, mode="state", system_hidden=()):
    indexes = {row["id"]: i for i, row in enumerate(rows)}
    items = []
    for row in rows:
        parent = row["parent"]
        if parent is not None and parent not in indexes and not row["trash"]:
            raise ValueError("缺少上级文件夹，请刷新项目。")
        items.append((indexes.get(parent), row["name"], bool(row["trash"]),
                      bool(row["soft"]), row["id"] in system_hidden))
    return compute("files", str(root) if root else "", mode, items)
