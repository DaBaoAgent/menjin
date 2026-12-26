# -*- coding: utf-8 -*-
"""本地语音转写（faster-whisper large-v3-turbo，CPU int8，完全离线）。

输出 JSON：language / duration / text / segments[{start,end,text}] /
          words[{start,end,word}] / first_3s_text（口播在 0-3s 内说出的文字）。
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from . import paths


def extract_wav(media: str, wav_path: Path) -> None:
    cmd = [paths.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", media,
           "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)]
    subprocess.run(cmd, check=True)


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def transcribe(
    media: str | Path,
    out_json: str | Path,
    srt: str | Path | None = None,
    language: str | None = None,
    model_dir: str | Path | None = None,
    threads: int = 0,
    workdir: str | Path | None = None,
) -> dict:
    media = str(Path(media).resolve())
    if not Path(media).is_file():
        raise FileNotFoundError(f"media not found: {media}")
    model_dir = Path(model_dir) if model_dir else paths.ASR_MODEL_DIR
    if not model_dir.is_dir() or not (model_dir / "model.bin").is_file():
        raise FileNotFoundError(
            f"ASR 模型不存在：{model_dir}（faster-whisper large-v3-turbo，放 models/ 下，见 README 部署）"
        )

    import numpy as np
    import wave
    from faster_whisper import WhisperModel

    tmp_dir = Path(workdir) if workdir else Path(tempfile.gettempdir())
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wav_path = tmp_dir / (Path(out_json).stem + "_16k.wav")

    t0 = time.time()
    extract_wav(media, wav_path)
    try:
        # 直接用 wave 读 16k 单声道 PCM → float32（绕开 faster-whisper 内置 av 解码与新版 PyAV 的不兼容）
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getframerate() == 16000 and wf.getnchannels() == 1
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        audio = pcm.astype(np.float32) / 32768.0

        n_threads = threads or max(1, (os.cpu_count() or 4))
        model = WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=n_threads)
        segments_iter, info = model.transcribe(
            audio,
            language=language or None,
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
    finally:
        try:
            wav_path.unlink()
        except OSError:
            pass

    words.sort(key=lambda x: x["start"])
    first_3s = "".join(w["word"] for w in words if w["start"] < 3.0).strip()
    result = {
        "media": media,
        "model": "faster-whisper large-v3-turbo (local, int8)",
        "language": getattr(info, "language", language or ""),
        "duration": round(float(getattr(info, "duration", 0.0)), 2),
        "text": "".join(s["text"] for s in segments).strip(),
        "first_3s_text": first_3s,
        "segments": segments,
        "words": words,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if srt:
        lines = []
        for i, s in enumerate(segments, 1):
            lines += [str(i), f"{srt_time(s['start'])} --> {srt_time(s['end'])}", s["text"], ""]
        Path(srt).parent.mkdir(parents=True, exist_ok=True)
        Path(srt).write_text("\n".join(lines), encoding="utf-8")
    result["out"] = str(out_json.resolve())
    result["segment_count"] = len(segments)
    return result