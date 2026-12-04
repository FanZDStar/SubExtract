# SubExtract

SubExtract 是一个面向 Windows 的本地字幕命令行工具。有文本字幕轨时直接提取，也可以用 Faster-Whisper 在 CPU 上把音轨转成中文字幕或英文字幕。输出支持 SRT 和 TXT。

## 安装

在项目目录用 PowerShell 执行。开发环境使用 Python 3.12 x64。已有 `.venv` 时可跳过创建。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.txt
```

从 [FFmpeg 官方下载页](https://ffmpeg.org/download.html#build-windows) 选择 Windows 构建，将同一构建的 `ffmpeg.exe` 和 `ffprobe.exe` 放入 `tools/ffmpeg/bin/`，或将它们所在目录加入 PATH。

转写需要事先准备模型。从 [Systran 多语言 base 文件页](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f7) 下载 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt`，保存到 `models/base/`。下载约 148 MB。模型准备完成后，转写从本地目录加载。文本轨提取无需模型。

## 使用

```powershell
.\.venv\Scripts\python.exe subextract.py probe "视频.mkv"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" -o "字幕.srt"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" --mode text --stream 2 -o "轨道2.srt"
.\.venv\Scripts\python.exe subextract.py extract "视频.mkv" --mode asr --language zh --stream 1 -o "转写.txt"
```

`--stream` 使用 `probe` 显示的全局轨道编号。默认自动优先选择支持的文本字幕轨，其次选择音轨。多轨时优先使用标记为默认的轨道。若默认文本轨为空，可选择其他轨道或显式使用 `--mode asr`。按 Ctrl+C 取消。已有输出文件会保留。

首版处理独立文本字幕和常见媒体时间轴。转写上限两小时。复杂编辑列表、时间戳跳变及长视频内存表现仍需更多实测。画面硬字幕和图片字幕未纳入首版。

## 开发记录

运行媒体集成测试需准备 FFmpeg 和 FFprobe。测试会现场生成夹具，无需下载模型。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

见 [第一轮技术审阅](doc/video_subtitle_feasibility_1.md)。后续报告使用相同文件名前缀，序号依次递增。虚拟环境、模型、FFmpeg 二进制和运行产物由 Git 忽略。
