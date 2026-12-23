# -*- coding: utf-8 -*-
"""本地语音转写（faster-whisper large-v3-turbo，CPU int8，完全离线，不花钱）。

用法：
  python asr_transcribe.py <视频或音频路径> --out <transcript.json> [--srt out.srt]
                           [--language zh] [--workdir tmp目录]

输出 JSON：language / duration / text / segments[{start,end,text}] /
          words[{start,end,word}] / first_3s_text（口播在 0-3s 内说出的文字）。
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MODEL_DIR = Path(r"D:\@kaifa\menjin\models\faster-whisper-large-v3-turbo")
FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")


def extract_wav(media: str, wav_path: Path):
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", media,
           "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)]
    subprocess.run(cmd, check=True)


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out", required=True)
    ap.add_argument("--srt", default=None)
    ap.add_argument("--language", default=None, help="默认自动检测；中文视频建议传 zh")
    ap.add_argument("--model-dir", default=str(MODEL_DIR))
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--workdir", default=None, help="wav 临时文件放置目录（默认系统临时目录）")
    args = ap.parse_args()

    from faster_whisper import WhisperModel

    media = str(Path(args.media).resolve())
    if not Path(media).is_file():
        print(json.dumps({"error": f"media not found: {media}"}, ensure_ascii=False))
        sys.exit(2)

    tmp_dir = Path(args.workdir) if args.workdir else Path(tempfile.gettempdir())
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wav_path = tmp_dir / (Path(args.out).stem + "_16k.wav")

    t0 = time.time()
    extract_wav(media, wav_path)

    # 直接用 wave 读 16k 单声道 PCM → float32（绕开 faster-whisper 内置 av 解码与新版 PyAV 的不兼容）
    import numpy as np
    import wave
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getframerate() == 16000 and wf.getnchannels() == 1
        pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    audio = pcm.astype(np.float32) / 32768.0

    threads = args.threads or max(1, (os.cpu_count() or 4))
    model = WhisperModel(args.model_dir, device="cpu", compute_type="int8", cpu_threads=threads)
    segments_iter, info = model.transcribe(
        audio,
        language=args.language or None,
        beam_size=5,
        vad_filter=False,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    segments, words = [], []
    for seg in segments_iter:
        text = seg.text.strip()
        segments.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": text})
        for w in (seg.words or []):
            words.append({"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word})

    words.sort(key=lambda x: x["start"])
    first_3s = "".join(w["word"] for w in words if w["start"] < 3.0).strip()
    result = {
        "media": media,
        "model": "faster-whisper large-v3-turbo (local, int8)",
        "language": getattr(info, "language", args.language or ""),
        "duration": round(float(getattr(info, "duration", 0.0)), 2),
        "text": "".join(s["text"] for s in segments).strip(),
        "first_3s_text": first_3s,
        "segments": segments,
        "words": words,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.srt:
        lines = []
        for i, s in enumerate(segments, 1):
            lines += [str(i), f"{srt_time(s['start'])} --> {srt_time(s['end'])}", s["text"], ""]
        Path(args.srt).write_text("\n".join(lines), encoding="utf-8")
    try:
        wav_path.unlink()
    except OSError:
        pass

    brief = {k: result[k] for k in ("language", "duration", "text", "first_3s_text", "elapsed_sec")}
    brief["segment_count"] = len(segments)
    brief["out"] = str(Path(args.out).resolve())
    print(json.dumps(brief, ensure_ascii=False))


if __name__ == "__main__":
    main()