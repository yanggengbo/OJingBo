# 从本地构建到公开发行

## 构建

2.2.0 起，浅色与深色背景随源码和程序包一起提供。校验清单中的 whale-light.png 和 whale-dark.png 仅用于起始画面。检查主题切换、跟随系统、跨次启动保留选择，以及播放和导出期间的画面隔离。

在 Windows x64 上准备 Python 3.12 x64、.NET Framework 4.x 编译器、可用 Vulkan 驱动和同版资源。使用仓库根目录下的虚拟环境。标准发行包与便携包均不携带 NVEncC / NGX，构建不依赖 NVIDIA 文件。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\build.ps1
```

构建脚本可指定 -Python、-Artifacts、-Output 和 -NSIS。未指定 NSIS 时下载并核对 3.13 版压缩包。使用新的构建目录和空的输出目录。FFmpeg、ffprobe 及 small.onnx 须从可核实来源取得并符合 components.json。已有便携包时可直接按 README 准备文件。生成的程序目录不可混用不同版本的 _internal。

运行 `tests/portable.py` 验证基础包。另在已合法配置本地组件的设备使用 `--expect-vsr` 测试实际 VSR。自检使用合成片，网络采样仅用于辅助检查。正式发布前还应在干净、断网的 Windows 账户复验，测试桌面重定向和不同显卡。用户配置、测试内容和机器路径不应进入仓库。

## 发布核对

- 先核对所有者和版本，在 resources/release.json 设置 repository 字段为已确认的 GitHub 路径，本项目使用 yanggengbo/-，再从干净目录重新构建。未设置时只适合本地演练。更新 studio/brand.py 的 VERSION 后，源码标签、安装包与元数据应始终一致。
- 只提交审核过的源文件。检查 OJingBo-Source.zip 目录内容并逐项核对，排除开发环境、缓存、隐私数据、真实媒体、账号或机器路径。项目代码使用 [MPL 2.0](../LICENSE)。保留第三方版权和全部适用文件，核对图标和品牌归属。
- [FFmpeg](https://ffmpeg.org/legal.html) 采用当前工具链记录的 GPL v3 构建。逐一核对独立 FFmpeg 工具、PyAV、Qt Multimedia、OpenCV 所附库及各自构建配置。按实际条款提供对应的完整源码、修改、构建脚本和可获取说明。上游主页链接本身不足以确认已履行所有义务。
- 逐项核查 [Qt/PySide6](https://www.qt.io/development/open-source-lgpl-obligations) 模块、插件和许可证，包括 PDF 与虚拟键盘插件，移除不需要或未确认许可的模块。保留动态库可替换性，并准备适用的对应源码和声明。核查 DirectML、ONNX Runtime、VC 运行库、Anime4K 和模型转换版。按实际安装包补充依赖清单和许可资料。
- [NVIDIA RTX SDK](https://github.com/NVIDIA-RTX/RTXDI/blob/main/LICENSE.txt) 和 [NVEncC](https://github.com/rigaya/NVEnc) 需按具体版本分别核查。现有本地运行许可不能推定为全部文件的再分发许可。基础包不发布这些二进制文件。未能确认必需组件的再分发条件前保留本地构建。
- 如提供代码签名，应先签名再生成校验清单。本地测试版未签名。请勿关闭系统安全防护。将同版本安装包、便携包、源码包、Install.ps1、release.json 与 SHA256SUMS.txt 作为一组发行附件。先在本地逐项核验，发布后再检查官方地址并用真实项目首页复验安装。
## 神经渲染实验版

2.2.0 的第三方神经渲染功能默认关闭，发布说明须注明其实验性质与实机验证范围。标准安装包沿用当前用户的安装位置和快捷方式，需要保留稳定版入口时请使用便携版。检查源码与程序包无个人配置、第三方程序和模型。常规安装自检不启动第三方引擎。

在独立目录用合成 SDR 短片执行 tests/neural_flow.py。记录两个模拟入口各自的 8 组组合与取消结果。真实设备可用后另行核对后台和 EXE 的设备型号、驱动与依赖版本、耗时、显存、磁盘占用、运动连续性、闪烁重影、原声同步、失败重试及取消。仅对实测通过的组合声明兼容性。

