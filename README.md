# UU File Bridge

**让 Codex 通过已登录的网易 UU 远程，在两台 Windows 电脑之间双向收发文件和文件夹。**

告诉 Codex 要传什么、传到哪台设备、放在哪个目录。插件从当前 UU 账号的设备列表中核对目标，调用 UU 原生文件传输功能，在接收端校验内容，最后关闭本次专用连接。

[安装与升级](#安装与升级) · [网络检查](#网络检查) · [结果与排错](#结果与排错)

Windows x64 · 推荐 PowerShell 7 · Python 3.9+ · 独立社区项目，与网易无隶属关系

## 在 Codex 中使用

下面用虚构设备名「实验机」演示。使用时请替换成你自己 UU 账号中的完整设备名和实际路径。

**先检查在线状态**

> 用 $uu-transfer 看一下实验机是否在线，先只检查。

**发送整个文件夹**

> 把本机 `D:\示例\波导案例` 发到实验机的 `E:\收件`。传完告诉我有几个文件、校验是否通过、连接是否关闭。

**取回单个文件**

> 从实验机取回 `E:\结果\曲线.csv` 到本机 `D:\回传`，保留远端原件。

接收路径填写**已经存在的父目录**。第三个例子会生成 `D:\回传\曲线.csv`。源名称保持不变，遇到同名文件或文件夹时停止。文件夹内的隐藏文件和空目录会一起复制。复制正在编辑的工程前，先保存并停止写入。

## 0.8.7 原生后台互传

直接说明设备名、源路径和目标目录即可。插件会按设备名查找独立文件面板，检查远端标题、双栏控件和任务队列。后台面板为空或只含本插件已完成的任务时，可以接着反向传输。远控画面和文件面板按窗口分别识别。无需提供窗口编号。

准备阶段读取回执超时时，插件在原会话内分别等待 1 秒、3 秒，最多额外重读两次缓存。已读取的片段会保留，重试从缺失位置继续。插件核对完整回执摘要、请求标识、动作和任务编号。此过程复用原暂存包，不会重新打包、打开面板或发送文件。恢复失败时会尝试回滚暂存并报告结果。

连续收发请使用 `--native-background --restore-panel`。插件会保留本次打开的专用文件面板，后续推送和取回都自动复用它。主页最小化时，插件根据设备名和控件位置操作文件入口，保持主页最小化。已最小化的文件面板可以在后台还原。复用时，插件在连接前核验独立面板并将它置底，保持防激活设置直到校验、清理与辅助连接关闭。回执中 `session_panel_activations` 记录这段时间内目标面板的前台激活次数。清理回执超时时仅重试一次同一任务的清理，不重发文件。

UU 可能在新建面板时短暂切到前台一次。插件会暂停操作，最多等待 20 秒，待同一面板连续处于后台 3 秒后再核对身份和队列。若反复激活、出现其他任务或匹配不唯一，插件停止提交。手动关闭面板或重启 UU 后，下次需要重新开窗。

## 运行环境

推荐使用 Codex 自带的 PowerShell 7（`pwsh.exe`）。用 `$PSVersionTable.PSVersion` 查看当前版本。Windows PowerShell 5.1 只有在本机策略允许加载本地模块时才能运行插件。如果提示脚本执行受限，请检查可用的 PowerShell 主机和组织策略。安装状态由 `codex plugin list -m uu-file-bridge-local --json` 确认，切换主机无需重新安装插件。

在各台 Windows 电脑上使用各自已登录的 UU。首次运行 `Invoke-UUBridge` 会探测 Codex 自带 Python 或本机 Python，在当前用户目录建独立环境并下载两个依赖。无需共享账号凭据、修改全局 PATH 或在远端安装常驻服务。依赖下载需要联网，文件内容只经过 UU。

以下命令从插件根目录执行。源码仓库中的插件根目录为 `plugins/uu-file-bridge`。先用小文件验证收发。两端互换时，在新的发起端重新运行 doctor 和 plan。

```powershell
Import-Module .\skills\uu-transfer\scripts\UUFileBridge.psm1 -Force
Invoke-UUBridge doctor
Invoke-UUBridge plan --device "实验机"
Invoke-UUBridge pull --native-background --restore-panel --device "实验机" --source "E:\结果\曲线.csv" --dest "D:\回传"
Invoke-UUBridge push --native-background --restore-panel --device "实验机" --source "D:\资料" --dest "E:\收件"
```

仅在指定纯终端模式时使用 --terminal --resume。纯终端续传无需展开 UU 窗口。接收端按内容清单生成专用 .uu- 目录。再次运行原命令时，先核对已落盘数据与源端前缀的 SHA-256，再从下一字节继续。空目录和隐藏文件随目录复制。整树校验后才改为目标名称。已有同名目标、源内容变化、校验冲突、代理检查异常或会话释放无法确认时应先排查。不要手动合并不同的暂存目录。每次命令最多尝试五次连接，默认超时 3600 秒，可指定 --timeout 86400。与 --check-peer 不能同时使用。UU 终端输出速度和稳定性取决于客户端与网络，大文件可能耗时很长。

## 常见场景

| 使用场景 | 插件行为 |
| --- | --- |
| 用户正在操作其他应用 | 请求打开 UU 传输面板前开始监听窗口事件，对新面板施加防激活设置。首次开窗允许一次短暂激活，之后如窗口被接管或身份不符则停止提交 |
| 发送完成但终端回执丢失 | 使用短摘要确认交付，先重读缓存，再按需核验暂存包和已落盘内容。恢复期间避免重复发送和解包 |
| 本机开着 TYTY | 一次性设置后，每次传输由普通权限进程核验并复用本机规则，保留其他应用的代理设置 |
| 远端使用不同网络设置 | **默认仅检查发起端网络**。需要额外核查远端时，在 `push` 或 `pull` 后加 `--check-peer`。文件内容始终在接收端校验 |
| 部分 Windows 10 缺少 `advproxy` | 确认系统缺少该命令后，改用 WinHTTP 系统接口、注册表和 `netsh winhttp show proxy` 交叉检查 |

## 安装与升级

| 位置 | 准备工作 |
| --- | --- |
| 两台电脑 | Windows x64、网易 UU 远程、Codex 自带 Python 或可从 PowerShell 调用的 Python 3.9+。避免 Windows Store 的占位解释器 |
| 发起端 | Codex CLI、PowerShell、中文 UU 桌面客户端及同一目录的官方 `uuyc-cli.exe`。用 Git 安装时还需 Git |
| 接收或提供文件的远端 | 设备在线，当前账号拥有 UU 终端和相应目录的读写权限。显式启用远端网络检查时还需 `psutil` |

只需在发起请求的电脑上安装 Codex 插件。两台电脑都要发起请求时，分别安装。GitHub 市场会自动管理本地副本。仅在离线安装时需要保留源码目录。

### 首次安装

推荐直接注册 GitHub 市场。市场名称中的 local 是插件沿用的标识，来源为 GitHub。

~~~powershell
codex plugin marketplace add https://github.com/Ding-zhenke/uu-file-bridge.git --ref main
codex plugin add uu-file-bridge@uu-file-bridge-local
codex plugin list -m uu-file-bridge-local --json
~~~

0.8.6 起，市场只安装独立的插件目录。Windows 入口和后台辅助逻辑使用 PowerShell 模块。旧版若在缓存激活时报 Windows error 5，但已注册 GitHub 市场，按下方升级步骤刷新，再运行上方安装命令。无需手工复制缓存。

### 离线源码安装

解压 0.8.7 安装包，进入含本 README 的目录后执行下列命令。

```powershell
codex plugin marketplace add "$((Get-Location).Path)" --json
codex plugin add uu-file-bridge@uu-file-bridge-local --json
```

### 从旧版升级

使用 GitHub 市场时，在各台已安装的电脑上刷新市场，再检查已安装版本。

~~~powershell
codex plugin marketplace upgrade uu-file-bridge-local
codex plugin list -m uu-file-bridge-local --json
~~~

使用本地路径注册的 Git 用户在原仓库目录执行下列命令。ZIP 用户将新版解压到新的空目录，按首次安装步骤注册该目录并安装。

```powershell
git pull --ff-only
codex plugin add uu-file-bridge@uu-file-bridge-local --json
```

确认 `installed` 条目中的 `version` 为 `0.8.7`，然后新开 Codex 对话，用 `$uu-transfer` 调用。已有本机规则且 UU 安装路径和代理端口保持不变时，可以继续复用规则。

## 第一次收发

1. 登录 UU，将主页留在后台。选中目标或让目标在设备列表中可见。已有可用的目标文件面板时可直接复用，无需经过主页。
2. 在插件目录中运行 `doctor` 检查登录和本机网络，再用 `plan` 确认目标唯一、在线且为 Windows。使用 TYTY 系统代理时，先看[网络检查](#网络检查)。
3. 选择一个方向执行命令。发送端为暂存 ZIP 预留一份空间，接收端为 ZIP 和解包数据分别预留空间。使用本地磁盘绝对路径，避开符号链接和目录联接。

```powershell
Import-Module .\skills\uu-transfer\scripts\UUFileBridge.psm1 -Force
Invoke-UUBridge doctor
Invoke-UUBridge plan --device "实验机"

# 本机发送到实验机
Invoke-UUBridge push --device "实验机" --source "D:\示例\波导案例" --dest "E:\收件"

# 从实验机取回文件
Invoke-UUBridge pull --device "实验机" --source "E:\结果\曲线.csv" --dest "D:\回传"
```

如需查看当前账号的设备名称、平台和在线状态，运行 `Invoke-UUBridge devices`。设备重名时请先在 UU 内改名。一次只执行一个收发任务。

## 后台传输怎样工作

- **窗口与输入**　插件通过 Windows UI Automation 读取控件，用定向窗口消息操作本次面板。它不移动系统鼠标、不发送全局按键，也不读写剪贴板。需要可交互的 Windows 桌面。
- **开窗保护**　只处理当前 UU 进程中同一界面线程新建、类型和标题匹配的传输面板。插件设置 `WS_EX_NOACTIVATE`，并用 `SWP_NOACTIVATE` 将窗口置于后台。跨进程通知有延迟，窗口可能在保护生效前短暂显示。遇到前台冲突时，插件保留用户当前操作。
- **内容校验**　通过本次专用 UU 终端在两端运行文件处理代码。源端生成无压缩 ZIP，接收端校验大小及 SHA-256，再核对解包后的相对路径、内容和空目录。权限列表、备用数据流和时间戳不在校验范围内。
- **回执恢复**　远端交付摘要绑定请求标识、任务、接收路径和校验结果。回执丢失时先重读缓存，必要时只读复查当前任务的暂存包与已交付文件。会话中断时请先检查接收目录。
- **任务结束**　清理本次暂存文件，关闭辅助终端并复查。启用 `--restore-panel` 时保留专用文件面板。保留用户登录、原有远控及传输历史。窗口被接管、队列忙或会话复查失败时，分别报告交付和断开状态。

默认使用 UU 原生传输。需要纯终端传输时，显式加 `--terminal`，适合小文件，速度通常较慢。`--timeout 3600` 指定传输阶段的超时秒数。UU 客户端自行选择点对点或官方中继。

## 网络检查

常规收发检查发起端的系统代理、WinHTTP、已知隧道和可观察到的 UU 代理连接。远端沿用其现有网络配置。需要在两端分别隔离 UU 时，在每台电脑上按本机实际配置单独设置。远端检查依赖已建立的 UU 终端。

### TYTY 开启时的一次性设置

适用于 TYTY/Mihomo 回环代理，要求 TUN、局域网监听和透明重定向均已关闭。使用 Windows 自带的 .NET Framework 64 位 C# 编译器。请先查看 [规则源码](skills/uu-transfer/scripts/isolation/)。

```powershell
Import-Module .\skills\uu-transfer\scripts\UUFileBridge.psm1 -Force
# 普通终端，安装时确认一次 Windows 权限提示
Invoke-UUBridge local-policy install --confirm-install
# 普通权限复查
Invoke-UUBridge doctor
```

已有管理员权限时，可直接执行 `Invoke-UUBridge local-policy install`。卸载规则时，在管理员终端执行 `Invoke-UUBridge local-policy remove`。移除插件前如需撤销规则，请先执行此命令。

规则仅阻止指定路径下的七个 UU 程序连接检测到的本机代理端口，覆盖 IPv4 和 IPv6 回环地址。其他应用仍按原配置运行。规则跨重启保留，可能导致只支持代理的请求失败。UU 安装路径或代理端口变化时，请重新配置。普通收发只核验已保存规则，遇到缺失或失效时停止并给出提示。

### 可选诊断

| 命令 | 用途 |
| --- | --- |
| `Invoke-UUBridge route-check` | 普通权限检查签名、编译条件及候选规则数量，仅在本机运行 |
| `Invoke-UUBridge route-check --activate --device "实验机"` | 明确授权后启用最长 180 秒的本机临时过滤，触发 Windows 权限确认 |
| 追加 `--peer` | 通过临时终端读取目标设备的代理状态快照，保留远端设置 |

日常复制无需运行临时诊断。`local_isolation.saved_rules_verified` 表示已核验持久规则，`uu_proxy_connections` 是采样期间观察到的 UU 代理连接数。采样有时间间隔，解读时请同时核对规则状态和 `route.alert`。

## 结果与排错

| 回执或现象 | 含义和处理 |
| --- | --- |
| `ok=true`、`stage=verified`、`receipt.verified=true` | 文件已交付并通过校验。完整位置见 `receipt.path` |
| `receipt.recovered=true` | 已通过只读复查恢复交付结果，无需重发 |
| `disconnected=true`、`terminal_release=closed` | 辅助终端已释放。连续收发检查 `panel_release=preserved`，单次新开后关闭时检查 `panel_release=closed`，启用远端检查时再查 `peer_monitor_closed=true` |
| `panel.guardBeforeVisible`、`uu_activation_events` | 前者记录设置时窗口是否尚未显示，后者记录面板绑定后的激活事件数 |
| `panel.newPanel`、`panel.openingActivationEvents` | 本次是否新建面板，以及初次开窗时的前台激活次数。复用时应为 false 和 0 |
| `submitted=true` 后出现异常 | 先按 `job` 核对 UU 队列及接收目录，避免重复发送 |
| `cleanup_errors` 有内容 | 核对本任务对应的 `uuf-in-<job>` 或 `uuf-out-<job>` 暂存目录，保留其他任务 |
| 直连检查失败 | 检查本机代理及 UU 规则，保留其他应用的分流设置 |
| UU 返回 127 或提示正在远控 | 等现有远控结束后再试，保留两端登录 |
| UU 返回 105 | 终端连接超时、断线或限流。等待冷却，确认连接已释放后使用原续传命令 |
| 面板打开失败 | 检查客户端语言、缩放、窗口状态及设备名称。UU 升级后控件可能发生变化 |

原生模式的 `seconds` 从发送计时到队列完成。建连、打包、校验及清理时间另计。

## 权限与隐私

插件校验当前桌面客户端与同目录 CLI 的网易签名，复用本机已登录的 UU 账号。每次传输都从当前账号实时可见的设备中核对目标。发行包不附带设备清单、账号凭据、个人配置或传输记录。

设备别名可保存在本机 `%LOCALAPPDATA%\UUFileBridge\aliases.json`，用别名映射到设备 ID。别名仍需通过实时列表核验。共用电脑时建议使用独立 Windows 账户。回执可能包含私人路径，分享日志前请脱敏。

本项目负责文件收发。若要启动远程仿真，需另行授权相应工具。

## 开发与测试

```powershell
python -B -m unittest discover -s tests -v
```

本地测试覆盖隐藏模拟窗口、已完成队列识别、PowerShell 伪终端双向传输、回执丢失和内容变更。原生模式另在两台 Windows 设备间通过已有后台面板实测了目录往返，逐文件核对 SHA-256、中文文件名和空目录。
