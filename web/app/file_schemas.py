"""Phản hồi duyệt cây đã giới hạn và phân trang tại adapter."""

from typing import Literal

from pydantic import Field

from .job_schemas import StrictOutput
from .schemas import Snapshot


class FileNode(StrictOutput):
    path: str
    name: str
    type: str
    size: int | None


class FileLimits(StrictOutput):
    scope: Literal["adapter-full-tree"]
    output_bytes: int
    max_nodes: int


class FileSnapshot(Snapshot):
    id: str = Field(pattern=r"^[a-f0-9]{64}$")


class FilePage(StrictOutput):
    snapshot: FileSnapshot
    path: str
    parent: str | None
    items: list[FileNode]
    total: int
    offset: int
    limit: int
    has_more: bool
    fingerprint: str
    limits: FileLimits
