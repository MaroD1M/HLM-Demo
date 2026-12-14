# HLM-Demo 架构说明（v0.5.9）

配套文档：[项目主页](../README.md) · [部署与运维](DEPLOYMENT.md) · [操作指南](USER_GUIDE.md) · [更新日志](../CHANGELOG.md)

## 1. 总体结构

```text
Browser
  -> Nginx / Reverse Proxy (optional)
  -> gunicorn -> Flask web/API
        -> SQLite (WAL)
        -> JobQueue
        -> run_key file locks
        -> embedded process supervisor
              -> worker.py 子进程
              -> scheduler.py 子进程

worker.py
  -> JobQueue 消费
  -> 硬链接/删除/回填/备份
  -> qBittorrent / Telegram / Apprise
  -> 心跳、停止轮询、过期租约修正

scheduler.py
  -> APScheduler cron
  -> 触发任务
  -> run_key file locks
```

## 2. 代码分层

- `app.py`：应用装配、认证、安全中间件、qB 客户端、扫描业务、启动流程。
- `core/models.py`：SQLAlchemy 模型。
- `core/routes/web.py`：页面与表单。
- `core/routes/api.py`：JSON API、JobQueue API。
- `core/services/`：硬链接、删除、回填、执行、备份、迁移、诊断、配置、安全。
- `worker.py`：后台任务执行进程（默认由 web 进程监管启动）。
- `scheduler.py`：cron 调度进程（默认由 web 进程监管启动）。
- `core/services/process_supervisor.py`：单容器内嵌 worker/scheduler 子进程监管、状态和控制。
- `wsgi.py`：gunicorn 入口。
- `templates/`、`static/`：服务端渲染页面与本地静态资源。

### 代码地图

```text
app.py                         应用装配、认证、安全、qB、扫描、启动
worker.py                      JobQueue worker（默认由 supervisor 拉起）
scheduler.py                   cron scheduler（默认由 supervisor 拉起）
wsgi.py                        gunicorn 入口
core/models.py                 SQLAlchemy 模型
core/deps.py                   路由依赖对象
core/routes/web.py             页面路由
core/routes/api.py             JSON API / JobQueue
core/services/                 硬链接、删除、回填、执行、备份、迁移、诊断、配置、安全、进程监管
templates/                     Jinja 页面与局部面板
static/css/                    设计令牌、布局、页面、暗色主题
static/js/                     外置前端脚本
static/vendor/                 Bootstrap / FontAwesome / htmx / 字体
scripts/                       启动、备份、截图、镜像构建
tests/                         单元、接口、迁移与 Playwright E2E
```

### 前端与交互

- 技术栈保持 Bootstrap 5 + htmx + 原生 JS，静态资源全部本地化，适合离线/内网部署。
- 列表筛选、分页和面板状态以 URL 查询参数为准；AJAX 操作会继承当前查询参数，避免重试/删除后回到第一页。
- 映射批量操作支持“当前页勾选”和“全选筛选结果”；后者由后端按当前筛选条件取数，并设置单次处理上限。
- 已软删除的映射默认不进入映射列表和批量操作，避免对历史记录误重试。
- 深色模式通过 `data-theme` 与 CSS 变量切换；新增表格/卡片组件时需要同时检查浅色和深色。
- 前端脚本集中在 `static/js/`，模板不再包含内联脚本或内联事件处理器；CSP `script-src` 为 `'self'`。
- 明暗主题通过 `tokens.css` 与 `dark.css` 的语义变量切换；新增组件需同时验证浅色、暗色、移动端和键盘操作。

## 3. 数据模型

核心表：

| 表 | 作用 |
|---|---|
| `HardlinkTask` | 硬链接任务与删除联动策略 |
| `FileLinkMap` | 源/目标映射、回填来源、删除状态 |
| `HardlinkCache` | 已处理源文件缓存 |
| `Downloader` | qBittorrent 连接与分类 |
| `Notifier` | Telegram / Apprise |
| `DeletePendingAction` | 待人工确认删种 |
| `RecycleItem` | 回收站文件与恢复元数据 |
| `JobQueue` | 后台任务、优先级、重试、租约 |
| `AdminUser` | 数据库管理员、密码哈希 |
| `AppConfig` | 运行时配置 |
| `AppConfigSnapshot` | 配置快照 |
| `CronJob` | 定时任务 |
| `OperationLog` / `JobExecutionLog` | 操作审计与执行历史 |

## 4. 关键流程

### 硬链接扫描

1. 校验路径、根目录、是否重叠、是否系统目录。
2. 递归扫描源目录。
3. 扩展名、排除目录、文件稳定性校验。
4. 检查缓存有效性。
5. 创建目标目录。
6. 目标存在时校验是否系统托管。
7. `os.link`。
8. 更新缓存与映射；支持已存在硬链接的映射补录。

### 删除联动

1. 检查源/目标根目录存在。
2. 批量异常熔断。
3. 冷却、单轮上限。
4. 来源判定：downloaders / manual / pending。
5. 对侧文件删除或移入回收站。
6. Cross-seed 检测。
7. 删种前严格匹配。
8. 弱匹配转待确认。
9. 通知。

### 回填

1. 按下载器分组。
2. 文件名/路径打分。
3. qB `/torrents/files` 文件名+大小强匹配。
4. 冲突不自动选择。
5. 失败计数、批量上限、自动调优。
6. 线程池分批获取文件列表，深度重试受时间预算约束。
7. 多文件种子支持“源文件夹名 = 种子名”预筛；深度重试忽略分类过滤，worker 在线时后台执行，默认 120 秒预算。

### 失败计数

- 自动回填只处理 `backfill_fail_count <= backfill_max_failures` 的记录。
- 手动重置立即清零，但受 `mapping_reset_cooldown_seconds` 冷却和正在回填检查保护。
- “系统回填失败重置”定时任务默认禁用；启用后按 `backfill_failure_retention_days` 重置长期失败记录。

### 执行与队列

- 默认单容器：web 进程内的 supervisor 自动启动并监管 `worker.py`。
- web 检测 worker 心跳；活跃 worker 时，手动执行自动入队，否则同步回退。
- worker 通过 JobQueue 领取任务。
- 任务带优先级、重试次数、30 分钟租约。
- 同一 `run_key` 使用跨进程文件锁。
- 停止请求写入 DB；worker 监控并请求停止。
- 设置页“后台服务”支持 Worker/Scheduler 启动、停止、重启和状态徽标。

### Scheduler

- 默认单容器：supervisor 启动 `scheduler.py` 子进程。
- 分离部署：设置 `HLM_EMBEDDED_SUPERVISOR=false`，由外部 scheduler 服务运行。
- 启动时从 `CronJob` 加载任务。
- 文件锁避免多进程重复 cron。

## 5. 安全模型

- 初始化令牌 + 管理员密码哈希。
- Session Cookie HttpOnly / SameSite / 可选 Secure。
- 所有写请求（含 API POST/PUT/PATCH/DELETE）校验 CSRF。
- 可选只读模式。
- 路径白名单和系统目录拒绝。
- 凭据使用 PBKDF2 派生密钥 + Fernet，兼容旧 Fernet/SHA-256 密文。
- 配置导出/支持包/日志脱敏。
- CSP `script-src 'self'`，静态资源本地化。
- setup token、回收站、恢复口令。

## 6. 部署模型

- 默认单容器：gunicorn web + 内嵌 supervisor，自动监管 worker/scheduler 子进程。
- 可选分离部署：`docker-compose.prod.yml` 中独立 worker/scheduler 服务，`hlm` 设置 `HLM_EMBEDDED_SUPERVISOR=false`。
- backup: 可变 profile。
- SQLite 本地卷 + WAL。
- 共享 instance/media/backups/recycle/logs。

## 7. 已知技术债

- `app.py` 和 `web.py` 仍较大，Blueprint 拆分未完成。
- 内建迁移而非 Alembic。
- `HardlinkCache` 与 `FileLinkMap` 职责有重叠。
- `DeleteMonitorTask` 兼容层仍存在。
- qB 客户端仍手写。
- 尚未接入 Sonarr/Radarr history。
- 停止机制未完全 DB 化。
- 测试 157 项，含 9 项 Playwright E2E；仍缺 qB mock、多进程并发与目标覆盖率。

## 8. 风险登记

| 风险 | 影响 | 当前措施 | 后续 |
|---|---|---|---|
| 挂载异常 | 批量误删 | 根目录检查、熔断、回收站 | 挂载哨兵 |
| 弱匹配删种 | 误删种子 | 严格模式、cross-seed、待确认 | 文件级交叉验证 |
| 多进程执行 | 重复执行 | run_key 文件锁、活跃任务唯一索引 | DB lease |
| SQLite 锁 | 写入阻塞 | WAL、短事务、批量提交 | 队列/DB 优化 |
| 凭据泄露 | 安全风险 | KDF + Fernet、脱敏、权限 | 密钥轮换 |
| 首次暴露 | 被抢占管理员 | 初始化令牌 | 一次性 token |
| 备份恢复 | 状态不一致 | 暂停调度、校验、重启提示 | 维护模式 |
| 大库扫描 | 超时/内存 | 分批、上限、后台队列 | 流式处理 |

## 9. 后续演进建议

1. 所有任务统一入队 + DB 租约/停止。
2. app factory + Blueprint 拆分，迁移改用 Alembic。
3. 合并缓存/映射模型，接入 qbittorrent-api 与 *arr history。
4. 补齐 qB mock、多进程并发与迁移测试，提升覆盖率。
5. 非 root 容器、SBOM、漏洞扫描与监控。
