# UU File Bridge 0.5.0

通过已登录的 Windows 网易 UU 远程桌面版复制一个文件或整个目录，保留中文名称、相对子目录和空目录。发起端安装此 Codex 插件即可双向操作。账号须已有目标设备的远程终端和对应目录读写权限。

## 安装

解压到长期保留的位置，进入含本 README 的目录。两台电脑均需可调用的 Python 3.9+，远端 PowerShell 里应能找到真实的 `python.exe`。发起端还需 PowerShell、UU 中文桌面版及同目录的 `uuyc-cli.exe`。优先使用已安装的依赖。若缺少依赖，请从本地 wheel 目录安装。

```powershell
python -c "import winpty, psutil"
# 仅在缺失时运行，并换成实际的离线依赖目录
# python -m pip install --no-index --find-links D:\wheels -r requirements.txt
codex plugin marketplace add "$((Get-Location).Path)" --json
codex plugin add uu-file-bridge@uu-file-bridge-local --json
```

在新会话中，可以说“用 UU 把 D:\研究\案例一 发到实验机的 E:\收件”，或“用 UU 从实验机取回 E:\结果\谱线.csv 到 D:\接收”。默认使用原生高速传输，按需自动开窗。显式添加 `--terminal` 可使用纯终端通道。传输时鼠标、键盘、剪贴板和前台窗口均由用户继续使用。

## 登录与隐私

1. 当前 Windows 会话需有唯一运行中的 UU 桌面客户端。插件验证桌面程序及同目录官方 CLI 的网易签名，再用 `status --json` 检查 `isLoggedIn=true`。登录由用户在 UU 完成。插件无独立账号、内置设备、远程服务或登录凭据。
2. 仅从当前登录的 `device list` 解析用户明确指定的目标，核对在线、Windows、完整名称与 ID 唯一性。别名只作本机查找。建连和提交前重新检查目标。目标消失、重名、查询被拒或检查失败时停止。
3. `devices` 只在本地按需显示名称、平台与在线状态。传输回执可能含私人路径。分享时只发送干净的发布 ZIP，保留本机配置、私有回执、历史版本与 Git 历史在本机。其他人使用自己的 UU 登录，只能查询其账号获准访问的设备。在同一已登录的 Windows 环境中，插件继承该会话的 UU 权限。共用电脑时请分别使用 Windows 账户并锁屏。

## 后台高速传输

Windows 上保持 UU 桌面版已登录。插件从后台主窗口自动选择设备，打开专用文件传输窗口，核对远端标题与控件。已存在同设备面板时停止并保留原窗口。主窗口需已展开、在后台，目标设备已选中或在列表中可见。被其他窗口遮挡也可使用。需要操作的窗口若已最小化、收起到托盘或正在前台使用，插件会停止。执行期间请让这个传输面板单独处理当前任务。脚本会切换面板目录，在 UU 原生队列添加任务。程序使用 Windows UI Automation 读取控件与状态，定向发送窗口消息，用 PrintWindow 读取勾选和发送按钮的颜色。代码没有移动系统光标、发送全局按键、操作剪贴板或主动激活窗口的调用。需要正常的交互式桌面。UU 升级、不同主题或缩放可能改变控件，校验异常时会停止。

```powershell
$b = ".\skills\uu-transfer\scripts\bridge.py"
python -B $b push --device "实验机" --source "D:\仿真\案例" --dest "E:\收件"
python -B $b pull --device "实验机" --source "E:\结果" --dest "D:\接收"
```

回执中 `panel.panelAction` 为 `opened`。`panel.uuForegroundSamples` 统计开窗或复用开始后检测到 UU 位于前台的次数。`panel.cursorChanges` 统计定向消息发送前后系统光标坐标发生变化的次数，用户自行移动鼠标也会影响读数。旧参数 `--native-background` 继续有效。高速模式异常时停止，避免自动改用慢速文件通道。

遇到 `submitted=true` 和异常时先按 job 在 UU 队列核实结果。脚本只提交一次，保留任务历史。控制面和打包校验仍走 UU 终端，大文件本体由原生面板发送。原生模式依赖已登录的桌面应用，暂未提供独立无界面高速连接。

## 每次传输后的断开规则

- 每次作业使用随机命名的独立终端。提交前预查同名会话。原生面板在队列完成后自动关闭，复查窗口已经消失。校验文件、清理两端暂存和临时监测器后退出终端，查询会话列表。若仍有本次终端，只结束该名称并再次核对。保留客户端登录、已有远控、其他终端和窗口。
- 成功、失败和正常中断时均尝试释放。检查 `panel_release=closed`（高速模式）、`terminal_release=closed`、`disconnected=true`，以及启用日志例外时的 `peer_monitor_closed=true`。这里的断开针对本次作业。无需退出 UU。设备级全断开会影响其他任务，插件未使用该操作。
- 如果窗口被接管、队列有未完成项、网络中断或释放检查失败，报告异常并保留冲突资源。强制结束进程或断电可能打断清理。先检查任务号对应的队列、临时目录和 `uuf-<任务号前12位>-<尝试序号>` 终端，避免重复提交。

## 直连检查

默认严格检查。若已明确允许下列两个日志域名走代理，且两端 TYTY 均运行，可用 `python -B $b --allow-uu-logs pull --device "实验机" --source "E:\结果\谱线.csv" --dest "D:\接收"`。这个开关只改变本次监测规则，两端均需 psutil。监测各端 TYTY 管道和进程连接，检查 TUN，按源端口关联日志域名。采样存在间隙，遇到监控中断或无法归类的连接须检查回执。


插件为自己及子进程清除常见代理环境变量，并设 `NO_PROXY=*`，保持系统和 TYTY 配置原样。调用 UU 前检查 Windows 用户代理设置。默认严格模式下，若启用了手动代理，要求以下两个在本机排查时观察到的网易域名已有直连例外。使用自动配置脚本、TYTY 开启 TUN、代理控制管道读取失败等情况下会中止。

- `sentry.netease.com`
- `sigma-a56xxfctlog-a56xxfct.proxima.nie.netease.com`

运行时检查本机 UU 到 TYTY 监听端口的连接和 TYTY 活动连接，发送前再检查一次。默认严格模式下，远端终端启动时若检出 Tyty 或 Mihomo 进程会停止。默认模式远端仅检查进程。日志例外模式会在远端临时目录启动监测器，结束时核对 peer_monitor_closed。UU 自身选择直连或中继。

## 命令行

```powershell
$b = ".\skills\uu-transfer\scripts\bridge.py"
python -B $b doctor
python -B $b devices
python -B $b plan --device "实验机"
python -B $b push --device "实验机" --source "D:\研究\案例一" --dest "E:\收件"
python -B $b pull --device "实验机" --source "E:\结果\谱线.csv" --dest "D:\接收"
```

`doctor` 只做本机预检。`plan` 仅核对设备在线状态与身份。选择完整设备名、ID 或自定义别名，拒绝重名。别名可在本机 `%LOCALAPPDATA%\UUFileBridge\aliases.json` 中以 UTF-8 保存，例如 `{"实验机":"替换为本人在 UU 中确认的完整设备 ID"}`。别名避免与设备名或 ID 重复。

## 文件与回执

- 源、目标均用所属电脑本地盘符的绝对路径。目标参数为已存在的父目录，保留原名，遇到同名目标停止。请先保存并关闭持续写入的文件。拒绝链接、目录联接和设备路径。
- 在独立临时目录生成无压缩 ZIP。显式使用 `--terminal` 时数据经独立伪终端分块校验传输，适合小模型和导出结果。大文件耗时较长。UU CLI 为每次作业创建临时终端，加载随包提供的固定 Python 代码，完成打包、解包、校验与清理。无需另建登录或常驻服务。
- 发送端临时盘应能容纳一份 ZIP，接收端临时盘和目标盘分别预留 ZIP 和解包空间。目录清单覆盖文件名、内容和空目录。ACL、备用数据流、时间戳等元数据未纳入校验。
- 按终端分块校验或原生队列状态、ZIP 大小及 SHA-256、解包目录清单依次验证，最后改名交付。仅清理本次已核验的传输包和空暂存目录。异常时查看 `job`、`stage`、`cleanup_errors`，按任务 ID 检查两端临时目录 `uuf-in-<job>`、`uuf-out-<job>`。超时先核对目的文件和回执再决定重试。可用 `--timeout 3600` 指定传输超时秒数。
- JSON 中 `ok=true`、`stage=verified` 和 `receipt.verified=true` 表示交付通过，另核对 `cleanup_errors` 和 `route`。`seconds` 计终端数据阶段或后台原生发送至队列完成的时间，未计入登录状态检查、打包与哈希等步骤。独立的仿真适配器可使用 `job`、`receipt.path`、`receipt.tree` 关联已交付输入、仿真作业和结果回传。当前版本仅提供传输命令。
- 离线回归运行 `python -B -m unittest discover -s tests -v`。离线测试覆盖本地双目录与 Windows 伪终端，真实设备和分流另行验收。
