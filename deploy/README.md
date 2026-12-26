# 单机 Docker Compose 部署说明

本目录落实第 15 周 [部署图说明](../docs/04-设计规约/部署图-v0.1-草稿.md) 定义的单机四容器演示环境。

## 网络与端口边界

- 宿主机仅暴露 `127.0.0.1:8443` 映射到 `web` 容器的 `443` 端口，对应路径 `D01`。
- `db` 与 `objects` 仅挂在 `internal: true` 内部数据网络，不向宿主机暴露端口，且 `web` 容器不加入内部数据网络。
- `api` 容器以 `--workers 1` 单进程启动，避免进程内 `UC-23` 定时采集任务多实例重复触发。
- `deploy/nginx/default.conf` 对 `/api/v1/conversations/` 显式关闭 `proxy_buffering` 与 `proxy_cache`，确保 `D02` 流式 SSE 事件实时透传，且访问日志仅记录无查询参数的 `$uri`，不留存回调授权码或 Cookie。

## 本机启动步骤

1. 复制环境变量模板并填写入本机演示口令：

```sh
cp deploy/.env.example deploy/.env
```

2. 生成受 Git 忽略的本机 TLS 证书：

```sh
./deploy/scripts/gen-dev-cert.sh
```

3. 构建并启动四容器栈：

```sh
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up --build -d
```

4. 验证健康探针与前端入口：

```sh
curl -k https://localhost:8443/api/v1/health
```

在浏览器打开 `https://localhost:8443/portal` 核对公开信息页与登录跳转。

## AI 使用声明

- 工具与用途：Antigravity 基于 Gemini 4 按第 15 周部署图编写 `docker-compose.yml`、Nginx TLS 与 SSE 代理配置、本机证书脚本及本部署说明。
- 人工审定人：待团队评审签字。
