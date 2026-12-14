# 🎬 HLM-Demo

<div align="center">

# 🔗 Hardlink Manager · 媒体硬链接自动化中心

**让下载目录自动入库，让删除联动可控可靠。**

![项目截图](static/images/screenshots/dashboard.png)

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web-black?style=flat-square&logo=flask)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square)

</div>

> 当前版本：`v0.5.9`

Hardlink Manager 面向 NAS / 家庭媒体库场景：把下载目录中的视频硬链接到媒体库，并在源文件或目标文件被删除时，按规则联动处理对侧文件、种子与通知。默认单容器运行，内嵌 Worker 与 Scheduler，开箱即用。

## ✨ 主要能力

- 🧠 多任务硬链接：电影 / 剧集 / 动漫等独立任务管理
- 🔁 手动执行 + Cron 定时任务
- 🧹 删除联动：冷却、阈值、试运行、通知
- 🛡️ 删除保护：cross-seed 检测、回收站、待判定保护
- 🧵 后台队列：内嵌 Worker / Scheduler，支持状态与停止
- 📦 映射与缓存管理：筛选、重试、批量清理
- 🪵 日志、诊断与脱敏支持包
- 💾 备份校验、恢复前预检与留底
- 🌙 响应式界面、暗色主题、可选只读模式与关键操作口令

## 🖼️ 界面预览

| 仪表盘 | 硬链接任务 |
|---|---|
| ![仪表盘](static/images/screenshots/dashboard.png) | ![硬链接任务](static/images/screenshots/hardlink.png) |

| 疑似误删处理 | 映射与缓存 |
|---|---|
| ![疑似误删处理](static/images/screenshots/delete-monitor.png) | ![映射与缓存](static/images/screenshots/mapping.png) |

| 回收站 | 系统诊断 |
|---|---|
| ![回收站](static/images/screenshots/recycle.png) | ![系统诊断](static/images/screenshots/diagnostics.png) |

## 🚀 一键部署

### 1. 创建目录

```bash
mkdir -p hlm-demo && cd hlm-demo
```

### 2. 创建 `docker-compose.yml`

只改这 4 项：`SECRET_KEY`、`APP_USERNAME`、`APP_PASSWORD`、`/你的媒体目录`。

```yaml
services:
  hlm:
    image: ghcr.io/marod1m/hlm-demo:v0.5.9
    container_name: hlm-demo
    restart: unless-stopped

    ports:
      - "5000:5000"

    environment:
      SECRET_KEY: "请改成一个长随机字符串"
      APP_USERNAME: "admin"
      APP_PASSWORD: "请改成一个强密码"
      TZ: "Asia/Shanghai"

    volumes:
      - ./data/instance:/app/instance
      - ./data/backups:/app/data/backups
      - ./data/logs:/app/data/logs
      - ./data/recycle:/app/data/recycle
      - /你的媒体目录:/media
```

### 3. 启动

```bash
docker compose up -d
```

### 4. 访问

- 本机：`http://127.0.0.1:5000`
- 局域网：`http://你的主机IP:5000`

首次访问会要求创建管理员。初始化令牌默认在 `data/instance/setup_token.txt`，也可通过 `HLM_SETUP_TOKEN` 指定。

首次建议：先建一个测试任务验证路径；删除联动先用“试运行”，确认日志后再切换正式执行。

## 📚 文档

| 文档 | 内容 |
|---|---|
| [部署与运维](docs/DEPLOYMENT.md) | 环境变量、反向代理、升级、备份、API、FAQ、镜像构建 |
| [操作指南](docs/USER_GUIDE.md) | 页面操作、任务配置、删除联动、回收站、定时任务 |
| [架构说明](docs/ARCHITECTURE.md) | 代码分层、数据模型、关键流程、风险与技术债 |
| [更新日志](CHANGELOG.md) | 版本变更历史 |

## 📄 许可证

Copyright (c) 2026 MaroD1M

本项目使用 [GNU Affero General Public License v3.0（AGPL-3.0）](LICENSE) 发布。
你可以自由使用、修改和分发本项目，但分发衍生作品或通过网络向用户提供服务时，
必须按 AGPL-3.0 的要求提供完整对应源码。详见 [LICENSE](LICENSE)。
