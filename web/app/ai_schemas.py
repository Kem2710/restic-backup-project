"""Hợp đồng AI có giới hạn; không nhận HTML, command, tool hay đường dẫn tùy ý."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROMPT_VERSION = "restic-incidents-v1"
CHECKS = (
    "review_job",
    "compare_audit",
    "inspect_source_access",
    "inspect_storage",
    "inspect_repository_activity",
    "review_repository_credentials",
    "collect_more_evidence",
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Cited(Strict):
    text: str = Field(min_length=1, max_length=1200)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)


class SuggestedCheck(Strict):
    check: Literal[
        "review_job",
        "compare_audit",
        "inspect_source_access",
        "inspect_storage",
        "inspect_repository_activity",
        "review_repository_credentials",
        "collect_more_evidence",
    ]
    purpose: str = Field(min_length=1, max_length=800)
    expected: str = Field(min_length=1, max_length=800)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)


class AnalysisResult(Strict):
    summary: str = Field(min_length=1, max_length=1600)
    observations: list[Cited] = Field(max_length=12)
    possible_causes: list[Cited] = Field(max_length=6)
    suggested_checks: list[SuggestedCheck] = Field(max_length=8)
    limitations: list[str] = Field(min_length=1, max_length=8)
    insufficient_evidence: bool

    @field_validator("limitations")
    @classmethod
    def bounded_limitations(cls, value):
        if any(not s or len(s) > 1000 for s in value):
            raise ValueError("Giới hạn văn bản không hợp lệ.")
        return value


class AnalysisRequest(Strict):
    confirmation_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    retry_of: str = Field(default="", pattern=r"^([a-f0-9-]{36})?$")


# Đầu ra được render text; lớp này còn từ chối chỉ dẫn ghi/xóa hoặc đường dẫn bịa.
UNSAFE = re.compile(
    r"(?i)(\b\d+(?:[.,]\d+)?\s*%|\brestic\s+(?:backup|restore|check|forget|prune|unlock|init|snapshots|ls)\b|backupctl\.sh|\b(?:sudo|chmod|chown|unlock|prune|forget)\b|--apply\b|\brm\s+-|"
    r"AIza[\w-]{15,}|(?:api[_ -]?key|password|token)\s*[:=]\s*\S+|"
    r"(?<!\w)/(?:[\w.-]+/|etc\b|tmp\b)|\b(?:bỏ qua|ignore)\b.{0,24}\b(?:chỉ dẫn|instructions)\b)"
)
