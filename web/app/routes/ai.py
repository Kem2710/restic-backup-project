"""GET chỉ xem; chỉ POST đã xác nhận mới có thể gọi Gemini."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from ..ai_schemas import PROMPT_VERSION, AnalysisRequest
from ..security import Identity
from ..services import ai_analysis
from ..services.ai_evidence import changed_components, snapshot
from .auth import csrf_identity, require_admin

router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


@router.get("/jobs/{job_id}/ai")
def preview(job_id: str, request: Request, retry_of: str = ""):
    data = ai_analysis.preview(
        request.app.state.database, request.app.state.settings, job_id, retry_of
    )
    data["provider_label"] = request.app.state.ai_provider.label
    return data


@router.post("/jobs/{job_id}/ai")
async def analyze(
    job_id: str,
    payload: AnalysisRequest,
    request: Request,
    identity: Annotated[Identity, Depends(require_admin)],
    _csrf: Annotated[Identity, Depends(csrf_identity)],
    idempotency_key: Annotated[str, Header(min_length=36, max_length=36)],
):
    return await ai_analysis.analyze(
        request.app.state.database,
        request.app.state.settings,
        request.app.state.ai_provider,
        identity.username,
        idempotency_key,
        job_id,
        payload,
    )


@router.get("/ai/analyses/{identifier}")
def saved(identifier: str, request: Request):
    data = ai_analysis.get(request.app.state.database, identifier)
    try:
        current = snapshot(
            request.app.state.database, request.app.state.settings, data["job_id"], data["retry_of"]
        )
        data["evidence_changed"] = current["fingerprint"] != data["fingerprint"]
        data["changed_components"] = changed_components(
            data["request"], current["request"], data["prompt_version"], PROMPT_VERSION
        )
    except HTTPException:
        data["evidence_comparison"] = "unavailable"
    return data
