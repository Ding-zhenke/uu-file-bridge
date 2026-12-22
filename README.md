# UU File Bridge 0.1.0

通过已登录的 Windows 网易 UU 远程桌面版复制一个文件或整个目录，保留中文名称、相对子目录和空目录。发起端安装此 Codex 插件即可双向操作。账号须已有目标设备的文件传输和终端权限。

## 安装

解压到长期保留的位置，进入含本 README 的目录。两台电脑均需可调用的 Python 3.9+，远端 PowerShell 里应能找到真实的 `python.exe`。发起端还需 PowerShell、UU 中文桌面版及同目录的 `uuyc-cli.exe`。优先使用已安装的依赖。若缺少依赖，请从本地 wheel 目录安装。

```powershell
python -c "import winpty, psutil"
# 仅在缺失时运行，并换成实际的离线依赖目录
# python -m pip install --no-index --find-links D:\wheels -r requirements.txt
codex plugin marketplace add "$((Get-Location).Path)" --json
codex plugin add uu-file-bridge@uu-file-bridge-local --json
```

在新会话中，可以说“用 UU 把 D:\研究\案例一 发到实验机的 E:\收件”，或“用 UU 从实验机取回 E:\结果\谱线.csv 到 D:\接收”。传输期间保持 Windows 已解锁、UU 主窗口或目标文件传输窗口可用，短暂让出鼠标和键盘。若列表折叠或目标在屏幕外，先在 UU 中选中目标。必要时用环境变量 `UU_BRIDGE_CLI` 指定官方 CLI 完整路径。

## 直连检查

插件为自己及子进程清除常见代理环境变量，并设 `NO_PROXY=*`，保持系统和 TYTY 配置原样。调用 UU 前检查 Windows 用户代理设置。若启用了手动代理，要求以下两个在本机排查时观察到的网易域名已有直连例外。使用自动配置脚本、TYTY 开启 TUN、代理控制管道读取失败等情况下会中止。

- `sentry.netease.com`
- `sigma-a56xxfctlog-a56xxfct.proxima.nie.netease.com`

运行时检查本机 UU 到 TYTY 监听端口的连接和 TYTY 活动连接，发送前再检查一次。远端终端启动时若检出 Tyty 或 Mihomo 进程会停止。采样会漏过瞬时连接，远端仅检查进程。已交给 UU 的任务由 UU 执行，若后续发现异常，先查回执和队列。UU 自身选择直连或中继。

## 命令行

```powershell
$b = ".\skills\uu-transfer\scripts\bridge.py"
python -B $b doctor
python -B $b devices
python -B $b plan --device "实验机"
python -B $b push --device "实验机" --source "D:\研究\案例一" --dest "E:\收件"
python -B $b pull --device "实验机" --source "E:\结果\谱线.csv" --dest "D:\接收"
```

`doctor` 只做本机预检。`plan` 仅核对设备在线状态与身份。选择完整设备名、ID 或自定义别名，拒绝重名。别名可在本机 `%LOCALAPPDATA%\UUFileBridge\aliases.json` 中以 UTF-8 保存，例如 `{"实验机":"替换成 devices 返回的完整 ID"}`。别名避免与设备名或 ID 重复。

## 文件与回执

- 源、目标均用所属电脑本地盘符的绝对路径。目标参数为已存在的父目录，保留原名，遇到同名目标停止。请先保存并关闭持续写入的文件。拒绝链接、目录联接和设备路径。
- 在独立临时目录生成无压缩 ZIP。文件数据由 UU 原生窗口传输，程序按实时控件定位并点击。UU CLI 为每次作业创建临时终端，加载随包提供的固定 Python 代码，完成打包、解包、校验与清理。无需另建登录或常驻服务。
- 发送端临时盘应能容纳一份 ZIP，接收端临时盘和目标盘分别预留 ZIP 和解包空间。目录清单覆盖文件名、内容和空目录。ACL、备用数据流、时间戳等元数据未纳入校验。
- 按 UU 队列、ZIP 大小及 SHA-256、解包目录清单依次验证，最后改名交付。仅清理本次已核验的传输包和空暂存目录。异常时查看 `job`、`stage`、`cleanup_errors`，按任务 ID 检查两端临时目录 `uuf-in-<job>`、`uuf-out-<job>`。超时先核对队列再决定重试。可用 `--timeout 3600` 指定队列等待秒数。
- JSON 中 `ok=true`、`stage=verified` 和 `receipt.verified=true` 表示交付通过，另核对 `cleanup_errors` 和 `route`。计时从触发发送到首次读到完成。独立的仿真适配器可使用 `device`、`job`、`receipt.path`、`receipt.tree` 关联已交付输入、仿真作业和结果回传。当前版本仅提供传输命令。
- 离线回归运行 `python -B -m unittest discover -s tests -v`。离线测试使用模拟队列和本地双目录，真实设备、窗口与分流另行验收。
