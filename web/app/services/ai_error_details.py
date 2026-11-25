"""Chỉ lấy mã đóng và đường dẫn trường cấu hình đã biết từ lỗi GenerateContent."""

import re

from ..ai_schemas import AnalysisResult
from .ai_provider_schema import provider_result_schema

REASONS = frozenset(
    {
        "INVALID_ARGUMENT",
        "FAILED_PRECONDITION",
        "PERMISSION_DENIED",
        "UNAUTHENTICATED",
        "RESOURCE_EXHAUSTED",
        "NOT_FOUND",
        "UNAVAILABLE",
        "DEADLINE_EXCEEDED",
        "INTERNAL",
        "API_KEY_INVALID",
        "API_KEY_EXPIRED",
        "API_KEY_SERVICE_BLOCKED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "API_KEY_IP_ADDRESS_BLOCKED",
        "SERVICE_DISABLED",
        "BILLING_DISABLED",
        "CONSUMER_INVALID",
        "FREE_TIER_VERIFICATION_REQUIRED",
        "UNKNOWN",
        "NOT_PROVIDED",
    }
)
ALIASES = {
    "generationConfig": "generation_config",
    "responseJsonSchema": "response_json_schema",
    "responseSchema": "response_schema",
    "responseMimeType": "response_mime_type",
    "maxOutputTokens": "max_output_tokens",
    "systemInstruction": "system_instruction",
    "toolConfig": "tool_config",
    "functionCallingConfig": "function_calling_config",
    "thinkingConfig": "thinking_config",
    "thinkingLevel": "thinking_level",
}


def field_allowlist():
    paths = {
        "model",
        "contents",
        "system_instruction",
        "tools",
        "tool_config",
        "tool_config.function_calling_config",
        "generation_config",
        "generation_config.max_output_tokens",
        "generation_config.response_mime_type",
        "generation_config.thinking_config",
        "generation_config.thinking_config.thinking_level",
    }

    def walk(node, prefix):
        paths.add(prefix)
        if not isinstance(node, dict):
            return
        for key, value in node.items():
            current = prefix + "." + key
            paths.add(current)
            if isinstance(value, dict):
                walk(value, current)
            elif isinstance(value, list):
                paths.add(current + "[]")

    for root in ("response_json_schema", "response_schema"):
        for schema in (AnalysisResult.model_json_schema(), provider_result_schema()):
            walk(schema, "generation_config." + root)
    return frozenset(paths)


FIELDS = field_allowlist()
REJECTION_CATEGORIES = frozenset(
    {"unknown_field", "unsupported_schema", "schema_complexity", "invalid_argument_unclassified"}
)
CATEGORY_SOURCES = frozenset({"message", "field_description", "none"})


def rejection_category(error):
    """Phân loại lời báo lỗi thành mã đóng; không trả lại bất kỳ đoạn text nào."""
    details = error.details if isinstance(error.details, dict) else {}
    details = details.get("error", details)
    details = details if isinstance(details, dict) else {}
    candidates = [(details.get("message"), "message")]
    entries = details.get("details", [])
    for entry in entries[:16] if isinstance(entries, list) else []:
        if (
            not isinstance(entry, dict)
            or entry.get("@type") != "type.googleapis.com/google.rpc.BadRequest"
        ):
            continue
        violations = entry.get("fieldViolations", [])
        for item in violations[:8] if isinstance(violations, list) else []:
            if isinstance(item, dict):
                candidates.append((item.get("description"), "field_description"))
    rules = (
        ("unknown_field", r"\b(?:unknown (?:name|field)|unrecognized field|cannot find field)\b"),
        (
            "schema_complexity",
            r"\b(?:too many (?:states|schema states)|(?:schema|grammar|constraint)[\s\S]{0,100}"
            r"(?:too complex|too large|too deeply nested|complexity limit|"
            r"state (?:limit|space)))\b",
        ),
        (
            "unsupported_schema",
            r"\b(?:(?:unsupported|not supported)[\s\S]{0,100}(?:schema|keyword)|"
            r"(?:schema|keyword)[\s\S]{0,100}(?:unsupported|not supported))\b",
        ),
    )
    for value, source in candidates:
        if not isinstance(value, str):
            continue
        for category, pattern in rules:
            if re.search(pattern, value[:4096], flags=re.IGNORECASE):
                return category, source
    return "invalid_argument_unclassified", "none"


def safe_field(value):
    if not isinstance(value, str) or len(value) > 384:
        return "UNKNOWN"
    # Chỉ chuẩn hóa cú pháp field path; tuyệt đối không lấy field từ message/description.
    value = re.sub(r"\[['\"]([A-Za-z_$][A-Za-z0-9_$]*)['\"]\]", r".\1", value)
    value = re.sub(r"\[([A-Za-z_$][A-Za-z0-9_$]*)\]", r".\1", value)
    value = re.sub(r"\[[0-9]{1,3}\]", "[]", value)
    value = ".".join(ALIASES.get(part, part) for part in value.split("."))
    return value if value in FIELDS else "UNKNOWN"


def filtered_error(error):
    details = error.details if isinstance(error.details, dict) else {}
    details = details.get("error", details)
    if not isinstance(details, dict):
        details = {}
    status = details.get("status")
    reason = status if isinstance(status, str) and status in REASONS else "UNKNOWN"
    if status is None:
        reason = "NOT_PROVIDED"
    fields = []
    entries = details.get("details", [])
    for entry in entries[:16] if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        if entry.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo":
            candidate = entry.get("reason")
            reason = candidate if isinstance(candidate, str) and candidate in REASONS else "UNKNOWN"
        if entry.get("@type") != "type.googleapis.com/google.rpc.BadRequest":
            continue
        violations = entry.get("fieldViolations", [])
        for violation in violations[:8] if isinstance(violations, list) else []:
            if isinstance(violation, dict):
                field = safe_field(violation.get("field"))
                if field not in fields and len(fields) < 8:
                    fields.append(field)
    return reason, fields
