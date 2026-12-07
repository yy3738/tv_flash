# 打磨批次 2：竖屏适配 / 文字输入 / 知情断开 / 验证脚本 设计

| 项目 | 内容 |
|------|------|
| 文档版本 | v1.0（待确认） |
| 创建日期 | 2026-12-03 |
| 文档状态 | 草稿 |
| 范围 | 手机竖屏适配、文字输入、电视端知情+一键断开、真机验证一键脚本 |

---

## 一、手机竖屏适配

**目标**：手机浏览器（主使用场景）竖屏下，设备列表不挤占画面，遥控页占满屏幕。

| 项 | 设计 |
|---|---|
| 断点 | `max-width: 768px` 视为手机（`matchMedia` + resize 监听，composable `useIsMobile`） |
| 布局（手机） | 顶部 AppBar：标题 + ☰ 抽屉按钮 + 登出/改密入口；设备列表进 **el-drawer**（左侧滑出，选中设备后自动关闭）；主区全宽遥控页 |
| 布局（桌面） | 保持不变（aside + main） |
| 高度 | 用 `100dvh`（动态视口，规避手机浏览器地址栏伸缩导致的滚动） |
| 工具栏 | `flex-wrap` 已具备；手机端按钮用 `size=small`、必要时隐藏文字保留图标（本批先保留文字，观察） |
| 空态 | 未选设备时手机端直接显示抽屉引导 |

**验证**：DevTools 设备模拟（375×812）+ 真手机浏览器。

## 二、文字输入

**目标**：给被控端当前聚焦的输入框写入文字（搜索、账号、密码等）。

### 链路

```
Web「输入」弹窗 → {type:"text", value} → NAS 转发 → TV:
  rootInActiveWindow.findFocus(FOCUS_INPUT) → ACTION_SET_TEXT
```

| 端 | 改动 |
|---|---|
| Web | 工具栏加「输入」按钮 → el-dialog（textarea + 复选框"提交后按回车"）→ 发送 → 补帧 |
| 服务端 | `_FORWARD_KEYS` 增加 `value`、`enter` |
| 电视端 | `TvClient` 增加 `"text"` 分支 → `ScreenCaptureService.inputText(value, enter)` |

### 电视端实现

```kotlin
fun inputText(text: String, enter: Boolean): Boolean {
    val root = rootInActiveWindow ?: return false
    val node = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return false
    if (!node.isEditable) return false
    val args = Bundle().apply {
        putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
    }
    val ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
    if (ok && enter) node.performAction(AccessibilityNodeInfo.ACTION_IME_ENTER)
    return ok
}
```

### 使用流程与风险

- 流程：**先在被控端点一下输入框（聚焦）**，再在网页「输入」发送；
- 中文无 IME 问题（直接 SET_TEXT）；
- **风险**：焦点节点拿不到（键盘未弹/焦点变化）、自定义输入框不支持 SET_TEXT。需模拟器 + 真机验证；失败时返回 false 并提示"请先点击输入框"。

**验证**：模拟器设置页搜索框、桌面搜索、浏览器地址栏。

## 三、电视端知情 + 一键断开

| 项 | 设计 |
|---|---|
| 通知文案 | 随连接状态更新："待机（未连接）" / "已连接 NAS，可被远程协助" / "已断开协助中" |
| 通知按钮 | 「断开协助」→ `PendingIntent.getService(KeepAliveService, ACTION_DISCONNECT)` |
| 断开行为 | `TvClient.disconnectPermanently()`：关闭 WS、**停止自动重连**、状态"已断开协助"；通知刷新 |
| 恢复 | App 内点「保存并连接」或重开 App（onCreate 自动拉起）即恢复 |
| 状态同步 | `ConnectionState` 增加监听回调，`KeepAliveService` 收到后 `NotificationManager.notify` 刷新同一 id |

**验证**：模拟器下拉通知 → 点「断开协助」→ 网页变离线 → App 点保存恢复。

## 四、真机验证一键脚本

**文件**：`tools/verify_device.ps1`（纯 PowerShell，零依赖，可选 `-Serial` / `-Install`）

**检查项与输出**（PASS / FAIL / INFO 汇总表）：

| # | 检查 | 方法 | 判定 |
|---|---|---|---|
| 1 | 设备连接 | `adb devices` | 有设备 |
| 2 | 系统版本 | `getprop ro.build.version.sdk / release / manufacturer / model` | 记录（需 ≥28，推荐 30） |
| 3 | **触摸屏**（ADR-0004 生死项） | `getevent -pl` 含 `ABS_MT`；`pm list features` 含 `android.hardware.touchscreen` | PASS=有触摸屏 |
| 4 | APK 是否安装 | `pm path com.tvflash.remote` | INFO |
| 5 | 无障碍是否启用 | `settings get secure enabled_accessibility_services` | PASS=含本服务 |
| 6 | 屏幕参数 | `wm size` / `wm density` | INFO |
| 7 | 后台/自启白名单 | 按厂商（TCL/海信）输出手动设置路径指引 | INFO（无法自动检测） |
| 8 | `-Install` 时 | `adb install -r app-debug.apk` | PASS |

**验证**：先对模拟器 `emulator-5556` 跑一遍（等价真机流程）。

## 五、任务拆分

| # | 任务 | 文件 |
|---|---|---|
| 1 | `useIsMobile` + AppBar/Drawer 布局 + 100dvh | `web/src/App.vue`、`src/composables/useIsMobile.js`（新增）、`Remote.vue` 微调 |
| 2 | 文字输入（Web 弹窗 + 转发白名单 + TV SET_TEXT） | `Remote.vue`、`server/app/main.py`、`TvClient.kt`、`ScreenCaptureService.kt` |
| 3 | 通知状态 + 断开按钮 + disconnectPermanently | `KeepAliveService.kt`、`TvClient.kt`、`ConnectionState.kt` |
| 4 | 验证脚本 | `tools/verify_device.ps1`（新增） |
| 5 | 构建 + 模拟器端全链路验证（含模拟器=准真机跑脚本） | — |

## 六、实施记录（2026-12-04 ~ 12-07）

1. **无障碍必须声明 `android:canRetrieveWindowContent="true"`**：否则 `rootInActiveWindow` 返回 null，文字输入静默失效（截图/手势不受影响，问题很隐蔽）。已加入 `accessibility_service_config.xml`。
2. `AccessibilityNodeInfo.ACTION_IME_ENTER` 在编译桩解析失败，改用数值 `0x01000000`（API 30 同一动作）。
3. "断开协助"通知文案被异步 `onClosed` 覆盖为"3s 后重连"——已按 `manualClose` 分支修正为"已断开协助"（实际本就未重连）。
4. 进入遥控页自动截首帧（`session_state=active` 时），不再黑屏等待手动点。
5. PowerShell 5.1 脚本必须 UTF-8 **带 BOM**，否则中文乱码导致语法错误（`verify_device.ps1` 已转 BOM）。

**验证结果**：文字输入成功写入设置搜索框（中文"hello 测试"）；点「断开协助」→ online=0 且 6s 后仍 0（不重连），App 保存 → online=1；`verify_device.ps1` 全绿（触摸屏/无障碍/API 30）；Playwright 375×812 与 1280 宽断言（手机 aside=0/topbar=1、桌面反之）+ 截图确认，遥控页自动出画面。
