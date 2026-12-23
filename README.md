# UU File Bridge

**在 Codex 里用一句话，让两台 Windows 电脑通过网易 UU 远程收发文件。**

例如，你可以在本机把一个包含中文文件名、子目录和空目录的仿真工程发到实验机。计算结束后，再把指定的结果目录取回来。Codex 负责定位文件和核对目标，UU 桌面端负责传输，插件在接收端校验文件并返回回执。

**版本 0.7.0** · Windows x64 · Python 3.9+ · 独立社区项目，与网易无隶属关系

## 直接在 Codex 里说

以下使用虚构设备名「实验机」。请替换成你当前 UU 账号里可见的完整设备名。

> 用 UU 确认实验机是否在线。先只检查，不传文件。

> 把本机 `D:\仿真\波导案例` 整个文件夹发到实验机的 `E:\收件`，完成后告诉我文件数、校验结果和连接是否已关闭。

> 从实验机取回 `E:\结果\S参数.csv` 到本机 `D:\回传`，保留远端原件。

第三个例子会生成 `D:\回传\S参数.csv`。目标参数始终是**已有的父目录**，源名称会保留。存在同名文件或目录时，插件停止，原文件保持不变。

## 安装

| 位置 | 准备工作 |
| --- | --- |
| 两台电脑 | Windows x64、网易 UU 远程、可从 PowerShell 调用的 Python 3.9+ 和 `psutil`。Windows 需支持 `netsh winhttp show advproxy` |
| 发起端 | Codex CLI、Git、PowerShell、`pywinpty` 和中文 UU 桌面客户端。客户端应附带同目录的 `uuyc-cli.exe` |
| 远端 | 已在线，当前账号有 UU 远程终端和所需目录读写权限。使用真实的 Python 解释器，避免 Windows Store 的占位程序 |

在远端 PowerShell 中先检查 `python -c "import psutil"`。若缺少依赖，执行 `python -m pip install "psutil>=5.9,<8"`。只需在发起端安装 Codex 插件。

在发起端打开 PowerShell，执行以下命令。请把克隆目录保留在固定位置，供本地插件市场使用。

```powershell
git clone https://github.com/Ding-zhenke/uu-file-bridge.git
Set-Location .\uu-file-bridge
python -m pip install -r requirements.txt
python -c "import psutil, winpty"
codex plugin marketplace add "$((Get-Location).Path)" --json
codex plugin add uu-file-bridge@uu-file-bridge-local --json
```

使用 ZIP 时先解压，进入含本 README 的目录，从安装依赖那一步开始。安装完成后新开一个 Codex 对话，使用 `$uu-transfer` 调用插件。更新时在原仓库执行 `git pull --ff-only`，然后重新执行 `codex plugin add`。

## 第一次收发

1. 在 Windows 桌面打开 UU 并登录。确认目标在当前账号的设备列表中。让 UU 主窗口保持展开并位于其他应用后面，选中目标或让它在列表中可见。
2. 先运行 `doctor`，再用 `plan` 核对唯一在线的 Windows 目标。启用了系统代理时，先阅读下方的[网络检查](#网络检查)。
3. 使用 `push` 或 `pull`。一次执行一项任务。源目录中的隐藏文件也会被复制，请先保存并关闭仍在写入的工程。
4. 查看校验回执和断开状态。若已经提交到 UU 队列，先核对结果再决定是否重试。

```powershell
$b = ".\skills\uu-transfer\scripts\bridge.py"
python -B $b doctor
python -B $b plan --device "实验机"

# 本机 → 实验机
python -B $b push --device "实验机" --source "D:\仿真\波导案例" --dest "E:\收件"

# 实验机 → 本机
python -B $b pull --device "实验机" --source "E:\结果\S参数.csv" --dest "D:\回传"
```

需要查看当前账号设备时，运行 `python -B $b devices`。默认只显示名称、平台和在线状态。设备重名时先在 UU 内改名，再执行传输。

## 后台传输怎样工作

```text
选择设备 → 建立本次专用终端 → 双端网络检查 → 打包并生成清单
         → UU 原生后台传输 → 校验并交付 → 清理暂存和本次连接
```

- **窗口与输入**　默认调用 UU 原生文件传输面板。插件通过 Windows UI Automation 读控件、用定向窗口消息选取文件，用 PrintWindow 核对控件状态。无需移动系统鼠标、发送全局按键或读写剪贴板。前台使用中的窗口、最小化窗口和已有的同设备传输面板都会受到保护。需要可交互的 Windows 桌面。
- **传输与校验**　插件通过独立 UU 终端运行随包提供的 Python 文件处理代码。源端将数据打包为无压缩 ZIP，接收端先校验大小和 SHA-256，再核对解包后的相对路径、文件内容和空目录。校验通过后才按原名交付。保留源数据。ACL、备用数据流和时间戳不在校验范围内。
- **磁盘与路径**　使用本地盘符的绝对路径，避开目录联接、符号链接和设备路径。发送端预留一份 ZIP 的临时空间，接收端为 ZIP 和解包数据分别预留空间。
- **纯终端模式**　仅在命令末尾显式加 `--terminal` 时启用，适合小文件，速度通常较慢。原生传输遇到异常时直接报告。可用 `--timeout 3600` 指定传输阶段的超时秒数。
- **任务结束**　队列完成后关闭插件专用面板。校验交付后清理本次暂存文件、远端监测器和随机命名的临时终端，再查询会话列表。用户原有远控、其他任务和 UU 登录保留。若窗口被接管、队列忙或会话复查超时，回执会提示核查。

## 网络检查

**正常收发要求双端通过直连检查。** 插件清除自身与子进程的代理环境变量，检查 Windows 手动代理、PAC、自动发现、WinHTTP、已知代理或隧道和可观察的 UU 代理连接。发现代理或监测失败时停止。UU 日志同样遵守直连要求。插件保留系统代理、域名例外和其他程序的分流配置。

**0.7.0 增加了独立的应用级隔离诊断。** 当 TYTY 正常运行且接管系统代理时，使用下列命令了解当前环境。诊断和文件传输分开执行。诊断结束即撤销临时规则，`push` 和 `pull` 仍执行各自的双端检查。

| 命令 | 行为 | Windows 权限 |
| --- | --- | --- |
| `python -B $b route-check` | 检查 TYTY、网易程序签名及本机编译条件，计算候选规则数量 | 普通权限，无远端连接 |
| `python -B $b route-check --activate --device "实验机"` | 本机临时隔离 UU，查询设备在线状态，采样 UU 和其他程序的代理连接 | 本机 UAC 确认 |
| `python -B $b route-check --activate --device "实验机" --peer` | 增加一次已授权的远端只读配置核查，结束后退出专用终端 | 本机 UAC 确认，远端沿用现有权限 |

诊断适用于 TYTY/Mihomo 本机回环代理、TUN 关闭、无 LAN 监听及透明重定向的环境。需要 Windows 自带的 .NET Framework 64 位 C# 编译器。源码位于 [isolation](skills/uu-transfer/scripts/isolation/)，脚本在临时目录编译并验证辅助程序。只有显式激活才会请求运行 `UUIsolation.exe`。过滤条件同时匹配七个网易程序的完整路径、回环地址和检测到的代理端口，覆盖 IPv4 和 IPv6。动态会话最长 180 秒，正常结束即释放。

`planned_filters` 是候选规则数。激活后查看 `samples`、`uu_proxy_connections`、`other_proxy_processes`、`settings_unchanged` 和 `filter_closed`。远端的 `peer_snapshot` 仅记录查询时的状态，远端不安装过滤器。阻止访问代理端口可能使依赖代理的日志请求失败。采样有时间间隔，UU 客户端仍自行选择点对点或官方中继。

## 如何判断结果

| 看到的回执或现象 | 含义和处理 |
| --- | --- |
| `ok=true`、`stage=verified`、`receipt.verified=true` | 文件已交付并通过校验。查看 `receipt.path` 获取完整位置 |
| `disconnected=true`、`terminal_release=closed`、`peer_monitor_closed=true` | 本次专用连接已释放。原生模式另查 `panel_release=closed` |
| `submitted=true` 后出现异常 | 先按 `job` 核对 UU 队列和目标路径。若已交付，避免重复发送 |
| `cleanup_errors` 有内容 | 核对任务号对应的 `uuf-in-<job>` 或 `uuf-out-<job>` 暂存目录，保留其他任务 |
| `Direct only` 或 `Direct-route check failed` | 先检查两端代理环境。TYTY 用户可运行独立诊断，不要为了传输全局关闭其他程序的代理 |
| UU 提示设备正被远控或终端不可用 | 等用户结束现有远控，再检查目标权限和在线状态。插件保留原有会话 |
| 面板无法打开 | 核对客户端语言、缩放、主窗口状态和目标名称。UU 升级后界面控件可能发生变化 |

`seconds` 记录数据传输阶段。原生模式从发送到队列完成计时，另需考虑建连、打包、校验和清理时间。

## 权限与隐私

插件验证当前桌面客户端和同目录官方 CLI 的网易签名，依赖本人已有的 UU 登录。每次从当前账号实时可见的设备中匹配目标。设备名、设备 ID 和登录信息由用户环境提供。插件支持在本机 `%LOCALAPPDATA%\UUFileBridge\aliases.json` 中保存名称到设备 ID 的映射，别名同样需要通过实时列表核对。

共用电脑请使用独立 Windows 账户。回执可能包含私人路径，分享日志前请脱敏。请勿把账号凭据、设备别名、项目数据或真实传输记录提交到仓库。插件提供文件互传和网络诊断。仿真求解由相应工具另行执行。

## 开发与测试

```powershell
python -B -m unittest discover -s tests -v
```

测试使用临时目录、合成设备数据、模拟网络和本机 PowerShell 伪终端。测试运行无需真实远端设备或 Windows 管理员授权。
