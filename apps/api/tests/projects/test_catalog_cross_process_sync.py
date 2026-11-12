"""SQLite 作品目录的跨进程可见性回归测试。

线上真实故障：media worker 在独立进程写 ``creative_assets``，API 进程的内存目录
只在启动时加载一次，导致学生生成图片后「我的作品」为空、详情 404、展示墙与
公开分享都拿不到新作品。PostgreSQL 版已在每个读方法前 ``_refresh()``，SQLite
版此前漏了这一步。
"""

from apps.api.app.projects.catalog import CreativeAssetCatalog


def _new_asset(catalog: CreativeAssetCatalog, **overrides):
    kwargs = dict(
        project_id="project-001",
        organization_id="org-001",
        owner_user_id="student-001",
        kind="image",
        title="学生新作品",
        preview_url="/api/generated-assets/job-001.jpeg",
        prompt="一只小狐狸",
    )
    kwargs.update(overrides)
    return catalog.create(**kwargs)


def test_api_catalog_sees_work_written_by_worker_process(tmp_path):
    path = tmp_path / "platform.db"
    api_catalog = CreativeAssetCatalog(storage_path=path)  # 模拟先启动的 API 进程
    worker_catalog = CreativeAssetCatalog(storage_path=path)  # 模拟独立 worker 进程

    assert api_catalog.list_for_owner("student-001", "org-001") == []

    asset = _new_asset(worker_catalog)

    # API 进程没有重启，读接口也必须立刻看到 worker 写入的作品。
    assert [item.asset_id for item in api_catalog.list_for_owner("student-001", "org-001")] == [asset.asset_id]
    assert api_catalog.get(asset.asset_id, "org-001").title == "学生新作品"
    assert api_catalog.get(asset.asset_id, "org-001").preview_url == "/api/generated-assets/job-001.jpeg"


def test_api_catalog_sees_external_metadata_update_and_delete(tmp_path):
    path = tmp_path / "platform.db"
    api_catalog = CreativeAssetCatalog(storage_path=path)
    worker_catalog = CreativeAssetCatalog(storage_path=path)
    asset = _new_asset(worker_catalog)
    assert api_catalog.get(asset.asset_id, "org-001").title == "学生新作品"

    worker_catalog.update_metadata(asset.asset_id, "org-001", title="改过的标题", visibility="private")
    updated = api_catalog.get(asset.asset_id, "org-001")
    assert updated.title == "改过的标题"
    assert updated.visibility == "private"

    worker_catalog.delete(asset.asset_id, "org-001")
    assert api_catalog.list_for_owner("student-001", "org-001") == []


def test_showcase_picks_up_remotely_published_work(tmp_path):
    path = tmp_path / "platform.db"
    api_catalog = CreativeAssetCatalog(storage_path=path)
    worker_catalog = CreativeAssetCatalog(storage_path=path)
    assert api_catalog.list_showcase("org-001") == []

    asset = _new_asset(worker_catalog)
    worker_catalog._review(asset.asset_id, "org-001", "approved", True)

    assert asset.asset_id in [item.asset_id for item in api_catalog.list_showcase("org-001")]


def test_fingerprint_never_loads_large_content(tmp_path):
    path = tmp_path / "platform.db"
    catalog = CreativeAssetCatalog(storage_path=path)
    _new_asset(catalog, content="正文" * 200_000)

    fingerprint = catalog._read_fingerprint()
    assert fingerprint
    # 指纹只含短列与 content 长度，任何单元格都不应携带正文。
    assert all(len(str(value)) < 1000 for row in fingerprint for value in row)


def test_unchanged_storage_does_not_reload(tmp_path):
    path = tmp_path / "platform.db"
    catalog = CreativeAssetCatalog(storage_path=path)
    _new_asset(catalog)
    catalog.list_for_owner("student-001", "org-001")  # 消耗掉写入带来的首次同步

    calls = {"count": 0}
    original = catalog._load_storage

    def counted():
        calls["count"] += 1
        return original()

    catalog._load_storage = counted
    catalog.list_for_owner("student-001", "org-001")
    catalog.get(next(iter(catalog._assets)), "org-001")
    catalog.list_showcase("org-001")
    assert calls["count"] == 0
