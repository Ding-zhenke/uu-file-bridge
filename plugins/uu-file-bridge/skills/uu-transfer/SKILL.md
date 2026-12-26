---
name: uu-transfer
description: 复用网易 UU 远程 Windows 登录，向指定电脑发送文件或目录、从远端取回结果、查询设备、检查双端直连条件，或在 TYTY 开启时诊断 UU 应用级隔离。适用于跨电脑复制仿真输入、取回和校验文件。
---

# UU 文件互传

普通复制直接使用下方文件传输流程。默认只检查本机，保留远端现有网络设置。两台电脑可分别使用同一套本机规则。发起端会自动读取已安装的规则，缺失时提示一次并停止。日常收发禁止自动提权、启动临时诊断或重复请求确认。仅在专门要求配置或撤销规则且已有管理员权限时使用 `local-policy install` 或 `local-policy remove`。只有明确要求核验远端网络时才加 `--check-peer`。

## 调用入口

优先使用 Codex 运行环境中的 PowerShell 7（`pwsh.exe`）。当前会话已是 PowerShell 7 时直接使用。在 Windows PowerShell 5.1 中先用 `Get-Command pwsh.exe -ErrorAction SilentlyContinue` 检查是否有 PowerShell 7。有则使用它打开独立的后台命令进程，在同一进程完成导入和调用。只有本机允许加载本地模块时才使用 5.1。如果没有允许加载模块的 PowerShell 主机，报告具体运行环境问题，保留系统策略和已安装的插件。

在当前技能目录的 PowerShell 会话先执行 `Import-Module .\scripts\UUFileBridge.psm1 -Force`，再调用 `Invoke-UUBridge`。从其他目录调用时，用此技能所在目录拼出模块绝对路径。使用当前安装版本的模块，保留现有运行环境和本机设置。

## 应用级隔离诊断

用户要求核查 TYTY 共存或代理隔离时，从本技能目录执行 `Invoke-UUBridge route-check`。默认只做本地预检。查看 `stage=checked`、`activated=false` 和 `planned_filters`。此命令独立于收发流程。

只有用户明确同意本机临时过滤及 Windows 权限提示时，才加 `--activate --device "设备全名"`。只在获准核查远端配置时再加 `--peer`，该操作通过 UU 临时终端读取远端代理和权限快照。远端没有提权或部署操作。检查本机 `samples`、`uu_proxy_connections`、`other_proxy_processes`、`settings_unchanged` 和 `filter_closed`。单次远端快照和本机的连续采样分别报告。用户要求避免权限弹窗时保持默认预检，遇到取消立即停止。禁止自动将诊断结果当成收发授权或双端实传回执。

## 文件传输

首次运行请用 PowerShell 入口 Invoke-UUBridge doctor 自动建立本机隔离环境。用户选择纯终端时，在 push 或 pull 后使用 --terminal --resume。该模式不生成 ZIP，无需展开 UU 主窗口。中断后核对会话和目标状态，再运行相同参数，逐文件核对已接收前缀后续传。不要覆盖已有目标。纯终端续传与 --check-peer 互斥。

准备回执超时时由插件在同一会话内自动重读，最多额外两次。查看 preparation_receipt_retries 和 preparation_action。不要从外层重跑整个传输命令。

开窗保护由插件自动启动。不要通过切走用户前台、全局按键或移动鼠标来配合。自动复用面板时，核对 `panel_guard=released` 与 `session_panel_activations=0`。核对 `panel.guardBeforeVisible`、`uu_activation_events` 和 `panel.uuForegroundSamples`，区分打开前已保护和显示后才生效。若 `receipt.recovered=true`，说明插件已自动重读接收端并恢复校验，保留现有交付。若回执仍缺失，先核对目标文件，禁止自动重发。

从本技能目录调用 `Invoke-UUBridge`。复用已登录的 UU 客户端。push 和 pull 默认走原生高速模式。用户给出设备、源路径和接收目录后直接执行，不要求提供窗口编号或预先开窗。后台互传使用 `--native-background --restore-panel`，自动匹配目标设备唯一的独立文件面板，按需不激活还原该面板。用户要求文件面板保持最小化时省略还原选项。已有面板须在后台、队列为空或只含已完成的插件任务，结束后保留。未找到时从后台 UU 主页打开独立面板。使用 `--restore-panel` 时，如主页最小化且能唯一匹配设备，插件会保持主页最小化。允许首次开窗短暂激活一次，自动等待同一面板回到后台并复核身份。后续收发都保留并复用这个面板，不要在方向切换时手动关闭重开。已有后台传输授权时，不重复要求用户确认常规选设备或开窗操作。当前用户的远控画面可以在前台，禁止操作远控窗口。设备重名、窗口身份存疑、目标文件面板在前台或另有任务时停止。仅向指定窗口定向发送消息，严禁抢鼠标、全局输入、激活窗口或自动降级。只有用户明确要求纯终端时，才在 push 或 pull 后添加 `--terminal --resume`。

1. 先运行 `doctor`，核对官方签名和 `logged_in=true`。禁止替用户登录、提取凭据、切换账号或调用其他客户端。本机 UU 包括日志须绕开 TYTY。检测到 UU 进入代理或本机检查失败时停止，报告原因，保留系统代理和其他程序设置。
2. 明确要求列举时才运行 `devices`。已给出目标时直接运行 `plan --device "名称或 ID 或已配置别名"` 检查唯一在线目标。不得推测简称、默认目标或账号。仅从当前账号实时返回的列表选择目标，别名也要复核。仅显示用户要求的设备，禁止把设备名、ID、私人路径、别名或回执写进包、示例、测试和版本记录。
3. 确定方向、源绝对路径、接收端已有目录。保留源名称，重名停止。源文件夹包含隐藏文件，确认范围再操作。仅复制用户指定的数据。
4. 发出 `push --device "目标" --source "D:\输入\案例" --dest "E:\接收"` 或取回 `pull --device "来源" --source "E:\输出\结果.csv" --dest "D:\接收"`。每次只执行一项，给外层命令预留打包、传输和校验时间。进程仍在运行时轮询同一任务。
5. 读取 JSON。核对默认 `transport=uu-native-background`、`panel.panelAction`（opened 为新开，bound 为绑定）、`panel.homeKeptMinimized`、`panel.newPanel`、`panel.openingActivationEvents`（仅首次允许一次）、`panel.uuActivationEvents`（传输时应为零）、`panel.uuForegroundSamples`、`panel.cursorChanges`，或显式指定的 `transport=uu-terminal` 和远端监控清理状态，以 `ok`、`stage=verified`、`receipt.verified` 为成功条件。报告接收路径、文件数、校验、直连采样状态和清理异常。`seconds` 在高速模式计发送到队列完成的时间，另报告实际总耗时。检查 `panel.panelForegroundSamples`，已提交时须先核对原生任务再决定重试。即使退出异常也检查回执，已落盘或状态未知时先核对，避免重发。保留源文件和用户任务历史。
6. 无论成功、失败还是中断，都核对作业释放状态。使用 `--restore-panel` 或复用面板时确认 `panel_release=preserved`，其他单次新开时确认 `panel_release=closed`，两种模式均检查 `terminal_release=closed` 和 `disconnected=true`，再确认 `route.policy=direct-only`、`route.alert=false`。仅在启用 `--check-peer` 时核对 `peer_route.samples>0` 和 `peer_monitor_closed=true`。交付通过而断开未确认时分别报告，检查本任务的队列与终端，避免重发文件、切断用户其他连接或退出账号。
7. 仿真任务仅完成获准的文件准备或结果回传。后续工具可读取已校验的回执，求解和远程执行另行授权。

更多说明见仓库 README.md。
