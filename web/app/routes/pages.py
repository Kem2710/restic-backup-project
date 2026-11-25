"""HTML chỉ là vỏ giao diện; dữ liệu quản trị luôn đọc qua API đã bảo vệ."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from ..security import COOKIE_NAME

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")
PAGES = {
    "ai-analysis": ("Phân tích sự cố", "Xem trước bằng chứng và phân tích hỗ trợ từ AI."),
    "policy": ("Chính sách", "Quản lý ngưỡng quá hạn, chính sách giữ bản sao và bảo trì kho."),
    "retention-preview": (
        "Xem trước retention",
        "Quyết định giữ bản sao do Restic tính tại thời điểm kiểm tra.",
    ),
    "snapshot-files": ("Nội dung snapshot", "Duyệt và khôi phục dữ liệu từ bản sao đã chọn."),
    "dashboard": ("Tổng quan", "Một góc nhìn rõ ràng về bản sao và dữ liệu của bạn."),
    "snapshots": ("Snapshot", "Các bản ghi dữ liệu được lưu tại từng thời điểm."),
    "audit": ("Nhật ký", "Theo dõi tác vụ và kết quả trong cửa sổ nhật ký hiện tại."),
    "jobs": ("Tác vụ", "Theo dõi yêu cầu từ web và kết quả do worker ghi nhận."),
    "schedule": ("Lịch sao lưu", "Xem lịch tự động và kết quả chạy gần nhất của hệ thống."),
}


def authenticated(request: Request) -> bool:
    identity = request.app.state.auth.lookup(request.cookies.get(COOKIE_NAME))
    return bool(identity and identity.username)


@router.get("/")
def home(request: Request):
    return RedirectResponse("/dashboard" if authenticated(request) else "/login", status_code=303)


@router.get("/login")
def login_page(request: Request):
    # A reported 401 must allow reauthentication even if manager state changes
    # between the API request and this navigation; avoid a redirect loop.
    if authenticated(request) and request.query_params.get("expired") != "1":
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"title": "Đăng nhập"})


@router.get("/ai-analysis")
@router.get("/policy")
@router.get("/retention-preview")
@router.get("/dashboard")
@router.get("/snapshots")
@router.get("/snapshot-files")
@router.get("/audit")
@router.get("/schedule")
@router.get("/jobs")
def dashboard_page(request: Request):
    page = request.url.path.lstrip("/")
    if not authenticated(request):
        return RedirectResponse("/login", status_code=303)
    title, description = PAGES[page]
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "page": page,
            "title": title,
            "description": description,
            "allow_ai_analysis": request.app.state.settings.allow_ai_analysis,
            "allow_policy_changes": request.app.state.settings.allow_policy_changes,
            "allow_schedule_control": request.app.state.settings.allow_schedule_control,
            "allow_maintenance_jobs": request.app.state.settings.allow_maintenance_jobs,
            "allow_backup_jobs": request.app.state.settings.allow_backup_jobs,
            "allow_restore_jobs": request.app.state.settings.allow_restore_jobs,
        },
    )
