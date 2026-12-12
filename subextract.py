"""Extract text subtitles or transcribe a local media file on CPU."""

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


ROOT = Path(__file__).resolve().parent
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


def extract_audio(path, stream, folder):
    wav = folder / "audio.wav"
    extract_media(path, stream["index"], wav, [
        "-vn", "-sn", "-dn", "-af", "aresample=16000:async=1:first_pts=0",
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


def transcribe(wav, duration, model_dir, language, threads, hotwords=None):
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel
    import pysubs2

    print(f"加载 {model_dir.name} 模型（CPU int8，{threads} 线程）", file=sys.stderr, flush=True)
    model = WhisperModel(
        str(model_dir), device="cpu", compute_type="int8",
        cpu_threads=threads, num_workers=1, local_files_only=True,
    )
    print("正在本地转写，可按 Ctrl+C 取消。", file=sys.stderr, flush=True)
    segments, info = model.transcribe(
        str(wav), language=language, task="transcribe", vad_filter=True, beam_size=5,
        hotwords=hotwords,
    )
    print(f"转写语言：{info.language}", file=sys.stderr, flush=True)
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


def save_subtitles(subtitles, target):
    subtitles.events[:] = [
        event for event in subtitles
        if event.end > max(0, event.start) and event.plaintext.strip()
    ]
    for event in subtitles:
        event.start = max(0, event.start)
    subtitles.events.sort(key=lambda event: event.start)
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
    kind = "subtitle" if args.mode == "text" or (
        args.mode == "auto" and any(eligible(s, "subtitle") for s in candidates)
    ) else "audio"
    stream = choose_stream(streams, kind, args.stream)
    print(f"处理轨道 {stream['index']}（{kind}）", file=sys.stderr, flush=True)

    work_root = ROOT / ".work"
    work_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work_root) as work:
        folder = Path(work)
        if kind == "subtitle":
            srt = folder / "track.srt"
            extract_media(source, stream["index"], srt, ["-c:s", "srt", "-f", "srt"])
            subtitles = pysubs2.load(srt, encoding="utf-8", format_="srt")
        else:
            model_dir = (args.model_dir or ROOT / "models" / args.model).resolve()
            validate_model(model_dir)
            try:
                duration = float(media_format.get("duration", "nan"))
            except (TypeError, ValueError):
                duration = math.nan
            if math.isfinite(duration) and duration > MAX_AUDIO_SECONDS:
                raise UserError("媒体超过首版 2 小时转写上限。")
            started = time.perf_counter()
            wav, duration = extract_audio(source, stream, folder)
            subtitles = transcribe(wav, duration, model_dir, args.language, args.threads, args.hotwords)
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


def main():
    parser = argparse.ArgumentParser(description="本地视频字幕提取与 CPU 转写")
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
    process_parser.add_argument("--language", help="例如 zh 或 en，省略则自动检测")
    process_parser.add_argument("--threads", type=positive_int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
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


if __name__ == "__main__":
    raise SystemExit(main())
