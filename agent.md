# SubExtract 中文协作指南

## 项目目标

面向 Windows 用户，优先做好课堂、会议的中英文转写，同时兼顾清晰朗读。独立文本字幕优先直接提取，音频识别优先使用本地 NVIDIA GPU，保留 CPU 路径。保持单文件、单任务流程。项目排除画面 OCR 和在线 AI 接口。

## 开发环境

在仓库根目录用 PowerShell 执行。使用项目内的 Python 3.12 x64 虚拟环境。已有环境可直接运行检查。新环境按 README 安装，避免全局安装依赖。

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe subextract.py extract --help
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

媒体测试需要 FFmpeg 和 FFprobe。工具缺失导致测试跳过时，在交付说明中标明。改动识别依赖时同时检查直接依赖与 Windows 版本快照，用实际语音跑一次推理，记录模型及环境版本。

## 修改与验证

- `subextract.py` 是命令行入口。保留 `probe`、`extract`、自定义模型路径及原有参数，帮助信息与 README 同步更新。
- FFprobe 使用全局流编号。修改自动选轨时验证同一文件中的指定音轨、默认字幕及无效编号。处理路径时用参数列表调用外部程序。
- 原文件只读。导出 UTF-8 的 SRT 或 TXT，默认拒绝覆盖。取消和失败要清理任务临时文件。保留合法时间重叠，音轨延迟按媒体时间轴处理。
- 模型预先准备在本地，转写时禁止隐式联网。术语由使用者提供，不把某次录音的专有名词写入默认参数。禁止为改善评测数字而在输出中硬替换同音词。
- 比较模型使用同一段音频和相同线程数。记录设备、耗时、音频时长、峰值内存及错词。只有人工核对的参考稿才用于计算字错率。课堂、会议、朗读分别记录。

## Git 与报告

打包使用 `build.ps1`。用生成的 EXE 复测文本轨、无字幕视频、CUDA 和 CPU。构建产物放在 dist，个人样本和模型只保留在本地。

提交前用 `git status --short`、`git diff --check` 和 `git diff --cached` 核对文件。按文件暂存，排除个人媒体、转写稿、模型、虚拟环境、工具及缓存。提交说明使用 `feat:`、`fix:`、`docs:` 等前缀，简要说明实际变化。按用户要求提交或推送。

在 `doc/` 查看已有最大编号，新报告用 `video_subtitle_feasibility_<下一编号>.md`，保留前轮记录。用中文写清目标、改动、实测证据、限制和下一步，避开个人录音全文及本机敏感路径。
