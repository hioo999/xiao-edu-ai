from fastapi.testclient import TestClient

from apps.api.app.auth.service import AuthService, UserRecord, hash_password
from apps.api.app.media.jobs import MediaJobLedger
from apps.api.app.main import create_app


def test_student_can_submit_and_read_only_own_media_job() -> None:
    service = AuthService(
        users={
            "student-001": UserRecord("student-001", "org-001", "student", hash_password("password")),
            "student-002": UserRecord("student-002", "org-001", "student", hash_password("password")),
        }
    )
    client = TestClient(create_app(service))
    first = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    second = client.post("/auth/login", json={"username": "student-002", "password": "password"})
    first_headers = {"Authorization": f"Bearer {first.json()['accessToken']}"}
    second_headers = {"Authorization": f"Bearer {second.json()['accessToken']}"}

    created = client.post("/media/jobs", headers=first_headers, json={"kind": "image", "prompt": "太空小猫"})
    job_id = created.json()["jobId"]

    assert created.status_code == 202
    assert client.get(f"/media/jobs/{job_id}", headers=first_headers).status_code == 200
    assert client.get(f"/media/jobs/{job_id}", headers=second_headers).status_code == 404
    assert client.post(f"/media/jobs/{job_id}/retry", headers=first_headers).status_code == 409


def test_student_media_format_is_validated_and_persisted(tmp_path) -> None:
    service = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("password"))})
    ledger = MediaJobLedger(tmp_path / "jobs.sqlite")
    client = TestClient(create_app(service, media_ledger=ledger))
    login = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}

    invalid = client.post("/media/jobs", headers=headers, json={"kind": "video", "prompt": "星空", "aspectRatio": "20:1"})
    created = client.post("/media/jobs", headers=headers, json={"kind": "video", "prompt": "星空", "aspectRatio": "9:16"})

    assert invalid.status_code == 422
    assert created.status_code == 202
    stored = MediaJobLedger(tmp_path / "jobs.sqlite").get(created.json()["jobId"])
    assert stored.aspect_ratio == "9:16"
    assert stored.video_duration_seconds == 5
    detail = client.get(f"/media/jobs/{stored.job_id}", headers=headers).json()
    assert detail["aspectRatio"] == "9:16"
    assert detail["videoDurationSeconds"] == 5


def test_successful_media_worker_update_creates_a_pending_student_work() -> None:
    service = AuthService(
        users={
            "student-001": UserRecord("student-001", "org-001", "student", hash_password("password")),
            "admin-001": UserRecord("admin-001", "org-001", "platform_admin", hash_password("password")),
        }
    )
    client = TestClient(create_app(service))
    student_login = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    admin_login = client.post("/auth/admin/login", json={"username": "admin-001", "password": "password"})
    student_headers = {"Authorization": f"Bearer {student_login.json()['accessToken']}"}
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['accessToken']}"}

    created = client.post("/media/jobs", headers=student_headers, json={"kind": "image", "prompt": "太空小猫"})
    job_id = created.json()["jobId"]
    rejected = client.post(f"/media/jobs/{job_id}/worker-update", headers=admin_headers, json={"state": "succeeded", "progress": 100})
    assert rejected.status_code == 422
    assert client.get(f"/media/jobs/{job_id}", headers=student_headers).json()["state"] == "queued"
    updated = client.post(f"/media/jobs/{job_id}/worker-update", headers=admin_headers, json={"state": "succeeded", "progress": 100, "previewUrl": "https://cdn.example.test/cat.png"})
    works = client.get("/works/mine", headers=student_headers)

    assert updated.status_code == 200
    assert updated.json()["assetId"].startswith("asset-")
    assert works.json()["works"] == [
        {
            "assetId": updated.json()["assetId"],
            "projectId": "image-student-001",
            "ownerUserId": "student-001",
            "kind": "image",
            "title": "image 创作作品",
            "previewUrl": "https://cdn.example.test/cat.png",
            "coverUrl": "",
            "prompt": "太空小猫",
            "processSteps": [],
            "gradeMin": 3,
            "gradeMax": 6,
            "visibility": "organization",
            "isExample": False,
            "reviewState": "pending",
            "workState": "draft",
            "featured": False,
                "lyrics": "",
                "durationSeconds": None,
                "content": "",
                "contentAvailable": False,
                "contentUrl": "",
                "versionId": "",
                "reviewedVersionId": "",
                "reviewNote": "",
                "deletedAt": "",
                "deletedBy": "",
                "deletedReason": "",
                "origin": "student",
                "originRef": "",
                # 富化字段（封面 / 简介 / 标题来源）
                "summary": "",
                "summarySource": "",
                "coverSource": "none",
                "coverPrompt": "",
                "coverLocked": False,
                "summaryLocked": False,
                "titleSource": "manual",
                "coverError": "",
                "subject": "",
                "purpose": "",
                # 这件作品只有 previewUrl 没有封面，不能给取图地址：给了前端就停在
                # 「封面」这一级，图片本体当封面的回退永远走不到（_cover_media_url）。
                "coverMediaUrl": "",
        }
    ]


def test_teacher_can_monitor_and_retry_failed_media_job_in_assigned_class() -> None:
    from apps.api.app.classrooms.assistance import AssistanceManager

    service = AuthService(users={
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "teacher-001": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "admin-001": UserRecord("admin-001", "org-001", "platform_admin", hash_password("password")),
    })
    classrooms = AssistanceManager()
    classrooms.create("class-001", "org-001").teachers = {"teacher-001"}
    classrooms.open("class-001")
    client = TestClient(create_app(service, assistance_manager=classrooms))
    student_login = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    teacher_login = client.post("/auth/login", json={"username": "teacher-001", "password": "password"})
    admin_login = client.post("/auth/admin/login", json={"username": "admin-001", "password": "password"})
    student_headers = {"Authorization": f"Bearer {student_login.json()['accessToken']}"}
    teacher_headers = {"Authorization": f"Bearer {teacher_login.json()['accessToken']}"}
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['accessToken']}"}

    created = client.post("/media/jobs", headers=student_headers, json={"kind": "image", "prompt": "测试失败任务"})
    job_id = created.json()["jobId"]
    client.post(f"/media/jobs/{job_id}/worker-update", headers=admin_headers, json={"state": "failed", "error": "provider unavailable"})

    operations = client.get("/media/jobs/operations?state=failed", headers=teacher_headers)
    retry = client.post(f"/media/jobs/{job_id}/operations/retry", headers=teacher_headers)

    assert operations.status_code == 200
    assert operations.json()["jobs"][0]["jobId"] == job_id
    assert retry.status_code == 202


def test_admin_can_list_and_retry_sqlite_dead_letters(tmp_path) -> None:
    service = AuthService(users={
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("password")),
        "admin-001": UserRecord("admin-001", "org-001", "platform_admin", hash_password("password")),
    })
    ledger = MediaJobLedger(tmp_path / "media-jobs.sqlite")
    client = TestClient(create_app(service, media_ledger=ledger))
    student_login = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    admin_login = client.post("/auth/admin/login", json={"username": "admin-001", "password": "password"})
    student_headers = {"Authorization": f"Bearer {student_login.json()['accessToken']}"}
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['accessToken']}"}

    created = client.post("/media/jobs", headers=student_headers, json={"kind": "image", "prompt": "测试死信任务"})
    job_id = created.json()["jobId"]
    ledger.start(job_id)
    ledger.fail(job_id, "provider unavailable")
    ledger.mark_dead_letter(job_id, "provider unavailable")

    dead_letters = client.get("/media/jobs/operations/dead-letters", headers=admin_headers)
    retried = client.post(f"/media/jobs/operations/dead-letters/{job_id}/retry", headers=admin_headers)

    assert dead_letters.status_code == 200
    assert dead_letters.json()["jobs"] == [{"jobId": job_id, "error": "provider unavailable"}]
    assert retried.status_code == 202
    assert ledger.get(job_id).state.value == "retrying"


def test_requeue_is_refused_for_a_disabled_or_expired_student() -> None:
    """账号已经不在了，重排只是「排队中 → 秒失败」的假动作。

    worker 下一轮就会取消它并退回积分，所以接口当场说清要恢复账号，
    比让老师点两次、看到一条自己看不懂的失败记录要好。
    """
    from datetime import datetime, timedelta, timezone

    from apps.api.app.classrooms.assistance import AssistanceManager

    service = AuthService(users={
        "student-001": UserRecord("student-001", "org-001", "student", hash_password("password"), class_id="class-001"),
        "teacher-001": UserRecord("teacher-001", "org-001", "teacher", hash_password("password")),
        "admin-001": UserRecord("admin-001", "org-001", "platform_admin", hash_password("password")),
    })
    classrooms = AssistanceManager()
    classrooms.create("class-001", "org-001").teachers = {"teacher-001"}
    classrooms.open("class-001")
    client = TestClient(create_app(service, assistance_manager=classrooms))
    student_headers = {"Authorization": f"Bearer {client.post('/auth/login', json={'username': 'student-001', 'password': 'password'}).json()['accessToken']}"}
    teacher_headers = {"Authorization": f"Bearer {client.post('/auth/login', json={'username': 'teacher-001', 'password': 'password'}).json()['accessToken']}"}
    admin_headers = {"Authorization": f"Bearer {client.post('/auth/admin/login', json={'username': 'admin-001', 'password': 'password'}).json()['accessToken']}"}

    job_id = client.post("/media/jobs", headers=student_headers, json={"kind": "image", "prompt": "测试停用"}).json()["jobId"]
    client.post(f"/media/jobs/{job_id}/worker-update", headers=admin_headers, json={"state": "failed", "error": "provider unavailable"})

    service.set_enabled("student-001", "org-001", False)
    disabled = client.post(f"/media/jobs/{job_id}/operations/retry", headers=teacher_headers)
    assert disabled.status_code == 409
    assert "已停用" in disabled.json()["detail"]

    service.set_enabled("student-001", "org-001", True)
    service.set_expiry("student-001", "org-001", datetime.now(timezone.utc) - timedelta(minutes=5))
    expired = client.post(f"/media/jobs/{job_id}/operations/retry", headers=teacher_headers)
    assert expired.status_code == 409
    assert "已到期" in expired.json()["detail"]

    service.set_expiry("student-001", "org-001", None)
    assert client.post(f"/media/jobs/{job_id}/operations/retry", headers=teacher_headers).status_code == 202


def test_media_job_submission_is_idempotent_with_a_key(tmp_path) -> None:
    """同一个 Idempotency-Key 只建一条任务、只预留一次积分。

    前端超时重试、网关重放、双击都会把同一个 POST 打两遍。没有幂等键时每次
    都会新造 job_id 并预留一次积分 —— 学生被扣两次，还多出一件重复作品。
    """
    import uuid

    from apps.api.app.usage import idempotency

    service = AuthService(users={"student-001": UserRecord("student-001", "org-001", "student", hash_password("password"))})
    ledger = MediaJobLedger(tmp_path / "jobs.sqlite")
    client = TestClient(create_app(service, media_ledger=ledger))
    login = client.post("/auth/login", json={"username": "student-001", "password": "password"})
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
    # key 必须每次唯一：结果缓存是模块级全局的，跨用例复用会互相污染
    key = uuid.uuid4().hex
    body = {"kind": "music", "prompt": "写给春天"}

    first = client.post("/media/jobs", headers={**headers, "Idempotency-Key": key}, json=body)
    second = client.post("/media/jobs", headers={**headers, "Idempotency-Key": key}, json=body)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["jobId"] == second.json()["jobId"]
    assert len(client.get("/media/jobs", headers=headers).json()["jobs"]) == 1

    # 清掉进程内缓存（模拟 api 重启 / 打到另一个副本）：编号是确定的，库里查得到
    idempotency._result_cache.clear()
    third = client.post("/media/jobs", headers={**headers, "Idempotency-Key": key}, json=body)
    assert third.json()["jobId"] == first.json()["jobId"]
    assert len(client.get("/media/jobs", headers=headers).json()["jobs"]) == 1

    # 换一个 key 才是新任务
    other = client.post("/media/jobs", headers={**headers, "Idempotency-Key": uuid.uuid4().hex}, json=body)
    assert other.json()["jobId"] != first.json()["jobId"]
    assert len(client.get("/media/jobs", headers=headers).json()["jobs"]) == 2

    # 不带 key 保持原行为：每次都是新任务（幂等是可选能力，不能悄悄改变老客户端语义）
    plain_a = client.post("/media/jobs", headers=headers, json=body)
    plain_b = client.post("/media/jobs", headers=headers, json=body)
    assert plain_a.json()["jobId"] != plain_b.json()["jobId"]
