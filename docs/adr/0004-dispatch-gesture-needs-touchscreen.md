# dispatchGesture 需要设备存在触摸屏

## 背景
遥控采用「看快照点坐标」范式：浏览器把画面点击换算成归一化坐标，电视端用 `AccessibilityService.dispatchGesture` 注入点按/滑动。

在调试用模拟器上发现：TV 设备定义（`tv_1080p`，`hw.screen=no-touch`）下，`dispatchGesture` 返回 `true`（已排队），但完成回调报 **gesture CANCELLED**，界面无任何响应；系统输入设备列表中也只有电源键和键盘，没有任何 `ABS_MT` 触摸能力。改用带触摸屏的设备定义（`pixel_4`，`hw.screen=multi-touch`）后同一代码手势正常完成并精准命中。

## 决定
1. 坐标注入链路（点按/滑动）**依赖设备存在触摸屏输入设备**；无触摸屏设备上无障碍手势会被系统取消。
2. 归一化坐标换算必须使用**真实屏幕尺寸**（`WindowManager.maximumWindowMetrics.bounds`，含系统栏），不能用 `resources.displayMetrics`（会扣掉导航栏，与整屏截图坐标系不一致，导致点击偏移）。
3. 模拟器开发必须使用**带触摸屏的设备定义**（如 `pixel_4`）；TV 定义只能验证布局。

## 后果与风险
- **最大风险：电视真机可能没有触摸屏**（电视/盒子通常无触摸面板）。若真机 `getevent -pl` 中没有 `ABS_MT`，则"点坐标"方案在真机上不可用，需要备选注入方案（如无障碍节点 `ACTION_CLICK`，依赖 UI 树暴露可点节点；或 root/厂商能力）。
- 该风险不可从代码消除，**必须在真机验证清单最前面检查**（见 `docs/mvp-verification-checklist.md` 的"触摸屏检查"项）。
- 若真机无触摸屏，本项目的核心交互需要重新设计（这将触发新的 ADR）。
