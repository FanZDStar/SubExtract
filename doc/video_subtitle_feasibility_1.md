# SubExtract 第一轮技术审阅与实施方案

本报告根据首轮审阅结论重建。首轮原稿已删除，本文保留原有技术判断，并标注随后采用的首版范围。首轮审阅基于官方资料，当时尚未执行安装、推理和媒体测试。

## 1. 整体技术路线

项目可行。FFprobe 读取容器与轨道信息，有独立文本字幕时由 FFmpeg 显式选轨并转成 SRT。需要听写时，由 FFmpeg 选定音轨并生成单声道 PCM，再用 Faster-Whisper 本地转写。两条路径都可导出 SRT 或 TXT。无可用文本轨和音轨时应提示无法处理。图片字幕和画面硬字幕不在范围内。项目采用完全本地的 CPU 推理，GPU 留作后续可选功能。

直接把视频交给 Faster-Whisper 的文件解码路径会用首个音轨，显式选轨和时间轴控制更难。CLI 足以验证核心链路，桌面界面等核心路径稳定后再加。第二套识别后端暂缓。[Faster-Whisper 音频解码源码](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/v1.2.1/faster_whisper/audio.py)

## 2. 技术栈和兼容性

首轮建议 Python 3.11 x64，实施时沿用项目已有的 Python 3.12 x64 虚拟环境。CTranslate2 4.6.0 与 PyAV 16.0.1 都提供对应 Windows x64 wheel。候选识别依赖为 Faster-Whisper 1.2.1、CTranslate2 4.6.0、PyAV 16.0.1，字幕读写使用 pysubs2。VAD 使用 ONNX Runtime。CPU 无需 CUDA，Windows 原生 DLL 是否齐全要用真实推理验证。PyAV 19 移除了旧版 Faster-Whisper 仍使用的参数，因此限制其版本。[CTranslate2 发布文件](https://pypi.org/project/ctranslate2/4.6.0/) · [PyAV 发布文件](https://pypi.org/project/av/16.0.1/) · [上游兼容处理](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/faster_whisper/audio.py)

## 3. 媒体处理与时间轴

以 FFprobe JSON 的全局流索引选轨，FFmpeg 参数使用 `-map 0:<索引>`。首版白名单包括 SubRip、ASS、SSA、mov_text 和 WebVTT。转换 ASS 会损失部分原样式。空轨、未知编码、无音频和失败退出各自需要清晰提示。选定音轨转为 16 kHz、单声道、16 位 PCM，每小时约 115 MB 临时空间。

WAV 用采样位置表达时间。为补偿常见的延迟音轨，优先验证以共同媒体零点为基准、按 PTS 补齐前导静音的做法。比较视频参考标记和音频脉冲位置，再验证带语音的实际输出。非零容器起点、负时间、AAC priming、MP4 edit list、变帧率、跳变及间隙应分别建夹具。Faster-Whisper 会将 VAD 处理后的时间恢复到输入音频坐标，应用只需处理原媒体与输入音频之间的映射。[FFmpeg 命令文档](https://ffmpeg.org/ffmpeg.html) · [Faster-Whisper 转写源码](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/v1.2.1/faster_whisper/transcribe.py)

## 4. 架构和工程边界

先在 CLI 完成单文件、单任务链路，覆盖探测、选轨、导出和错误提示。使用独立工作目录，导出先写同目录临时文件再提交，默认拒绝覆盖。CLI 处理 Ctrl+C。后续添加桌面界面时，再为原生推理引入工作进程与可验证的进程树取消机制。无数据库、任务池或通用调度框架。媒体、识别和字幕导出稳定后再按实际复杂度拆模块。

## 5. 模型、CPU/GPU 与发布

先测多语言 base 的 CPU int8 配置，再用相同中文样本比较 small。发布仓库体积约 148 MB 和 486 MB，运行内存会更大。整段音频及特征可能占用较多内存，首版限制转写时长，后续测峰值和速度。GPU 阶段按具体 CTranslate2 构建核实驱动、cuBLAS 和 cuDNN。4.5.0 发布说明明确切换到 cuDNN 9，通用安装页的 cuDNN 8 说明不适用于这一代候选组合。[base 模型](https://huggingface.co/Systran/faster-whisper-base/tree/main) · [small 模型](https://huggingface.co/Systran/faster-whisper-small/tree/main) · [CTranslate2 发布说明](https://github.com/OpenNMT/CTranslate2/releases/tag/v4.5.0)

模型独立于代码仓库，准备完整后从本地目录加载。开发环境可复现后再试 PyInstaller 目录包，验证 DLL、Qt 平台插件、VAD 资源和 FFmpeg 能在干净系统加载。分发前核对构建与模型许可。[PyInstaller 常见问题](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html) · [FFmpeg 许可证](https://ffmpeg.org/legal.html)

## 6. 分阶段开发计划

| 阶段 | 交付物与验收 |
|---|---|
| 一 | 建立 venv，完成选轨和 CPU CLI，验证真实字幕轨、音频偏移和短语音转写 |
| 二 | 扩展时间轴夹具，比较 base 和 small，记录中文 CER、英文 WER、耗时与峰值内存 |
| 三 | 增加最小桌面界面，测试取消和错误恢复，在干净 Windows 验证目录包 |
| 四 | 按实测需求增加 NVIDIA 支持，保留 CPU 路径 |

官方资料可确认的是流映射语义、本地 CPU 运行接口和版本约束。播放器同步、识别质量、目标机性能及干净系统发布仍以记录下来的实测结果为准。后续报告依次使用 `video_subtitle_feasibility_2.md`、`video_subtitle_feasibility_3.md`。

## 7. 首版实施后的本机验证

- Windows 的 Python 3.12.10 虚拟环境安装成功，`pip check` 通过。CTranslate2 4.6.0 实际导入依赖 `pkg_resources`，因此将 setuptools 固定在 80.9.0，并记录实际安装版本。
- 两项媒体集成测试通过。双字幕轨夹具验证中文路径、指定轨道、SRT/TXT 和拒绝覆盖。音轨延迟夹具验证约两秒的前导静音。
- 从本地加载多语言 base，在 CPU int8 模式下成功转写一段英文合成语音。带两秒音轨偏移的 MKV 也成功输出字幕，ASR 首条 cue 从 1.780 秒开始。前导静音由独立采样测试验证，模型边界仍有误差。
- FFmpeg 正式构建下载超时，测试使用 2018 年的临时 Windows 构建（FFmpeg `N-92722-gf22fcd4483`、FFprobe `N-89672-g41e51fbcd9`）。复测新版本 FFmpeg、普通话识别和复杂容器时间轴列为后续验收项。两个测试工具和模型都排除在 Git 提交范围之外。
