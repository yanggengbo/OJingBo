# 哦~鲸播 · O~JingBo

这是一款视频画面渲染、画质增幅的视频播放转换软件。支持 Windows x64，在本机处理 SDR 视频。拖入视频，选原分辨率修复或 4K 超分，预览 5 秒后再决定是否导出整片。官方版免费下载，无需激活码。

**[下载安装版](https://github.com/yanggengbo/-/releases/latest/download/OJingBo-Setup.exe)　·　[下载便携版](https://github.com/yanggengbo/-/releases/latest/download/OJingBo-Portable.zip)　·　[全部发行文件与校验值](https://github.com/yanggengbo/-/releases/latest)**

需要支持 Vulkan 的显卡和驱动。基础版可离线运行。当前安装包未签名，安装前请核对来源和 [SHA-256 清单](https://github.com/yanggengbo/-/releases/latest/download/SHA256SUMS.txt)。

| 浅色 · 晴天 | 深色 · 月夜 |
| --- | --- |
| ![浅色界面](docs/light.png) | ![深色界面](docs/dark.png) |

## 2.2.0 蓝白双主题

顶栏可选浅色、深色或跟随系统。首次启动跟随 Windows 的应用配色，手动选择后自动保存。浅色使用晴天卡通鲸，深色使用月夜卡通鲸。背景只在空白预览区显示，切换主题不会改变视频颜色、滤镜或导出结果。双击顶栏空白处可最大化或还原窗口。

## 一句话安装

把下面这句话发给能在 Windows 本机执行安装的 AI。

> 帮我配置安装好这个链接的程序 https://github.com/yanggengbo/OJingBo

默认安装稳定版，完成后双击桌面的「哦~鲸播」。没有本机操作权限的助手只能提供步骤。

**给安装助手**　先确认用户指定的仓库所有者和仓库名。读取 [安装约定](AGENTS.md)，从该仓库 Releases 获取最新正式版。只在用户明确要求时选择便携版或源码部署。不要从搜索结果或镜像中猜测官方地址。

**自己安装**　从同一仓库的 Releases 选择最新正式版。双击 `OJingBo-Setup.exe` 即可。安装向导会用合成片段自检，为当前账户创建桌面和开始菜单入口。需要时通过 Windows「已安装的应用」卸载。

| 需求 | 获取方式 | 如何运行 |
| --- | --- | --- |
| 常用电脑 | OJingBo-Setup.exe | 桌面或开始菜单 |
| 解压即用 | OJingBo-Portable.zip | 完整解压后打开 OJingBo.exe，保留 _internal |
| 修改源码 | OJingBo-Source.zip 与同版便携包 | 由 Install.ps1 配置独立 Python 环境 |

## 本地安装与验证

下载来源可信、同版本的发行文件，保存在同一空目录。先核对校验清单。以下三个示例适用于允许执行本地脚本的 PowerShell 7 环境，按需选择一条。系统限制脚本时，标准版可直接双击已核实的安装包，无需修改执行策略或安装 Python。

```powershell
.\Install.ps1 -ReleaseDir . -Launch
.\Install.ps1 -ReleaseDir . -Mode Portable -Shortcut
.\Install.ps1 -ReleaseDir . -Mode Source
```

便携版和源码版可用 `-Destination` 指定新的绝对路径。源码版需要 Python 3.12 x64 和可用的 Python 包源。若未安装 Python，脚本会尝试调用 WinGet 并遵守系统授权。也可以使用现成的独立环境，在源码根目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests\audio_export.py
```

从 Git 仓库直接构建时，把同版便携包中 `_internal/resources/bin` 和 `_internal/resources/depth` 复制到源码的 `resources` 下，在 Python 3.12 虚拟环境中安装 `requirements.txt`。文件摘要见 [所需资源清单](resources/components.json)，构建与发布见[发布指南](docs/RELEASE.md)。

## 画质与兼容性

默认开启画质增强。三种风格和七项滤镜适用于 SDR 视频。空格播放或暂停，F11 放大，Esc 返回。设置中可预览并清理缓存。[完整使用说明](docs/使用说明.txt)

- 需要支持 Vulkan 的显卡、匹配的驱动和充足的临时空间。没有 NVIDIA 显卡时，可通过自检确认基础引擎是否可用。CPU 编码不能替代 GPU 滤镜。
- 基础包使用 Anime4K，含本地景深模型。可选 VSR 仅使用本机有权使用的组件。不会自动下载 NVIDIA 专有文件、更新驱动或替用户接受许可。
- 已有符合清单的 NVEncC 9.44 文件时，将其目录传给 `-VsrPath`，或放在 `%LOCALAPPDATA%\OJingBo\imports\vsr`。程序还会检测 PATH 中的相应目录。仅导入摘要匹配的文件，实际试渲染通过才会报告 NVIDIA VSR。没有合适的组件时自动使用 Anime4K。
- 诊断可用 `OJingBo.exe --quick-test "未使用的报告路径.json"` 或 `--self-test`。完整自检还包括 4K 和 AI 景深。报告仅保存在本机，分享前请核对是否包含个人路径。

## 第三方神经渲染（实验功能，默认关闭）

实验入口适配用户自行准备的 DLSS5 Video Converter v0.1.4 视频接口，仅对可确认的单张 GeForce RTX 50 系列显卡开放。实际渲染、性能与画质尚待 RTX 50 实机验证。此版本未接入 NVIDIA 官方 DLSS 5 视频 SDK，不含转换器、其运行库或模型。请自行核对工具来源及使用权。外部程序在当前用户权限下运行，独立进程不提供安全沙箱。

1. 在“设置 → 实验引擎”中选择完整本地目录。后台模式需要可导入的 `dlss5_converter`、配套资源和装有 av、numpy、cv2 的独立 Python 环境。也可手动指定该环境的 `python.exe`。EXE 模式识别同目录下的 `DLSS5VideoConverter.exe` 和配套资源。两种方式同时存在时优先后台。
2. 选神经风格并保存启用。工具目录需可写。EXE 模式会打开浏览器并使用 127.0.0.1 的 7860 端口。仅从哦~鲸播控制本次任务，不要在该网页另开任务。第三方进程行为由其提供者控制。
3. 选择原尺寸或 4K。关闭“叠加风格与滤镜”可查看纯渲染，打开后按需选用原有风格、预设、七项调节。支持先预览 5 秒再导出。更改设置会使旧预览失效。异常时由用户选择后续操作。

重新启动默认用常规引擎，保留已确认的目录、运行方式和神经风格。在实验引擎设置中清除配置只删除本机的选择记录。详见[使用说明](docs/使用说明.txt)。

开发者可在已配置的源码环境执行 `python -m unittest discover -s tests` 和 `python tests/neural_flow.py`。后者用合成视频、独立模拟进程与本机回环接口检查两种接入方式，需要 FFmpeg、Vulkan 和空闲的 7860 端口，不加载真实神经模型。

## 开源与免费获取

项目有权授权的代码按 [MPL 2.0](LICENSE) 发布，可商用。分发可执行版时，请让接收者能够获取对应版本的受许可源码，包括修改，并保留相关声明。第三方依赖适用各自的条款，本程序使用 Qt、PySide6 与 [FFmpeg](https://ffmpeg.org/)，详见[组件与来源](resources/licenses/NOTICE.txt)。[官方版本识别与源码获取](docs/SOURCE.md)
