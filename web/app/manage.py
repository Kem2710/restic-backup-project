"""Lệnh quản trị cục bộ; không có đối số nhận mật khẩu hoặc server public."""

import argparse
import getpass
import os
import sys
import warnings
from urllib.parse import urlsplit

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError

from .database import Database
from .models import LoginSession
from .security import create_admin
from .settings import load_settings


class PrivateParser(argparse.ArgumentParser):
    def error(self, _message):
        # Do not echo accidentally supplied passwords or unknown argument values.
        self.exit(64, "Tham số không hợp lệ; dùng --help. Không nhận mật khẩu qua đối số.\n")


def main(argv: list[str] | None = None) -> int:
    parser = PrivateParser(description="Quản trị Restic Backup Console")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Khởi tạo database riêng ngoài project")
    sub.add_parser("create-admin", help="Tạo duy nhất một admin bằng nhập mật khẩu kín")
    sub.add_parser("revoke-sessions", help="Thu hồi tất cả phiên")
    sub.add_parser("serve", help="Chạy tại 127.0.0.1, không bật access log")
    sub.add_parser("migrate-db", help="Nâng schema, giữ tài khoản và phiên hiện có")
    backup = sub.add_parser("backup-db", help="Sao lưu SQLite nhất quán ra file mới quyền 600")
    backup.add_argument("--output", required=True)
    sub.add_parser("worker", help="Worker tác vụ foreground, tách khỏi web")
    review = sub.add_parser(
        "review-job", help="Ghi nhận đã đối chiếu job interrupted, không chạy lại"
    )
    review.add_argument("--job-id", required=True)
    review.add_argument("--acknowledge", required=True, action="store_true")
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        print("Hãy chạy bằng tài khoản thường, không dùng sudo.", file=sys.stderr)
        return 64
    try:
        settings = load_settings()
        if args.command == "serve":
            import uvicorn

            uvicorn.run(
                "app.main:create_app",
                factory=True,
                host="127.0.0.1",
                port=urlsplit(settings.origin).port or 8000,
                access_log=False,
                proxy_headers=False,
                log_level="warning",
            )
            return 0
        db = Database(settings)
        try:
            if args.command == "init-db":
                db.initialize()
                print(
                    "Đã khởi tạo SQLite riêng; không tạo cấu hình backup hoặc tài khoản mặc định."
                )
            elif args.command == "migrate-db":
                from .migrations import migrate
                from .services.jobs import exclusive_worker

                with exclusive_worker(settings):
                    migrate(db)
                print("Đã nâng schema lên phiên bản 6; giữ dữ liệu xác thực.")
            elif args.command == "backup-db":
                from .backup_database import backup_database

                backup_database(settings, args.output)
                print("Đã sao lưu SQLite nhất quán, quyền 600; không ghi đè bản sao cũ.")
            elif args.command == "worker":
                from .worker import Worker

                Worker(db, settings).run()
            elif args.command == "review-job":
                from .worker import review_job

                review_job(db, settings, args.job_id)
                print("Đã ghi nhận đối chiếu; job vẫn interrupted và không được chạy lại.")
            elif args.command == "create-admin":
                db.require_initialized()
                if not sys.stdin.isatty():
                    raise ValueError("create-admin cần terminal nhập kín.")
                username = input("Tên quản trị viên: ").strip()
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    password = getpass.getpass("Mật khẩu (ít nhất 12 ký tự): ")
                    confirmation = getpass.getpass("Xác nhận mật khẩu: ")
                create_admin(db, username, password, confirmation)
                print("Đã tạo quản trị viên; không lưu mật khẩu dạng rõ.")
            else:
                db.require_initialized()
                with db.sessions.begin() as session:
                    session.execute(delete(LoginSession))
                print("Đã thu hồi tất cả phiên đăng nhập và phiên chờ CSRF.")
        finally:
            db.close()
    except (ValueError, OSError, getpass.GetPassWarning, EOFError, SQLAlchemyError):
        # Pydantic validation errors can include arbitrary settings input. Avoid
        # printing values or secret configuration; see docs for constraints.
        print(
            "Không hoàn tất: kiểm tra settings/quyền runtime, migration, "
            "khóa worker hoặc xác nhận mật khẩu.",
            file=sys.stderr,
        )
        return 65
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
