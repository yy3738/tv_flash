# CLAUDE.md

本文件为 Claude Code（claude.ai/code）在本仓库工作时提供指引。

## 项目

异地远程协助电视的**自用工具**：帮助者通过**浏览器**访问自建 NAS 的 Web 页面，查看被协助者 Android 电视的屏幕快照并点按遥控。三端：

- **电视端**（`app/`，Kotlin）：常驻 App，无障碍截图/注入，开机自启，出站连 NAS
- **NAS 服务端**（`server/`，Python/FastAPI）：单账号登录、设备令牌、WebSocket 中继、SQLite
- **Web 前端**（`web/`，Vue3 + Element Plus）：登录、设备列表（含删除）、遥控页（快照 + 低帧率自动刷新 + 点按）

认证：浏览器账号密码（单账号/家庭，开发默认 `admin/admin123`，首次登录强制改强密码）；电视端首次配置 NAS 地址 + 设备令牌，令牌以 Bearer 请求头认证并加密保存在 Android Keystore；**无配对码**。

详见 [CONTEXT.md](CONTEXT.md) 词汇表、[docs/adr/](docs/adr/) 决策、[docs/design/](docs/design/) 设计文档。

## 技术栈

| 端 | 技术 |
|---|---|
| 电视端 | Kotlin 原生（刻意无 AndroidX/Compose），OkHttp WebSocket；compileSdk 34 / minSdk 24 / targetSdk 30 |
| NAS 服务端 | Python 3.11+ / FastAPI / uvicorn / bcrypt / itsdangerous(session) / SQLite（标准库） |
| Web 前端 | Vue 3 + Vite + Element Plus（无 TS、无 router，单页状态切换） |

## 构建与运行

### NAS 服务端

```bash
cd server
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
TVFLASH_ENV=development uvicorn app.main:app --host 127.0.0.1 --port 8080
```

- 未显式设 `TVFLASH_ENV=development` 时按 production 启动，必须配强初始密码、随机 secret、HTTPS Origin 和 Lucky 受信代理，详见 [server/README.md](server/README.md) 与 [security-hardening-design.md](docs/design/security-hardening-design.md)
- 首次启动自动建库并初始化账号（环境变量 `TVFLASH_ADMIN` / `TVFLASH_PASSWORD` / `TVFLASH_SECRET` / `TVFLASH_DATA` 覆盖）；已有库改密必须在网页完成
- 创建电视设备令牌：`python -m app.make_device "客厅电视"`，或网页添加/重置（明文仅显示一次）
- Web 构建产物放 `server/web_dist/`（`npm run build` 自动输出到此），由 FastAPI 托管 `/`

### Web 前端

```bash
cd web
npm install --registry=https://registry.npmmirror.com
npm run dev        # 开发（/api 与 /ws 代理到 127.0.0.1:8080）
npm run build      # 产物 → ../server/web_dist
```

### 电视端

Git Bash（Windows 程序需 `MSYS_NO_PATHCONV=1`）：

```bash
export JAVA_HOME="C:\Users\JSWPC2024101201\.jdks\temurin-17.0.12" MSYS_NO_PATHCONV=1
D:/Android/gradle-8.7/bin/gradle.bat assembleDebug
```

产物 `app/build/outputs/apk/debug/app-debug.apk`；`adb install -r` 后：开无障碍 → 填 NAS 地址+令牌 → 点「保存并连接」。令牌输入框遮罩显示，已保存时留空保持不变；覆盖升级会一次性迁移旧明文令牌，release 仅允许 HTTPS，debug 保留本地 HTTP。

## 本机模拟器（重要坑，已踩过）

- AVD `tv30c`（**pixel_4 设备定义，带触摸屏**）。旧的 `tv30` 用 TV 定义 `tv_1080p`，**无触摸屏**，`dispatchGesture` 会全部 CANCELLED，只能验布局不能验遥控（见 ADR-0004）
- 镜像 `system-images;android-30;google_apis;x86_64`
- 加速驱动已装 **AEHD**（`extras;google;Android_Emulator_Hypervisor_Driver`，需管理员运行 silent_install.bat）
- **必须用 ANGLE + 禁用 Vulkan 启动**，否则 Intel 核显上窗口反复卡死（Vulkan 是元凶，swiftshader 又慢到开不了机）：

```
emulator -avd tv30c -port 5556 -no-snapshot-load -no-boot-anim -gpu angle_indirect -feature -Vulkan
```

- AVD 已调为 1280x720 / 2G RAM / 无设备边框（`~/.android/avd/tv30c.avd/config.ini`）
- 模拟器访问宿主机服务：`adb reverse tcp:8080 tcp:8080`，电视端地址填 `http://127.0.0.1:8080`
- adb 开无障碍：`settings put secure enabled_accessibility_services com.tvflash.remote/com.tvflash.remote.ScreenCaptureService` + `accessibility_enabled 1`
- 注意：`pm clear` 会重置无障碍且可能留下"崩溃标记"（dumpsys accessibility 可见 Crashed services），需**冷启动模拟器**清除；**不要用 guest reboot**（会卡死 system），要重启就杀进程冷启动

## 代码结构

```
app/  电视端
  MainActivity.kt            配置界面（地址/令牌、本地截图测试、状态每秒刷新）
  ScreenCaptureService.kt    无障碍：takeScreenshot / dispatchGesture / performGlobalAction
  TvClient.kt                WS 客户端：Bearer、指令边界校验、快照缩放(≤1280)+q70、1s 排队钳制、断线 3s 重连
  CredentialStore.kt         Android Keystore AES/GCM 令牌存储与旧明文迁移
  KeepAliveService.kt        前台服务，持有 TvClient
  BootReceiver.kt            BOOT_COMPLETED 自启
  ConnectionState.kt         连接状态（Activity 每秒轮询显示）
server/  NAS 服务端
  app/main.py                FastAPI：REST(/api/*) + WS(/ws/web, /ws/tv) + 鉴权/Origin/归属校验
  app/hub.py                 tv 连接表 + 浏览器订阅表 + 双向转发
  app/validation.py          帧大小、坐标、手势、文本和限流校验
  app/auth.py / db.py / config.py / make_device.py
  test_security.py           安全边界与 WebSocket 集成测试
web/  Web 前端
  src/views/Remote.vue       遥控页：自动刷新（串行循环/操作补帧/暂停恢复）、点按、系统键
  src/views/Devices.vue      设备列表（删除、重置令牌）
  src/views/ChangePassword.vue  强密码修改与首次登录强制改密
  src/views/Login.vue        登录
  src/ws.js                  WebSocket 封装（指数退避重连，认证失效停止）
  src/api.js                 REST 封装
```

## 关键约束（重要）

- **坐标归一化（0~1）跨端传输**；电视端必须用**真实屏幕尺寸**（`WindowManager` bounds，含系统栏）换算，勿用 `resources.displayMetrics`（扣系统栏会偏移），绝不允许传绝对像素
- **`dispatchGesture` 需要设备有触摸屏**：模拟器必须用像素类设备定义（pixel_4）；**电视真机可能没有触摸屏**（真机必验，见 ADR-0004）
- 无障碍配置必须保留 `android:canRetrieveWindowContent="true"`（文字输入依赖 `rootInActiveWindow`；去掉后返回 null、功能静默失效）
- **截图与注入依赖无障碍服务**（takeScreenshot 需 API 30、dispatchGesture 需 API 24），一次启用重启仍有效；不要改用 MediaProjection（每次重启要授权，见 ADR-0003）
- **无 root 无法给第三方 App 注入方向键**，遥控 = 看快照点坐标 + 全局键（返回/主页/音量）
- 快照在电视端**缩放 ≤1280、WebP q70**，并按 **~1 秒间隔排队钳制**（Android 无障碍截图有约 1s 最小间隔，过密报错码 3；密集请求排队延迟执行、不丢弃）；前端慢刷为**串行循环**，流量约 10~30KB/s，帧率上限约 **1 FPS**（真机略快，实时流需换 MediaProjection）
- 电视端 WS **断线 3s 自动重连**、Web WS 指数退避重连 —— 自用稳定性关键，别删
- 电源真关机/开机做不到，只能熄屏/待机
- 网络：两端出站连 NAS 中继，**不做 P2P**（ADR-0002）；生产为 **IPv6 + Lucky 强制域名 TCP 16666**，HTTPS/WSS 共用入口，后端 8080 仅回环/私网可达，不暴露公网；release 电视端禁明文，debug 保留局域网 HTTP 调试
- **安全边界**：生产拒绝默认/占位 secret 和弱密码；首登强制改密；`/ws/web` Origin 精确匹配；电视令牌只走 `Authorization: Bearer`（旧 `?token=` 仅过渡兼容）；设备操作按 `account_id` 授权；帧大小/坐标/文本/系统键必须校验；Cookie `HttpOnly; Secure; SameSite=Lax`
- **电视令牌**：Android Keystore AES/GCM，应用禁止备份；旧明文迁移后删除，损坏密文必须提示重配、绝不回退明文；401/403 或 WS 4401/4403 停止自动重连，普通断网仍 3 秒重试
- 目标设备 TCL 75V68M pro（Android 11/API 30）+ 海信；**真机尚未验证**（无障碍/自启/后台存活/4K 缩放），落地前必须跑 [docs/mvp-verification-checklist.md](docs/mvp-verification-checklist.md)

## 工作偏好

- **优先复用开源**，没有再自研（用户明确要求）
- 自用工具：KISS、少依赖、自托管（NAS）
- 设计先行：新功能先出设计文档（`docs/design/`）经用户确认再实现

## 工具箱

- `tools/verify_device.ps1` — 真机/模拟器一键体检（触摸屏/无障碍/API/白名单指引），支持 `-Serial`、`-Install`；**脚本须 UTF-8 BOM**（PS5.1）
- `tools/verify_mobile.py` — Playwright 响应式布局冒烟（375/1280 两档 + 截图）
- `tools/verify_security_web.mjs` — Node Playwright 强改密、令牌重置、旧密码失效和移动端安全页验收（默认复用 `D:/playwright`，可用 `PLAYWRIGHT_MODULE` 覆盖）
- `server/test_security.py` — 强密码、生产配置、Bearer、Origin、归属、令牌重置、帧/限流边界
- `server/test_smoke.py / test_ws.py / test_refresh.py / test_auth.py / test_gesture.py / test_text.py` — 服务端与链路测试

## 参考文档

- [CONTEXT.md](CONTEXT.md) — 领域词汇表（帮助者/被协助端/设备令牌/会话/快照/慢刷/归一化坐标/中继）
- [docs/adr/](docs/adr/) — 架构决策（截图非实时流 / NAS 中继 / 无障碍基础）
- [docs/design/TECH_DESIGN.md](docs/design/TECH_DESIGN.md) — 整体技术方案
- [docs/design/auto-refresh-design.md](docs/design/auto-refresh-design.md) — 低帧率慢刷设计
- [docs/design/security-hardening-design.md](docs/design/security-hardening-design.md) — 令牌、密码、Lucky HTTPS/WSS 与 IPv6 安全设计
- [docs/mvp-verification-checklist.md](docs/mvp-verification-checklist.md) — 真机五连验证清单
- [server/README.md](server/README.md) — 服务端运行、Lucky/IPv6 部署与测试
