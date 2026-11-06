# 备份、恢复与加密钥匙

> 状态：**合成数据演练 + 真实 109 MB 库副本预演均通过（2026-11-06）**。合成数据在 `/tmp` 完整跑通「备份 → 空目录恢复」，含两把不同 Fernet 钥匙、中文文件名、嵌套目录、三个 SQLite 文件型存储根，50/50 断言 PASS；暴露的 3 个完整性校验缺口已按实证修补（逐成员清单 + 逐文件摘要 + 旧包默认拒绝），独立回归见 `docs/audits/2026-11-06-p2-2-findings.md` 第四节。随后把**真实库只读复制到 `/tmp`**（7/7 个存储根全量、1.2 GiB）再跑一遍：备份 36.17 s / 包 1.2 GiB / 峰值 RSS 约 39.5 MiB，恢复 18.76 s / 峰值 RSS 约 35.5 MiB，528 条逻辑断言 0 失败；恢复出的库起真实 uvicorn，`/health` 200，16 条真实 HTTP 断言 0 失败。证据：`/tmp/backup-drill-qa/evidence.txt`、`/tmp/prod-drill-prod/evidence.txt`。
> **仍未验（口径已收窄）**：真实 `var/` 目录本身的操作（本轮对其只做只读复制，出包/恢复/改测试账号全在副本）、`--keep` 剪枝触发、崩溃残留半包、并发写入下的在线快照一致性、PostgreSQL 分支、真实供应商 API 调用、`rekey_providers.py --apply`、展示媒体 inline（副本里 `showcase_media` 0 行，无样本）。真实存量账号口令未知，HTTP 断言用的是注入到副本的 `platform_admin` 账号走真实 `/auth/admin/login`（argon2 校验链路为真）。上线前仍须按第六节把剩余 ⚠️ 项走完；通过前不得把本文当作生产可信操作依据。

## 一、备份包里到底有什么

一次备份产出一个 tar 包，包含：

| 内容 | 说明 |
|---|---|
| `platform.db` | 平台主库，用 SQLite 的在线快照生成，不是文件直拷 |
| `manifest.json` | `format`（当前 **`platform-backup/3`**）、创建时间、`platform.db` 的 sha256/字节数/对象数、各条目、`keyIncluded`、`keySources`、`providerKeyCheck`、`missing`，以及 **`members`（包内全部成员的规范化路径，排序，不含 manifest 自身）与 `files`（每个普通文件的 sha256）** |
| `provider-encryption.key` | 文件型主密钥（`<PLATFORM_DB_PATH>.provider-key` 的副本） |
| `provider-encryption.key.env` | **环境变量型密钥**，取的是**进程环境里 `PROVIDER_ENCRYPTION_KEY` 的值**（通常由 `.env` 注入），不是读 `.env` 文件；`.env` 文件本身不进包，换机恢复时其它配置项需另行提供 |
| `provider-encryption.key.alt.N` | 其余备用密钥，按序号 |
| 七个存储根 | `course-materials/`、`generated-assets/`、`work-artifacts/`、`showcase-media/`、`deployments/`、`work-interactions/`、`learning` |

注意两点，这两点都踩过：

- `learning`、`deployments`、`work-interactions` 在磁盘上是 **SQLite 文件，不是目录**。备份时按文件头识别并同样走在线快照，所以它们在包里是单个文件。
- 目录里的 SQLite 文件也会被识别并快照，不依赖上面这个清单。

## 二、密级要求（硬规矩）

**备份包内含数据与解密密钥，密级等同生产数据库。**

- 不得放公共网盘、个人云盘同步目录、代码仓库、聊天工具。
- 不得作为附件外发。需要交付给他人时，只交付数据导出，不交付整包。
- `provider-encryption.key.env` 的存在意味着：**拿到包的人不需要 `.env` 就能解开供应商密钥**。这是为了让「换机恢复」不再依赖某个人记不记得 `.env` 里那串东西，代价就是包本身成了完整秘密。

## 三、密钥托管

密钥来源优先级（应用启动时按此顺序取，第一把为加密用的主钥匙，其余只用于解密）：

1. 环境变量 `PROVIDER_ENCRYPTION_KEY`
2. `PROVIDER_ENCRYPTION_KEY_FILE` 指向的文件
3. `<PLATFORM_DB_PATH>.provider-key`
4. `<PLATFORM_DB_PATH>.provider-key.alt.*`（按编号）

因为第 1 项优先级最高，**线上实际加密新数据用的是 `.env` 那把**。因此：

- `.env` 里的 `PROVIDER_ENCRYPTION_KEY` 必须**另外抄一份进密码管理器**。备份包丢了、机器挂了、`.env` 只有一份在磁盘上，三者任一发生，所有供应商 API Key 永久不可解。
- 不要手工删除 `platform.db.provider-key`：它是能解旧数据的第二把钥匙。
- **主密钥缺失但备用密钥存在且不可用时，应用会拒绝启动**（`RuntimeError`）。这是故意的——放行的话进程会自己生成一把临时钥匙，结果是存量密文全解不开、新写入又用临时钥匙加密，等于静默造成不可恢复的数据损坏。看到这条报错时，按提示从备份包恢复 `platform.db.provider-key`，或先跑 `rekey_providers.py` 查看可解情况。

## 四、操作流程

### 备份

**本机手动执行前必须先导出 `.env` 里的那把钥匙**，否则产出的包不完整：

```
set -a; . ./.env; set +a
python scripts/backup_platform.py --data-dir <数据目录> --output-dir <备份目录> --keep 7
```

原因：`backup_platform.py:192` 只从**进程环境**读 `PROVIDER_ENCRYPTION_KEY`，不会自己去读 `.env` 文件；而应用启动时环境变量钥匙优先级最高，线上新写入的供应商密文正是用它加密的。2026-11-06 在真实库副本上实测：不导出时包里只有 `<db>.provider-key`，2 条供应商里有 1 条恢复后永久不可解。脚本会在 stderr 打警告、把 `providerKeyCheck` 记成 `1 unreadable`，但**不会阻止出包**——必须人去看。`docker-compose.yml:54` 的 backup 容器已有 `env_file: ${ENV_FILE:-.env}`，容器化自动备份不受影响；这条风险只在本机手动跑脚本时成立。

- 归档后会拿包内每条供应商记录试解一次；有解不开的会往 **stderr** 打警告，**并写进 manifest 的 `providerKeyCheck`**。出包后应确认该字段为 `0 unreadable`，看到警告必须处理，不能只当提示。
- `--keep` 按修改时间剪枝，**没有成功标记**：备份进程若中途崩溃，残留的半个文件会被当作正常备份计数。剪枝前建议人工 `ls -l` 看一眼大小。

### 恢复

```
python scripts/restore_platform.py --archive <备份包> --data-dir <数据目录> --force
```

- 目标目录非空时必须带 `--force`，否则报 `FileExistsError` 并以退出码 1 结束。
- **完整性校验是默认强制的**，`platform-backup/3` 及以后的包会在**解包之前**依次校验：① `platform.db` 的 sha256（缺失或不是 64 位小写十六进制直接拒绝，不再「跳过校验继续」）；② 包内成员集合与 `manifest.json` 的 `members` 完全一致，多一个、少一个都拒绝（白名单目录里偷偷塞进来的文件也拒）；③ `files` 里每个普通文件的 sha256 逐一比对，且 `files` 的键集合必须等于包内全部普通文件，不能靠「摘掉某个条目」绕开摘要。任何一项不过，目标目录保持为空，不留半恢复残留。
- **旧格式包默认拒绝**：没有 `manifest.json`、格式版本低于 `platform-backup/3`、或清单缺 `members`/`files` 的包，会报错并提示补 `--allow-unverified`。确需恢复旧包时：
  ```
  python scripts/restore_platform.py --archive <旧包> --data-dir <数据目录> --allow-unverified
  ```
  此开关会跳过全部完整性校验，stdout 与 stderr 各打一条 `*** 警告 ***`，不会静默放行；但路径校验仍然生效，旧包里的 `../`、符号链接、伪造根条目照样拒绝。**不要把它当常规参数用**，先确认旧包来源可信。
- 包里没有 `platform.db` 直接拒绝；`manifest.json` 校验完即删，不落进数据目录。
- ⚠️ **这套校验不是签名**。`manifest.json` 与数据在同一个 tar 包里、没有外部签名，能防的是传输损坏、半截包、误合并、粗心篡改；**不防「持有者可写包」的恶意篡改**（他能同时改清单和数据）。备份包密级等同数据库，靠访问控制而不是靠校验和来防人。
- 密钥落位：主钥匙 → `<数据目录>/platform.db.provider-key`；env 钥匙与 alt → `platform.db.provider-key.alt.1..N`。
- 含 env 钥匙时会提示：`.env` 里的值需要与之一致，或跑 `rekey_providers.py` 收敛。
- `--force` 只覆盖同名条目，**不清空目标目录里的多余旧文件**。恢复到一个曾经用过的目录时，旧文件会残留。

### 恢复之后必做：密钥体检

```
python scripts/rekey_providers.py --data-dir <数据目录>
```

默认是 dry-run，只打印每条供应商能被第几把钥匙解开，**不改库**。看到有解不开的行，再决定是否：

```
python scripts/rekey_providers.py --data-dir <数据目录> --backup-dir <备份目录> --apply
```

`--apply` 会先做一次备份，备份失败就不写。退出码：`0` 全部可读、`1` 存在解不开的行（其余行仍处理）、`2` 拒跑（无库 / 无钥匙 / 备份失败）。

## 五、已知限制（仍未修，先用的时候心里有数）

- 备份包内同时有数据与钥匙，包里**没有敏感信息过滤**，学生作品原样进包。
- `manifest.json` 与数据同包且无外部签名，**防损坏不防恶意篡改**（详见第四节「恢复」）。
- `--force` 不清理目标目录多余文件，恢复到用过的目录会留下旧文件。
- `manifest.json` 校验完即删，不落在数据目录里，事后无法从数据目录反查「这批数据来自哪个包」。
- 没有异地副本，全部落在本机同一卷上；`docker-compose` 里备份容器用 `while true; ... sleep 86400` 轮询而非真定时，长跑会漂移。
- 备份时若有存储根不存在，**只在 manifest 的 `missing` 里记一笔，stdout/stderr 都不告警**，不看清单发现不了整根没进包。
- PostgreSQL 分支的多钥匙与解密失败处理没有同等覆盖，只有 SQLite 单机路径是完整的。
- 109 MB 库副本上的耗时与内存已实测（见第六节），但 `--keep` 剪枝触发、崩溃残留半包、gzip 截断包、并发写入下的快照一致性仍未验；真实 `var/` 目录本身从未被写入。

## 六、演练检查表

合成数据演练、加固后独立回归、真实 109 MB 库副本预演（均 2026-11-06）已完成的部分打勾；**带 ⚠️ 的仍须在上线前补做**。

- [x] 造一份含目录 + 三个 SQLite 文件 + 两把不同钥匙的数据（实际用了 2 个目录根 + 目录内嵌 SQLite + 三个文件型 SQLite 根 + 三把钥匙）
- [x] 备份 → 在**全新空目录**恢复（不带 `--force`，`env -u PROVIDER_ENCRYPTION_KEY`，证明包自足）
- [x] 恢复后主库逐行比对、两把钥匙加密的密文全解、中文名与嵌套目录完好、SQLite 根 `integrity_check=ok`
- [x] 恢复后 `rekey_providers.py` dry-run 无解不开的行
- [x] 故意改坏包内 `platform.db`，确认恢复在解包前中止且目标目录为空
- [x] 负向覆盖：伪造根条目、白名单根内塞未声明文件、符号链接、`../` 逃逸、改/删 manifest 的 sha256、非空目录不带 `--force`、旧格式包默认拒绝（独立回归 20/20 负向、38/38 单测）
- [x] 包内两把非主钥匙内容相同时不留冗余钥匙文件
- [x] 备份前导出 `PROVIDER_ENCRYPTION_KEY`、确认 `providerKeyCheck` 为 `0 unreadable`（真实库实测：不导出则 2 条供应商里有 1 条不可解）
- [x] 恢复后**启动 FastAPI 应用**并发真实 HTTP 请求：真实库副本起 uvicorn 8077，完整启动日志含「启动清理释放了 0 笔遗留预留」；`/health`、`/health/ready` 均 200；7 条服务侧请求日志与断言一致
- [x] 故意**移走**（不删）数据目录里一个作品文件，下载返回 `404 {"detail":"作品文件缺失，无法下载"}` 而非 500；移回后重新 200
- [x] 中文名作品下载 200、响应头含 `filename*=UTF-8''`：`飞天梦·时间轴宣讲卡_修改版.html` 与 `3D 太阳系.zip` 两个真实资产，HTTP 响应体与磁盘文件 sha256 一致
- [x] 在真实规模数据上跑一次并记数：只读复制 10.66 s；备份 36.17 s / 1.2 GiB / 峰值 RSS 约 39.5 MiB；恢复 18.76 s / 峰值 RSS 约 35.5 MiB；7/7 存储根、186 个成员、182 个文件摘要全对账，528 条逻辑断言 0 失败
- [x] 非空目录不带 `--force` 必须被拒，且原有文件不被改动
- [ ] ⚠️ `rekey_providers.py --apply` 写回路径（只跑过 dry-run）
- [ ] ⚠️ `--keep 7` **剪枝分支**触发时的磁盘占用可接受（本轮只产生 1 个包，未触发剪枝）
- [ ] ⚠️ 并发写入下的 SQLite 在线快照一致性（本轮是静库副本）
- [ ] ⚠️ 展示媒体 inline 下载（副本 `showcase_media` 0 行，无样本）
- [ ] ⚠️ 真实供应商 API 调用、真实账号登录、PostgreSQL 分支
