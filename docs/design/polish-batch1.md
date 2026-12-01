# 打磨批次 1：触摸手势 / 安全账号 / Docker 部署 设计

| 项目 | 内容 |
|------|------|
| 文档版本 | v1.0（待确认） |
| 创建日期 | 2026-11-26 |
| 文档状态 | 草稿 |
| 范围 | 触摸手势（滑动+长按）、快照 WebP 化、登录限流+修改密码、Docker 化部署 |

---

## 一、触摸手势：滑动 + 长按

### 1.1 Web 端（web/src/views/Remote.vue 画面区）

用 **Pointer Events**（统一鼠标与触摸）实现三合一手势：

| 手势 | 判定 | 动作 |
|---|---|---|
| 点按 | 按下→抬起，位移 < 阈值 | `tap(x, y, 80)` |
| 滑动 | 位移 ≥ 阈值（屏宽 2%）后抬起 | `swipe(x0, y0, x1, y1, 实际耗时ms)` |
| 长按 | 按下 600ms 未移动 | 发送 `tap(x, y, 600)`，本次抬起忽略 |

细节：
- 坐标全部相对 `<img>` 归一化（沿用现有换算）；
- 画面容器加 `touch-action: none`，避免浏览器把拖拽当成页面滚动/缩放；
- 滑动/长按后同样 `snapshotNow()` 补帧；
- 服务端**零改动**（`_FORWARD_KEYS` 已含 `durationMs`）。

### 1.2 电视端

| 项 | 改动 |
|---|---|
| `tap` 指令 | 支持可选 `durationMs`（默认 80；长按传 600），`dispatchGesture` stroke 时长随之 |
| `swipe` 指令 | 已支持，不动 |

### 1.3 快照 WebP 化（顺手）

- 电视端压缩改 **WebP 有损 q70**（API 30 用 `WEBP_LOSSY`，低版本回退 `WEBP`）；同画质帧体积再降 ~30%；
- **二进制帧头扩一位**：`[0x01][format][data]`，format：`0x01`=JPEG、`0x02`=WebP —— 前向兼容，浏览器按 format 选 mime 解码；
- `Remote.vue` 与压测脚本同步适配（帧长度 +2，不影响统计逻辑）。

---

## 二、登录限流 + 修改密码

### 2.1 登录限流（server/app/main.py）

- 进程内固定窗口计数：`{client_ip: (失败次数, 窗口起始时间)}`；
- 同一 IP **1 分钟内失败 ≥5 次** → 返回 `429 Too Many Requests`，窗口结束自动解除；
- 登录成功清零该 IP 计数；
- 自用单实例部署，内存计数即可（无需 Redis）。

### 2.2 修改密码

| 项 | 设计 |
|---|---|
| API | `POST /api/password`，body `{old_password, new_password}`，需登录态；校验旧密码 + 新密码 ≥6 位，bcrypt 更新 |
| Web 入口 | 设备列表头部「改密」按钮 → 弹窗（旧密码/新密码/确认新密码），成功后提示保持当前登录态 |

---

## 三、Docker 化部署（NAS）

### 3.1 产物

| 文件 | 内容 |
|---|---|
| `server/Dockerfile` | `python:3.12-slim`；装 requirements；`COPY app/ web_dist/`；`ENV TVFLASH_DATA=/data`；`VOLUME /data`；CMD uvicorn |
| `server/.dockerignore` | 排除 `.venv/ data/ __pycache__/ *.db` |
| `docker-compose.yml`（仓库根） | `tvflash` 服务：`8080:8080`、卷 `./data:/data`、环境变量注入 SECRET/账号、`restart: unless-stopped` |
| `Caddyfile.example` | 可选：域名 + 自动 HTTPS + 反代（含 WebSocket），内网/ZeroTier 直连 HTTP 可不用 |

### 3.2 构建流程

```
npm run build（产出 server/web_dist）→ docker compose up -d --build
```

### 3.3 验证

本机 `docker build` + `docker run` + `curl http://127.0.0.1:8080/api/devices`（401=正常）；浏览器登录走一遍。NAS 上部署由用户按 README 执行。

---

## 四、任务拆分

| # | 任务 | 文件 |
|---|---|---|
| 1 | 电视端：tap 支持时长 + WebP 帧头 | `TvClient.kt`、`ScreenCaptureService.kt` |
| 2 | Web：pointer 三合一手势 | `web/src/views/Remote.vue` |
| 3 | 服务端：登录限流 + 改密 API | `server/app/main.py`、`auth.py` |
| 4 | Web：改密弹窗 | `web/src/views/Devices.vue`、`src/api.js` |
| 5 | Docker：Dockerfile / compose / Caddyfile 示例 / .dockerignore | `server/`、仓库根 |
| 6 | 构建 + 重装 + 压测回归（test_refresh）+ 手动手势验证 | — |

## 五、实施记录（2026-11-30）

1. **注入自愈缺口**：进程被系统回收后，无障碍服务由系统自动重绑，但 WS 连接不会恢复（表现为 tap/swipe 全部 offline 而 back 键可用）。已在 `ScreenCaptureService.onServiceConnected` 中拉起 `KeepAliveService`，并在 `MainActivity.onCreate` 自动恢复连接。
2. **坐标换算错误**：`resources.displayMetrics` 不含系统栏（手机形态 1280x656），与整屏截图（1280x720）坐标系不一致，点击偏 40px。已改用 `WindowManager` 真实屏幕尺寸。
3. **模拟器无触摸屏**：TV 设备定义（`tv_1080p`）下 `dispatchGesture` 全部 CANCELLED；改用 `pixel_4` 定义（`hw.screen=multi-touch`）后正常（ADR-0004）。**真机电视可能同样无触摸屏，必须真机验证**。

验证结果：tap 精准进入 Network & internet 子页；swipe 列表滚动生效；慢刷 10/10 帧（WebP 均 11.5KB）；AUTH（限流 429 / 改密全流程）通过。
