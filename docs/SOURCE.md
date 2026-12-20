# 哦~鲸播 / O~JingBo

本发行包的项目自有代码按 Mozilla Public License 2.0 提供，见同目录 LICENSE。
本地交付时，同版 OJingBo-Source.zip 在发行目录中与安装包、便携包并列提供。独立转交可执行文件时须确保接收者可以取得对应版本的完整受许可源码，并告知获取方式。
[2.2.0 发行页](https://github.com/yanggengbo/-/releases/tag/v2.2.0) 提供 [项目源码](https://github.com/yanggengbo/-/releases/download/v2.2.0/OJingBo-Source.zip) 和 [第三方源码与构建信息](https://github.com/yanggengbo/-/releases/download/v2.2.0/OJingBo-ThirdParty-Sources.zip)。

Qt / PySide6 6.12.1 用于窗口与播放。Qt Multimedia 使用 FFmpeg 9.0.2，PyAV 19.1.0 使用 FFmpeg 9.1。两组动态库分别位于 _internal/PySide6 与 _internal/av.libs，可在解压后的副本中替换为接口兼容的构建。第三方源码包包含这些组件的上游源码、PyAV 构建脚本与补丁，以及 FFmpeg 配置记录。命令行 FFmpeg 与 ffprobe 为独立的 Gyan 9.1 full build，具体构建信息见 FFmpeg-Build.txt。许可文件位于源码的 resources/licenses 和程序的 _internal/resources/licenses 下。

## 组件与品牌

2.1.0 中独立编写的转换器适配代码随本项目源码提供。第三方 DLSS5 Video Converter、运行库和模型均由用户另行准备，未收录在发行包内。实验功能尚无 RTX 50 实机验证记录。

第三方软件和模型沿用各自许可，组件清单见 _internal/resources/licenses/NOTICE.txt。NVEncC、NVIDIA 视频增强及 CUDA 运行库未放入基础包。
 
官方版可免费下载，无需激活码。MPL 2.0 允许商业发行，未向他人普遍授予使用贡献者商标或标志的权利。第三方修改版请明确标示来源，避免误导用户。
