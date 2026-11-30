"""跨域预检：每个被前端真正用到的写方法都必须放行。

这条测试的由来：账号资料走 ``PATCH /auth/profile``，而 CORS 的 allow_methods 里没有
PATCH。生产走同源 ``/api`` 反代（浏览器不预检），线上一切正常；只有跨域部署或本地
next + uvicorn 分端口时浏览器才会被拦，属于「生产看不出来」的那类漏配。
"""

from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.main import create_app


def _client() -> TestClient:
    service = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("student-pass"))})
    return TestClient(create_app(auth_service=service))


def test_cors_preflight_allows_every_write_method_the_frontend_uses() -> None:
    client = _client()

    for method in ("POST", "PUT", "PATCH", "DELETE"):
        response = client.options(
            "/auth/profile",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

        assert response.status_code == 200, f"{method} 预检被拒：{response.status_code}"
        allowed = response.headers.get("access-control-allow-methods", "")
        assert method in allowed, f"{method} 不在 allow_methods 里：{allowed}"
