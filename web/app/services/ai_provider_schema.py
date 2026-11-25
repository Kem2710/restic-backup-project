"""Schema sinh JSON gọn cho Gemini; AnalysisResult vẫn là hợp đồng kiểm tra đầy đủ."""

from ..ai_schemas import AnalysisResult

OMITTED_CONSTRAINTS = frozenset({"minItems", "maxItems", "minLength", "maxLength", "title"})


def provider_result_schema():
    """Bỏ bounds khỏi grammar, giữ gợi ý văn bản và nguyên hình dạng kết quả."""

    def simplify(value):
        if isinstance(value, list):
            return [simplify(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {
            key: simplify(item) for key, item in value.items() if key not in OMITTED_CONSTRAINTS
        }
        hints = []
        for minimum, maximum, label in (
            ("minItems", "maxItems", "Số mục"),
            ("minLength", "maxLength", "Số ký tự"),
        ):
            lower, upper = value.get(minimum), value.get(maximum)
            if lower is not None and upper is not None:
                hints.append(f"{label}: {lower}–{upper}.")
            elif upper is not None:
                hints.append(f"{label}: tối đa {upper}.")
            elif lower is not None:
                hints.append(f"{label}: ít nhất {lower}.")
        if hints:
            result["description"] = " ".join([result.get("description", ""), *hints]).strip()
        return result

    # model_json_schema() sinh dict riêng; không sửa model/schema kiểm tra của backend.
    return simplify(AnalysisResult.model_json_schema())
