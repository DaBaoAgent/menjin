# -*- coding: utf-8 -*-
"""素材预处理（G1/G2 共用）：ffprobe 元数据 / 前 3 秒密集帧 / 全片帧 / 3×3 拼图 / 切点 / 本地转写。

相对原 `scripts/prep_media.py` 的改进：
  - 4 个 ffmpeg 任务 + ASR 并发执行（线程池），整体耗时约等于最慢的一项；
  - 结果缓存：manifest.json 里记指纹（文件大小+mtime+srt+语言+算法版本），重复送检同一素材秒回；
  - 重跑前清掉旧帧，避免不同抽帧密度混在一起。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import paths

PREP_VERSION = 2


def run(cmd: list[str], timeout: float | None = None) -> tuple[int, str, str]:
    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=timeout,
    )
    return p.returncode, p.stdout, p.stderr


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _fps(frac: str | None) -> float | None:
    if not frac or "/" not in frac:
        return None
    try:
        n, d = frac.split("/")
        return round(float(n) / float(d), 3) if float(d) else None
    except Exception:
        return None


def ffprobe_meta(video: str) -> dict:
    code, out, err = run([paths.ffprobe_bin(), "-v", "error", "-print_format", "json",
                          "-show_format", "-show_streams", video])
    if code != 0:
        raise RuntimeError(f"ffprobe 失败：{err.strip()[:300]}")
    info = json.loads(out or "{}")
    fmt = info.get("format") or {}
    meta = {
        "duration": round(float(fmt.get("duration", 0) or 0), 3),
        "size_bytes": int(fmt.get("size", 0) or 0),
        "bit_rate": int(fmt.get("bit_rate", 0) or 0),
        "format_name": fmt.get("format_name", ""),
        "width": None, "height": None, "fps": None, "vcodec": None,
        "has_audio": False, "acodec": None,
        # 以下为 v2 新增字段（规格体检用）
        "vcodec_profile": None, "pix_fmt": None, "avg_fps": None, "nb_frames": None,
        "video_bit_rate": None, "color_space": None,
        "audio_sample_rate": None, "audio_channels": None, "audio_bit_rate": None,
    }
    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and meta["width"] is None:
            meta["width"] = s.get("width")
            meta["height"] = s.get("height")
            meta["vcodec"] = s.get("codec_name")
            meta["vcodec_profile"] = s.get("profile")
            meta["pix_fmt"] = s.get("pix_fmt")
            meta["fps"] = _fps(s.get("r_frame_rate"))
            meta["avg_fps"] = _fps(s.get("avg_frame_rate"))
            meta["nb_frames"] = int(s["nb_frames"]) if str(s.get("nb_frames", "")).isdigit() else None
            meta["video_bit_rate"] = int(s.get("bit_rate", 0) or 0) or None
            meta["color_space"] = s.get("color_space")
        elif s.get("codec_type") == "audio" and not meta["has_audio"]:
            meta["has_audio"] = True
            meta["acodec"] = s.get("codec_name")
            meta["audio_sample_rate"] = int(s.get("sample_rate", 0) or 0) or None
            meta["audio_channels"] = s.get("channels")
            meta["audio_bit_rate"] = int(s.get("bit_rate", 0) or 0) or None
    return meta


def count_files(d: Path, pattern: str = "*.jpg") -> int:
    return len(list(d.glob(pattern))) if d.exists() else 0


def parse_srt(path: str | Path) -> dict:
    raw = Path(path).read_text(encoding="utf-8-sig", errors="ignore").replace("\r\n", "\n")
    segs = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [line for line in block.split("\n") if line.strip()]
        if len(lines) >= 3 and re.match(r"^\d+$", lines[0].strip()) and "-->" in lines[1]:
            m = re.search(
                r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[1]
            )
            if not m:
                continue
            g = [int(x) for x in m.groups()]
            st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
            et = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
            segs.append({"start": round(st, 2), "end": round(et, 2), "text": " ".join(lines[2:]).strip()})
    text = "".join(s["text"] for s in segs).strip()
    first = "".join(s["text"] for s in segs if s["start"] < 3.0).strip()
    return {"source": "user_srt", "language": "", "duration": None, "text": text,
            "first_3s_text": first, "segments": segs, "words": []}


def detect_cuts(video: str, end: float = 3.0, thresh: float = 0.3) -> list[float]:
    code, _, err = run([
        paths.ffmpeg_bin(), "-hide_banner", "-i", video, "-t", f"{end}", "-an",
        "-vf", f"select='gt(scene,{thresh})',showinfo", "-f", "null", "-",
    ])
    cuts = []
    for m in re.finditer(r"pts_time:([0-9.]+)", err):
        t = float(m.group(1))
        if 0.05 < t < end:
            cuts.append(round(t, 2))
    return sorted(set(cuts))


def _clear_dir(d: Path, patterns: tuple[str, ...]) -> None:
    if not d.exists():
        return
    for pat in patterns:
        for f in d.glob(pat):
            try:
                f.unlink()
            except OSError:
                pass


def _fingerprint(video: str, srt: str | None, language: str, no_asr: bool) -> dict:
    vs = os.stat(video)
    sr = os.stat(srt) if srt and Path(srt).is_file() else None
    return {
        "prep_version": PREP_VERSION,
        "video_size": vs.st_size,
        "video_mtime_ns": vs.st_mtime_ns,
        "srt": [sr.st_size, sr.st_mtime_ns] if sr else None,
        "language": language,
        "no_asr": bool(no_asr),
    }


def prep(
    video: str | Path,
    workdir: str | Path,
    srt: str | None = None,
    language: str = "zh",
    no_asr: bool = False,
    force: bool = False,
) -> dict:
    """抽帧/拼图/切点/转写齐活，产物全部落在 workdir。返回 manifest（`cached` 标记是否命中缓存）。"""
    t0 = time.time()
    video = str(Path(video).resolve())
    if not Path(video).is_file():
        raise FileNotFoundError(f"video not found: {video}")
    wd = Path(workdir).resolve()
    wd.mkdir(parents=True, exist_ok=True)
    manifest_path = wd / "manifest.json"
    srt = str(Path(srt).resolve()) if srt and Path(srt).is_file() else None
    fp = _fingerprint(video, srt, language, no_asr)

    if not force and manifest_path.is_file():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            if old.get("fingerprint") == fp and old.get("video") == video:
                old["cached"] = True
                old["elapsed_sec"] = 0
                return old
        except Exception:
            pass

    front_dir, frames_dir, sheets_dir = wd / "front3s", wd / "frames", wd / "sheets"
    for d in (front_dir, frames_dir, sheets_dir):
        d.mkdir(parents=True, exist_ok=True)
    _clear_dir(front_dir, ("front3s_*.jpg",))
    _clear_dir(frames_dir, ("frames_*.jpg",))
    _clear_dir(sheets_dir, ("sheet_*.jpg",))
    transcript_path = wd / "transcript.json"
    srt_out = wd / "transcript.srt"
    for p in (transcript_path, srt_out):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    meta = ffprobe_meta(video)
    dur = meta["duration"] or 0.0
    (wd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    full_fps = 1.0 if dur <= 60 else (0.5 if dur <= 180 else 0.25)
    ff, fpbin = paths.ffmpeg_bin(), paths.ffprobe_bin()
    base = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", video]

    def job_front():
        return run(base + ["-t", "3", "-vf", "fps=4,scale=360:-1", "-q:v", "3",
                           str(front_dir / "front3s_%03d.jpg")])

    def job_frames():
        return run(base + ["-vf", f"fps={full_fps},scale=360:-1", "-q:v", "4",
                           str(frames_dir / "frames_%04d.jpg")])

    def job_sheets():
        return run(base + ["-vf", "fps=1,scale=320:-1,tile=3x3", "-q:v", "3",
                           str(sheets_dir / "sheet_%02d.jpg")])

    def job_cuts():
        return detect_cuts(video)

    asr_status = "SKIPPED"
    if srt:
        tr = parse_srt(srt)
        transcript_path.write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
        asr_status = "user_srt"
    elif no_asr:
        asr_status = "SKIPPED: --no-asr"
    elif not meta["has_audio"]:
        asr_status = "SKIPPED: no audio stream"

    need_asr = asr_status == "SKIPPED" and not srt and not no_asr and meta["has_audio"]

    def job_asr():
        from . import asr as asr_mod  # 延迟导入：不跑 ASR 时不碰 faster-whisper
        try:
            res = asr_mod.transcribe(
                video, out_json=str(transcript_path), srt=str(srt_out),
                language=None if language == "auto" else language, workdir=str(wd),
            )
            return ("faster-whisper", res.get("elapsed_sec"))
        except Exception as e:  # noqa: BLE001
            return (f"FAILED: {str(e).strip()[-300:]}", None)

    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        futures = {
            "front": ex.submit(job_front),
            "frames": ex.submit(job_frames),
            "sheets": ex.submit(job_sheets),
            "cuts": ex.submit(job_cuts),
        }
        if need_asr:
            futures["asr"] = ex.submit(job_asr)
        results = {}
        for name, fut in futures.items():
            try:
                results[name] = fut.result()
            except Exception as e:  # noqa: BLE001
                results[name] = e
                errors.append(f"{name}: {e}")

    for key in ("front", "frames", "sheets"):
        val = results.get(key)
        if isinstance(val, tuple) and val[0] != 0:
            errors.append(f"{key}: {val[2].strip()[-200:]}")

    cuts = results.get("cuts")
    if not isinstance(cuts, list):
        cuts = []
    if need_asr:
        status, asr_elapsed = results.get("asr", ("FAILED: unknown", None))
        asr_status = status
    else:
        asr_elapsed = None

    sheets = sorted(p.name for p in sheets_dir.glob("sheet_*.jpg"))
    manifest = {
        "video": video,
        "workdir": str(wd),
        "meta": meta,
        "full_fps": full_fps,
        "front3s_count": count_files(front_dir),
        "front3s_fps": 4,
        "frames_count": count_files(frames_dir),
        "sheets_count": len(sheets),
        "sheets": sheets,
        "cuts_0_3s": cuts,
        "transcript": str(transcript_path) if transcript_path.exists() else None,
        "asr_status": asr_status,
        "asr_elapsed_sec": asr_elapsed,
        "errors": errors,
        "fingerprint": fp,
        "prep_version": PREP_VERSION,
        "elapsed_sec": round(time.time() - t0, 1),
        "cached": False,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest