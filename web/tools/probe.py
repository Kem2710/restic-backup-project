"""Thử đầy đủ HTTP auth/read/logout, không in/lưu mật khẩu hoặc cookie/token."""

import getpass
import sys

import httpx

from app.settings import load_settings


def main() -> int:
    origin = load_settings().origin
    if not sys.stdin.isatty():
        print("Cần terminal để nhập mật khẩu kín.", file=sys.stderr)
        return 64
    username = input("Tên quản trị viên: ").strip()
    password = getpass.getpass("Mật khẩu: ")
    with httpx.Client(
        base_url=origin, timeout=45, follow_redirects=False, trust_env=False
    ) as client:
        print("GET /healthz:", client.get("/healthz").status_code)
        assert client.get("/api/status").status_code == 401
        csrf = client.get("/api/auth/csrf")
        csrf.raise_for_status()
        login = client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
            headers={"Origin": origin, "X-CSRF-Token": csrf.json()["csrf_token"]},
        )
        del password
        if login.status_code != 200:
            print("Đăng nhập không thành công, HTTP", login.status_code)
            return 1
        token = login.json()["csrf_token"]
        for path in [
            "/api/auth/session",
            "/api/status",
            "/api/snapshots?limit=2",
            "/api/audit?limit=2",
            "/api/schedule",
        ]:
            response = client.get(path)
            print(f"GET {path}: HTTP {response.status_code}")
            data = response.json()
            if path == "/api/auth/session":
                print({"username": data["username"], "expires_at": data["expires_at"]})
            else:
                print(data)  # Validated backup data, no cookie/CSRF/raw stderr.
        response = client.post(
            "/api/auth/logout", headers={"Origin": origin, "X-CSRF-Token": token}
        )
        response.raise_for_status()
        assert client.get("/api/status").status_code == 401
        print("Đăng xuất đã hủy phiên; API trả 401 trở lại.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
