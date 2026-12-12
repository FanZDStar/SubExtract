# SubExtract

SubExtract 在 Windows 本地提取字幕或转写音轨，支持 NVIDIA GPU 和 CPU。可导出 UTF-8 SRT 或 TXT。

## 使用 Windows 目录包

保留整个 `dist/SubExtract/` 文件夹。双击其中的 `SubExtract.exe`，选择视频和输出位置，再按终端提示选择转写选项。也可以把单个视频拖到 EXE 上。直接回车使用默认值，交互模式默认 small，命令行默认 base。输出文件请使用新名称。

程序优先提取可转换的独立文本字幕（SRT、ASS、SSA、mov_text、WebVTT）。默认轨为空或转换失败时继续尝试其他文本轨，全部不可用时自动选音轨转写。图片字幕和画面硬字幕只能通过配音生成听写稿。ASS 转 SRT 会损失样式。

```powershell
.\SubExtract.exe extract "课程.mp4" -o "课程.srt" --model small --language zh --cs-terms --denoise
```

默认 `--device auto` 优先 NVIDIA CUDA FP16，检测失败或 GPU 运行异常时提示并重试 CPU INT8。强制 `--device cuda` 便于检查 GPU，强制 `--device cpu` 可在没有 NVIDIA 运行库时使用。提取已有字幕无需模型或显卡。

## 从源码安装

在项目目录用 PowerShell 执行。开发环境使用 Python 3.12 x64。已有 `.venv` 时可跳过创建。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.txt
```

从 [FFmpeg 官方下载页](https://ffmpeg.org/download.html#build-windows) 选择 Windows 构建，将同一构建的 `ffmpeg.exe` 和 `ffprobe.exe` 放入 `tools/ffmpeg/bin/`，或将它们所在目录加入 PATH。

转写需要事先准备模型。从 [Systran 多语言 base 文件页](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f7) 下载 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt`，保存到 `models/base/`。下载约 148 MB。模型准备完成后，转写从本地目录加载。文本轨提取无需模型。

需要 NVIDIA 加速时安装项目专用的 CUDA 12 运行库，并确保系统已有兼容的 NVIDIA 驱动。构建完整目录包还需准备好两种模型和本地 FFmpeg 工具。以下命令在项目根目录运行。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gpu.txt
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.16.0
.\build.ps1
```

## 源码命令

```powershell
.\.venv\Scripts\python.exe subextract.py probe "视频.mkv"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" -o "字幕.srt"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" --mode text --stream 2 -o "轨道2.srt"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" --mode asr --language zh --stream 1 -o "转写.txt"
```

`--stream` 使用 `probe` 显示的全局轨道编号。默认自动优先选择支持的文本字幕轨，其次选择音轨。多轨时优先使用标记为默认的轨道。若默认文本轨为空，可选择其他轨道或显式使用 `--mode asr`。按 Ctrl+C 取消。已有输出文件会保留。

自动模式指定 `--stream` 时按该轨道处理，指定音轨可直接转写。转写上限两小时。复杂编辑列表、时间戳跳变及长视频内存表现仍需更多实测。画面硬字幕和图片字幕不在当前范围内。

## 中文课堂和会议

普通话为主时用 `--language zh`，英文为主时用 `--language en`。长段交替授课可试 `--language mixed` 分段检测。句中夹杂英文缩写时优先指定主要语言，用 `--cs-terms` 补充 Python、Docker、SQL 等常见词，再用 `--hotwords "NumPy PyTorch Kubernetes"` 增加课程用词。提示可能改变分段和用词，请核对数字、缩写与人名。

风扇、空调声持续时可加 `--denoise`，开启 80 Hz 高通和温和频谱降噪。清晰录音默认关闭。多人同时说话和教室混响较难滤除，录制时尽量将麦克风靠近老师，优先选讲台麦克风音轨。

```powershell
.\.venv\Scripts\python.exe subextract.py extract "课堂.m4a" --mode asr --language zh --hotwords "工期 网络图 关键路径" -o "课堂.txt"
.\.venv\Scripts\python.exe subextract.py extract "会议.mp3" --mode asr --language zh --model small -o "会议.srt"
```

默认使用 base。可选的 [多语言 small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) 约 486 MB，按 base 相同的文件布局放入 `models/small/`。已有其他本地 Faster-Whisper 模型时，用 `--model-dir "模型目录"` 代替 `--model`。切换模型无需重新安装依赖。

转写时终端显示已处理到的音频时间。结束时的 RTF 等于处理耗时除以音频时长，包含音频转换、加载模型和识别。RTF 为 0.5 表示这次处理用时约为录音时长的一半。

## 开发记录

[第三轮 GPU、视频导出和课堂录音实测](doc/video_subtitle_feasibility_3.md)

运行媒体集成测试需准备 FFmpeg 和 FFprobe。测试会现场生成夹具，无需下载模型。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

参阅 [第一轮技术审阅](doc/video_subtitle_feasibility_1.md)、[第二轮中文识别实测](doc/video_subtitle_feasibility_2.md) 和 [中文协作指南](agent.md)。个人录音与输出建议统一存放在已忽略的 `output/` 目录。
