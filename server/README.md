# TV Flash 服务端

FastAPI + SQLite 的 NAS 中继服务：浏览器、电视端均出站连接，由服务端转发快照和遥控指令。

## 本机开发

```bash
cd server
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
TVFLASH_ENV=development uvicorn app.main:app --host 127.0.0.1 --port 8080
```

（PowerShell 先执行 `$env:TVFLASH_ENV="development"`。）未显式设为 `development` 时一律按 production 启动：允许本地 HTTP/WS 和 `admin/admin123` 初始账号仅限显式开发模式。第一次用默认密码登录会强制改密，完成前不能访问设备列表或遥控接口。

本机前端构建：

```bash
cd web
npm run build
```

## 生产部署（Lucky + IPv6）

生产模式要求：

- 公网入口是 **Lucky 强制域名 + IPv6/TCP 16666**；域名配置 AAAA/DDNS。
- Lucky 反向代理到后端 `127.0.0.1:8080`；防火墙只放行 16666，不暴露 8080。
- 公开 CA 证书 SAN 覆盖该域名，Lucky 允许 WebSocket Upgrade，空闲超时大于 30 秒。
- Lucky 传递 `Host`、`X-Forwarded-Proto`、`X-Forwarded-For`。

部署：

```bash
cp .env.example .env
# 修改 .env：强密码、随机 secret、https://域名:16666、Lucky 来源 IP
npm --prefix web run build
docker compose up -d --build
docker compose logs -f tvflash
```

关键环境变量：

| 变量 | 说明 |
|---|---|
| `TVFLASH_ENV` | 必须是 `production` |
| `TVFLASH_SECRET` | 至少 32 字节随机值；更换后所有浏览器登录失效 |
| `TVFLASH_PASSWORD` | 首次建库用强密码；已有库不会因修改此变量而改密，请网页改密 |
| `TVFLASH_ALLOWED_ORIGINS` | 必须精确为 `https://<域名>:16666`，端口不能省略 |
| `TVFLASH_TRUSTED_PROXIES` | **Lucky 连到本服务的来源 IP**，不是客户端 IP；生产启动会校验，compose 同步给 uvicorn |
| `FORWARDED_ALLOW_IPS` | uvicorn 实际使用的受信代理列表，由 compose 自动设为上一项 |
| `TVFLASH_COOKIE_SECURE` | production 必须为 `true` |

生产配置不合格（默认/占位 secret、弱初始密码、HTTP Origin、未配置受信代理）时服务会拒绝启动。`TVFLASH_TRUSTED_PROXIES` 禁止使用 `*`。Docker 发布端口通常对应来源 `172.17.0.1`，若不确定，先查看 Lucky/宿主机连接日志或 Docker 网络配置，不要照抄示例。

如果 Lucky 本身是 Docker 容器，`127.0.0.1:8080` 不能跨容器访问：应删除 compose 的 `ports`、把 Lucky 与 tvflash 加入同一私有 network，并将受信代理 IP 设为 Lucky 在该网络中的地址。不要发布到 `0.0.0.0:8080`。

浏览器访问 `https://<域名>:16666/`，电视端填写 `https://<域名>:16666`，后者实际连接 `wss://<域名>:16666/ws/tv`，令牌放在 `Authorization: Bearer` 请求头。当前过渡版服务端仍临时接受旧 `?token=` 供老电视升级；所有电视升级后必须移除兼容分支。

## 升级现有部署

1. Lucky 先确认 IPv6:16666、证书、WSS Upgrade 正常。
2. 发布本服务端版本，旧电视仍可暂时连接。
3. 构建并覆盖安装新电视 APK；首次启动自动把明文令牌迁移为 Android Keystore 加密。
4. 确认所有电视在线，再用网页“重置令牌”处理疑似泄露或迁移失败的电视。
5. 全部升级后发布移除 query 令牌兼容的收敛版。

浏览器旧会话可能因 secret/认证版本变化失效，重新登录并按提示完成强改密即可。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/login` | `{username,password}`；返回 `must_change_password` |
| GET | `/api/account` | 当前账号状态；刷新页面用 |
| POST | `/api/logout` | 登出 |
| POST | `/api/password` | `{old_password,new_password}`，新密码至少 12 字符 |
| GET | `/api/devices` | 设备列表 |
| POST | `/api/devices` | `{name}` → 一次性返回新令牌 |
| POST | `/api/devices/{id}/token` | 重置令牌，旧连接立即断开 |
| POST | `/api/devices/{id}/kick` | 断开设备 |
| DELETE | `/api/devices/{id}` | 删除并吊销设备 |
| WS | `/ws/web` | 浏览器，cookie + Origin 鉴权 |
| WS | `/ws/tv` | 电视，`Authorization: Bearer <令牌>` |

## 测试

```bash
cd server
python test_smoke.py
python test_auth.py
python -m unittest test_security -v
cd ..
node tools/verify_security_web.mjs   # Node Playwright；默认使用 D:/playwright
```

Android：

```bash
JAVA_HOME="C:\Users\JSWPC2024101201\.jdks\temurin-17.0.12" \
  D:/Android/gradle-8.7/bin/gradle.bat testDebugUnitTest connectedDebugAndroidTest
```

需要服务、电视端同时在线的旧脚本（先网页完成强改密；按实际账号密码设置 `TVFLASH_PASSWORD`，设备 ID 可用 `TVFLASH_DEVICE` 覆盖）：

```bash
python server/test_ws.py
python server/test_refresh.py
python server/test_gesture.py
python server/test_text.py
```

服务端测试用临时 SQLite；生产联调不要复用测试库。真实 Lucky、公网 IPv6、证书、代理后真实 IP 与电视真机后台存活必须按 [部署验证清单](../docs/mvp-verification-checklist.md) 手工验收。

## 目录

- `app/main.py` REST + WebSocket + 鉴权边界
- `app/auth.py` 密码策略、bcrypt、令牌生成
- `app/validation.py` 消息/帧边界校验
- `app/hub.py` 电视连接、浏览器订阅和中继
- `app/config.py` 开发/生产配置与启动校验
