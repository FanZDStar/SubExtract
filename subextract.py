"""Extract text subtitles or transcribe local media on CUDA or CPU."""

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import wave


FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable if FROZEN else __file__).resolve().parent
CS_TERMS = "Python Java C++ JavaScript SQL Linux GitHub Docker CUDA GPU CPU API TCP/IP HTTP DNS JSON"
TEXT_CODECS = {"subrip", "ass", "ssa", "mov_text", "webvtt"}
MAX_AUDIO_SECONDS = 7200
SAMPLE_RATE = 16000


class UserError(Exception):
    """A failure the user can act on."""


def executable(name):
    bundled = ROOT / "tools" / "ffmpeg" / "bin" / f"{name}.exe"
    if bundled.is_file():
        return str(bundled)
    found = shutil.which(name)
    if not found:
        raise UserError(f"找不到 {name}，请参考 README 配置 FFmpeg。")
    return found


def run_media(command, *, timeout=None):
    with tempfile.TemporaryFile() as diagnostics:
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=diagnostics, stdin=subprocess.DEVNULL
        ) as process:
            try:
                data, _ = process.communicate(timeout=timeout)
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                process.kill()
                process.communicate()
                raise
            if process.returncode:
                diagnostics.seek(0, os.SEEK_END)
                diagnostics.seek(max(0, diagnostics.tell() - 4096))
                detail = diagnostics.read().decode("utf-8", errors="replace").strip()
                raise UserError(f"{Path(command[0]).stem} 失败（{process.returncode}）：{detail}")
    return data


def probe(path):
    data = run_media([
        executable("ffprobe"), "-v", "error", "-protocol_whitelist", "file",
        "-show_streams", "-show_format", "-of", "json", str(path),
    ], timeout=30)
    return json.loads(data)


def eligible(stream, kind):
    if kind == "subtitle":
        return stream["codec_type"] == kind and stream.get("codec_name") in TEXT_CODECS
    return stream["codec_type"] == "audio"


def choose_stream(streams, kind, index):
    choices = [stream for stream in streams if eligible(stream, kind)]
    if index is not None:
        for stream in choices:
            if stream["index"] == index:
                return stream
        raise UserError(f"轨道 {index} 不能用于当前模式，请先运行 probe。")
    if not choices:
        raise UserError("找不到可用文本字幕轨或音轨，请先运行 probe 检查。")
    return next((s for s in choices if s.get("disposition", {}).get("default")), choices[0])


def extract_media(path, index, output, options, *, media_clock=False):
    clock = ["-copyts", "-start_at_zero"] if media_clock else []
    run_media([
        executable("ffmpeg"), "-nostdin", "-n", "-v", "error", "-xerror",
        *clock, "-protocol_whitelist", "file", "-i", str(path),
        "-map", f"0:{index}", *options, str(output),
    ])


def extract_audio(path, stream, folder, denoise=False):
    wav = folder / "audio.wav"
    filters = "aresample=16000:async=1:first_pts=0"
    if denoise:
        filters += ",highpass=f=80,afftdn=nr=8:nf=-40:tn=1"
    extract_media(path, stream["index"], wav, [
        "-vn", "-sn", "-dn", "-af", filters,
        "-ac", "1", "-c:a", "pcm_s16le", "-t", str(MAX_AUDIO_SECONDS + 1),
        "-f", "wav",
    ], media_clock=True)
    with wave.open(str(wav), "rb") as samples:
        count = samples.getnframes()
    if count > MAX_AUDIO_SECONDS * SAMPLE_RATE:
        raise UserError("音频超过首版 2 小时处理上限。")
    if count == 0:
        raise UserError("选定音轨没有可用音频。")
    return wav, count / SAMPLE_RATE


def validate_model(model_dir):
    # A complete local tokenizer also prevents Faster-Whisper's tokenizer fallback.
    required = ("model.bin", "config.json", "tokenizer.json")
    missing = [name for name in required if not (model_dir / name).is_file()
               or not (model_dir / name).stat().st_size]
    if missing:
        raise UserError(f"本地模型不完整：{model_dir}，缺失或为空：{', '.join(missing)}。")


def prepare_cuda():
    if sys.platform != "win32":
        return
    import ctypes

    if FROZEN:
        folders = [ROOT / "gpu"]
    else:
        nvidia = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        folders = [nvidia / name / "bin" for name in ("cublas", "cuda_runtime", "cudnn")]
    paths = [str(folder) for folder in folders if folder.is_dir()]
    if paths:
        os.environ["PATH"] = os.pathsep.join([*paths, os.environ.get("PATH", "")])
    for name in ("cublasLt64_12.dll", "cublas64_12.dll", "cudnn64_9.dll", "cudnn_ops64_9.dll"):
        try:
            ctypes.WinDLL(name, winmode=0)
        except OSError as error:
            raise UserError(f"无法加载 {name}，请检查 GPU 运行库。") from error


def transcribe(wav, duration, model_dir, args):
    os.environ["HF_HUB_OFFLINE"] = "1"
    device = args.device
    if device != "cpu":
        try:
            prepare_cuda()
            import ctranslate2
            if not ctranslate2.get_cuda_device_count():
                raise UserError("未检测到可用的 NVIDIA 显卡。")
            if "float16" not in ctranslate2.get_supported_compute_types("cuda"):
                raise UserError("当前 GPU 不支持 float16。")
        except (OSError, RuntimeError, UserError) as error:
            if device == "cuda":
                raise UserError(f"{error} 可改用 --device cpu。") from error
            print(f"{error} 自动使用 CPU。", file=sys.stderr)
        else:
            try:
                return recognize(wav, duration, model_dir, args, "cuda")
            except (RuntimeError, OSError) as error:
                if device == "cuda":
                    raise UserError(f"GPU 识别失败：{error}。可改用 --device cpu。") from error
                print(f"GPU 识别失败：{error}，使用 CPU 重新转写。", file=sys.stderr)
    return recognize(wav, duration, model_dir, args, "cpu")


def recognize(wav, duration, model_dir, args, device):
    from faster_whisper import WhisperModel
    import pysubs2

    precision = "float16" if device == "cuda" else "int8"
    print(f"加载 {model_dir.name} 模型（{device} {precision}）", file=sys.stderr, flush=True)
    model = WhisperModel(
        str(model_dir), device=device, compute_type=precision,
        cpu_threads=args.threads, num_workers=1, local_files_only=True,
    )
    print("正在本地转写，可按 Ctrl+C 取消。", file=sys.stderr, flush=True)
    terms = " ".join(filter(None, [args.hotwords, CS_TERMS if args.cs_terms else None]))
    mixed = args.language == "mixed"
    segments, info = model.transcribe(
        str(wav), language=None if mixed else args.language, multilingual=mixed,
        task="transcribe", vad_filter=True, beam_size=5, hotwords=terms or None,
    )
    print(f"转写语言：{'分段检测' if mixed else info.language}", file=sys.stderr, flush=True)
    subtitles = pysubs2.SSAFile()
    next_update = 30
    for segment in segments:
        if segment.end >= next_update:
            print(f"已转写至 {segment.end:.0f} 秒，音频共 {duration:.0f} 秒", file=sys.stderr, flush=True)
            next_update = segment.end + 30
        start = round(max(0, segment.start) * 1000)
        end = round(min(duration, segment.end) * 1000)
        text = segment.text.strip()
        if text and end > start:
            event = pysubs2.SSAEvent(start=start, end=end)
            event.plaintext = text
            subtitles.append(event)
    return subtitles


def clean_subtitles(subtitles):
    subtitles.events[:] = [
        event for event in subtitles
        if event.end > max(0, event.start) and event.plaintext.strip()
    ]
    for event in subtitles:
        event.start = max(0, event.start)
    subtitles.events.sort(key=lambda event: event.start)


def save_subtitles(subtitles, target):
    clean_subtitles(subtitles)
    if not subtitles:
        raise UserError("未得到可导出的字幕。可以尝试其他轨道或转写模式。")

    # Same directory and filesystem. Windows rename fails if the target exists.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".subextract-") as work:
        staging = Path(work) / target.name
        if target.suffix.lower() == ".srt":
            subtitles.save(staging, encoding="utf-8", format_="srt")
        else:
            text = "\n\n".join(event.plaintext.strip() for event in subtitles)
            staging.write_text(text + "\n", encoding="utf-8")
        if os.name == "nt":
            staging.rename(target)
        else:
            os.link(staging, target)


def process(args, source, streams, media_format):
    import pysubs2

    target = args.output.resolve()
    if target.suffix.lower() not in {".srt", ".txt"}:
        raise UserError("输出文件名须以 .srt 或 .txt 结尾。")
    if target.exists():
        raise UserError(f"输出文件已存在：{target}")
    if not target.parent.is_dir():
        raise UserError(f"输出目录不存在：{target.parent}")
    candidates = [s for s in streams if args.stream is None or s["index"] == args.stream]
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".subextract-") as work:
        folder = Path(work)
        subtitles = None
        if args.mode != "asr":
            tracks = [s for s in candidates if eligible(s, "subtitle")]
            tracks.sort(key=lambda s: not s.get("disposition", {}).get("default"))
            for track in tracks:
                index = track["index"]
                print(f"提取文本字幕轨 {index}", file=sys.stderr)
                srt = folder / f"track-{index}.srt"
                try:
                    extract_media(source, index, srt, ["-c:s", "srt", "-f", "srt"])
                    subtitles = pysubs2.load(srt, encoding="utf-8", format_="srt")
                    clean_subtitles(subtitles)
                except (UserError, ValueError) as error:
                    if args.mode == "text" or args.stream is not None:
                        raise
                    print(f"字幕轨 {index} 转换失败：{error}", file=sys.stderr)
                    continue
                if subtitles:
                    break
                print(f"字幕轨 {index} 为空。", file=sys.stderr)
            if not subtitles and (args.mode == "text" or (tracks and args.stream is not None)):
                raise UserError("没有可用的文本字幕，请检查轨道或使用 --mode asr。")
        if not subtitles:
            stream = choose_stream(streams, "audio", args.stream)
            print(f"从音轨 {stream['index']} 生成字幕", file=sys.stderr, flush=True)
            model_dir = (args.model_dir or ROOT / "models" / args.model).resolve()
            validate_model(model_dir)
            try:
                duration = float(media_format.get("duration", "nan"))
            except (TypeError, ValueError):
                duration = math.nan
            if math.isfinite(duration) and duration > MAX_AUDIO_SECONDS:
                raise UserError("媒体超过首版 2 小时转写上限。")
            started = time.perf_counter()
            wav, duration = extract_audio(source, stream, folder, args.denoise)
            subtitles = transcribe(wav, duration, model_dir, args)
            elapsed = time.perf_counter() - started
            print(f"音频 {duration:.1f} 秒，处理耗时 {elapsed:.1f} 秒，RTF {elapsed/duration:.3f}",
                  file=sys.stderr)
        save_subtitles(subtitles, target)
    print(f"已导出 {len(subtitles)} 条字幕：{target}")


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("必须为正整数")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="本地字幕提取与 GPU / CPU 转写")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("probe", help="列出媒体轨道")
    process_parser = commands.add_parser("extract", help="导出 SRT 或 TXT")
    for command in (inspect, process_parser):
        command.add_argument("input", type=Path)
    process_parser.add_argument("-o", "--output", type=Path, required=True)
    process_parser.add_argument("--mode", choices=("auto", "text", "asr"), default="auto")
    process_parser.add_argument("--stream", type=int, help="probe 返回的全局轨道索引")
    models = process_parser.add_mutually_exclusive_group()
    models.add_argument("--model", choices=("base", "small"), default="base", help="本地模型，默认 base")
    models.add_argument("--model-dir", type=Path, help="自定义本地模型目录")
    process_parser.add_argument("--hotwords", help="转写术语提示，例如“工期 网络图 关键路径”")
    process_parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    process_parser.add_argument("--denoise", action="store_true", help="减轻风扇和低频噪声")
    process_parser.add_argument("--cs-terms", action="store_true", help="加入常见计算机术语提示")
    process_parser.add_argument("--language", help="zh、en、mixed 分段检测，省略则自动检测")
    process_parser.add_argument("--threads", type=positive_int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args(argv)
    try:
        source = args.input.resolve()
        if not source.is_file():
            raise UserError(f"找不到输入文件：{source}")
        info = probe(source)
        streams = info.get("streams", [])
        if args.command == "probe":
            for stream in streams:
                tags = stream.get("tags", {})
                kind = stream["codec_type"]
                print(
                    f"{stream['index']}  {kind}  {stream.get('codec_name', '?')}  "
                    f"{tags.get('language', '-')}  {tags.get('title', '-')}"
                )
        else:
            process(args, source, streams, info.get("format", {}))
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    except subprocess.TimeoutExpired:
        print("错误：媒体探测超时。", file=sys.stderr)
        return 1
    except (UserError, OSError, ValueError, RuntimeError, ImportError, wave.Error) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 1
    return 0


def launch():
    if not FROZEN or (len(sys.argv) > 1 and not (len(sys.argv) == 2 and Path(sys.argv[1]).is_file())):
        return main()
    from tkinter import Tk, filedialog

    root = Tk()
    root.withdraw()
    try:
        source = sys.argv[1] if len(sys.argv) == 2 else filedialog.askopenfilename(
            title="选择视频或音频", parent=root)
        if not source:
            return 0
        target = filedialog.asksaveasfilename(
            title="另存字幕（请使用新文件名）", parent=root,
            initialdir=str(Path(source).parent), initialfile=Path(source).stem + ".srt",
            defaultextension=".srt", filetypes=[("字幕", "*.srt"), ("纯文本", "*.txt")])
        if not target:
            return 0
    finally:
        root.destroy()
    options = ["extract", source, "-o", target]
    print("优先导出文本字幕。以下选项只影响音频转写，直接回车使用默认值。")
    language = input("语言 [自动] / zh / en / mixed：").strip()
    if language:
        options.extend(["--language", language])
    if input("使用 small 模型提高识别质量？[Y/n] ").lower() != "n":
        options.extend(["--model", "small"])
    if input("减轻持续背景噪声？[y/N] ").lower() == "y":
        options.append("--denoise")
    if input("加入计算机术语提示？[y/N] ").lower() == "y":
        options.append("--cs-terms")
    terms = input("课程术语或人名（可留空）：").strip()
    if terms:
        options.extend(["--hotwords", terms])
    result = main(options)
    input("按回车关闭窗口。")
    return result


if __name__ == "__main__":
    raise SystemExit(launch())
