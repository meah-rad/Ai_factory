# ADR-020：镜像来源策略（本地优先 → Docker Hub → 华为云 SWR）

- 状态：已采纳（Day 5，2026-12-03）
- 背景来源：需求方要求「image 尽量使用本地已有镜像；确需拉取优先 Docker 原仓库，不行时用华为云仓库」

## 1. 问题

本机 Docker 的 `registry-mirrors` 包含 `docker.nju.edu.cn` 等国内镜像源，而该源对
`HEAD /v2/library/<image>/manifests/<tag>` 返回 **403 Forbidden**，导致 `docker compose build`
在 `FROM python:3.12-slim` 这一步直接失败（Day 4 实测）。同时团队机器普遍无法稳定访问
Docker Hub 官方仓库。构建的可重复性与「能不能今天就跑起来」在这里是冲突的。

## 2. 决策

按以下顺序解析镜像，前一步成功就不进入下一步：

1. **本地已有镜像**：`docker image inspect <ref>` 命中则直接使用（构建最快、无网络依赖）。
2. **Docker Hub 官方仓库**：`docker.io/library/<image>:<tag>`。
3. **华为云 SWR 镜像**：本机已存在的
   `swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/library/<image>:<tag>` 形式。

落地要求：

- `Dockerfile` 的 `FROM` 固定为**本地确实存在**的 tag（`python:3.12-slim-bookworm`、
  `node:22-bookworm-slim`、`alpine:3.20`、`postgres:16-alpine`、`redis:7-alpine`），
  不用滚动 tag（`python:3.12-slim`、`node:22-alpine` 在不同镜像源上解析结果可能不同）。
- 新镜像进入项目前先 `docker image ls` 确认；需要新镜像时在 PR/提交说明里写清来源与 digest。
- `docker compose build` 失败时**先怀疑镜像源**（403/timeout），再怀疑代码；
  `*>&1 | Out-Null` 会吞掉失败，构建结果以 `$LASTEXITCODE` 和镜像 `CreatedSince` 为准。

## 3. 被否方案

| 方案 | 为什么不用 |
|---|---|
| 只用 Docker Hub 官方 | 国内网络不稳定，CI 与开发机经常拉不动，阻塞当天进度 |
| 只用华为云 SWR | 首次引入新镜像要先手工同步，且对 `library/*` 之外的镜像覆盖不全 |
| 每次构建都 `--pull` | 与「优先本地」冲突，且把网络抖动引入每次构建 |
| 自己搭 registry 做代理 | V1.0 运维成本过高，等有部署服务（Day 16）再评估 |

## 4. 后果

- 好处：构建不依赖外网；基线镜像版本可复现；镜像源故障不再阻断开发。
- 代价：本地镜像需要人工维护（新环境首次 `docker pull` 一次）；固定 tag 意味着安全补丁需手动升级。
- 触发重新评估：接入 CI（需要干净 runner）或多机部署（需要统一镜像分发）时。
