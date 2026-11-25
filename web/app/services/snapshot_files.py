"""Nội dung chỉ lấy từ Bash ls/Restic, không đọc filesystem nguồn."""

import json
import re
from pathlib import PurePosixPath

from fastapi import HTTPException

from ..schemas import Snapshot
from .jobs import HEX, configuration
from .restore_policy import child_of, snapshot_path


class SnapshotLimit(ValueError):
    pass


REFERENCE = re.compile(r"^(latest|[a-fA-F0-9]{8,64})$")


def parse_listing(stdout, maximum):
    snapshot = None
    nodes = {}
    for line in stdout.splitlines():
        if not line.strip():
            continue
        value = json.loads(line)
        if value.get("struct_type") == "snapshot":
            if snapshot is not None:
                raise ValueError("Nhiều snapshot trong đầu ra.")
            snapshot = Snapshot.model_validate(value)
            if not HEX.fullmatch(snapshot.id):
                raise ValueError("Snapshot ID không đầy đủ.")
        elif value.get("struct_type") == "node":
            path = snapshot_path(value["path"])
            kind = value.get("type")
            if not isinstance(kind, str) or len(kind) > 32 or path in nodes:
                raise ValueError("Node không hợp lệ.")
            size = value.get("size")
            if size is not None and (type(size) is not int or size < 0):
                raise ValueError("Kích thước không hợp lệ.")
            nodes[path] = {
                "path": path,
                "name": PurePosixPath(path).name or "/",
                "type": kind,
                "size": size,
            }
            if len(nodes) > maximum:
                raise SnapshotLimit("Vượt giới hạn số node snapshot.")
        else:
            raise ValueError("Đầu ra không đúng loại bản ghi.")
    if snapshot is None:
        raise ValueError("Thiếu định danh snapshot.")
    return snapshot, nodes


async def tree(settings, adapter, reference):
    if not REFERENCE.fullmatch(reference):
        raise HTTPException(422, "Snapshot cần latest hoặc ID/prefix hexadecimal 8–64 ký tự.")
    try:
        before = configuration(settings)
    except (ValueError, OSError, TypeError):
        raise HTTPException(
            409, {"code": "configuration_unavailable", "message": "Chưa đọc được cấu hình."}
        ) from None
    result = await adapter.files(reference)
    if result.error:
        code = (
            "snapshot_not_found_or_ambiguous"
            if result.exit_code == 65 and "Snapshot ID not found or ambiguous" in result.stderr
            else result.error
        )
        status = (
            404
            if code == "snapshot_not_found_or_ambiguous"
            else 504
            if result.error == "timeout"
            else 502
        )
        raise HTTPException(
            status,
            {
                "code": code,
                "cli_exit_code": result.exit_code,
                "message": (
                    "Cây snapshot vượt giới hạn đầu ra hoặc số mục của adapter; "
                    "không trả dữ liệu bị cắt."
                    if code == "output_limit"
                    else "Không đọc được cây snapshot; không coi lỗi là thư mục rỗng."
                ),
            },
        )
    try:
        after = configuration(settings)
    except (ValueError, OSError, TypeError):
        raise HTTPException(409, "Cấu hình thay đổi trong khi đọc snapshot.") from None
    if after["fingerprint"] != before["fingerprint"]:
        raise HTTPException(409, "Cấu hình thay đổi trong khi đọc snapshot.")
    snapshot, nodes = result.data
    return snapshot, nodes, before


def directory_page(snapshot, nodes, scope, path, offset, limit, settings):
    try:
        snapshot_path(path)
    except ValueError:
        raise HTTPException(422, "Đường dẫn snapshot không hợp lệ.") from None
    if path != "/" and (path not in nodes or nodes[path]["type"] != "dir"):
        raise HTTPException(
            404,
            {"code": "directory_not_found", "message": "Không tìm thấy thư mục trong snapshot."},
        )
    children = sorted(
        (node for node in nodes.values() if child_of(node["path"], path) and node["path"] != path),
        key=lambda item: (item["type"] != "dir", item["name"]),
    )
    return {
        "snapshot": snapshot.model_dump(),
        "path": path,
        "parent": str(PurePosixPath(path).parent) if path != "/" else None,
        "items": children[offset : offset + limit],
        "total": len(children),
        "offset": offset,
        "limit": limit,
        "has_more": offset + limit < len(children),
        "fingerprint": scope["fingerprint"],
        "limits": {
            "scope": "adapter-full-tree",
            "output_bytes": settings.cli_output_limit_bytes,
            "max_nodes": settings.snapshot_max_nodes,
        },
    }
