# -*- coding: utf-8 -*-
r"""G2/G1 素材预处理：一条命令抽齐 前3秒密集帧 / 全片帧 / 3x3 拼图 / 本地转写 / 元数据。

用法：
  python prep_media.py <视频路径> --workdir <tmp\片名> [--srt 已有字幕.srt] [--language zh] [--no-asr]

产物（全部在 workdir 下）：
  meta.json           ffprobe 元数据（时长/分辨率/帧率/码率/有无音轨）
  front3s\front3s_%03d.jpg   前 3 秒 fps=4、宽 360（12 张左右，t=0,0.25,...,2.75）
  frames\frames_%04d.jpg     全片 fps：≤60s→1、60-180s→0.5、>180s→0.25，宽 360
  sheets\sheet_%02d.jpg      fps=1,scale=320,tile=3x3 拼图（每张 9 帧）
  transcript.json + transcript.srt   口播转写（--srt 给了就直接解析外挂字幕，不跑 ASR）
  manifest.json       以上计数 + 0-3s 内镜头切点（scene>0.3）
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_BIN", "ffprobe")
HERE = Path(__file__).resolve().parent


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore")
    return p.returncode, p.stdout, p.stderr


def ffprobe_meta(video: str):
    code, out, _ = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", video])
    info = json.loads(out or "{}")
    fmt = info.get("format") or {}
    meta = {
        "duration": round(float(fmt.get("duration", 0) or 0), 3),
        "size_bytes": int(fmt.get("size", 0) or 0),
        "bit_rate": int(fmt.get("bit_rate", 0) or 0),
        "format_name": fmt.get("format_name", ""),
        "width": None, "height": None, "fps": None, "vcodec": None,
        "has_audio": False, "acodec": None,
    }
    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and meta["width"] is None:
            meta["width"] = s.get("width")
            meta["height"] = s.get("height")
            meta["vcodec"] = s.get("codec_name")
            fr = s.get("r_frame_rate") or "0/1"
            try:
                n, d = fr.split("/")
                meta["fps"] = round(float(n) / float(d), 3) if float(d) else None
            except Exception:
                meta["fps"] = None
        elif s.get("codec_type") == "audio":
            meta["has_audio"] = True
            meta["acodec"] = s.get("codec_name")
    return meta


def count_files(d: Path, pattern="*.jpg"):
    return len(list(d.glob(pattern))) if d.exists() else 0


def parse_srt(path: str):
    raw = Path(path).read_text(encoding="utf-8-sig", errors="ignore").replace("\r\n", "\n")
    segs = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [l for l in block.split("\n") if l.strip()]
        if len(lines) >= 3 and re.match(r"^\d+$", lines[0].strip()) and "-->" in lines[1]:
            m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[1])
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


def detect_cuts(video: str, end: float = 3.0, thresh: float = 0.3):
    code, _, err = run([FFMPEG, "-hide_banner", "-i", video, "-t", f"{end}", "-an",
                        "-vf", f"select='gt(scene,{thresh})',showinfo", "-f", "null", "-"])
    cuts = []
    for m in re.finditer(r"pts_time:([0-9.]+)", err):
        t = float(m.group(1))
        if 0.05 < t < end:
            cuts.append(round(t, 2))
    return sorted(set(cuts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--srt", default=None, help="用户给了 SRT/字幕就解析它，不跑 ASR")
    ap.add_argument("--language", default="zh", help="ASR 语言，默认 zh；传 auto 走自动检测")
    ap.add_argument("--no-asr", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    video = str(Path(args.video).resolve())
    if not Path(video).is_file():
        print(json.dumps({"error": f"video not found: {video}"}, ensure_ascii=False))
        sys.exit(2)
    wd = Path(args.workdir).resolve()
    front_dir, frames_dir, sheets_dir = wd / "front3s", wd / "frames", wd / "sheets"
    for d in (wd, front_dir, frames_dir, sheets_dir):
        d.mkdir(parents=True, exist_ok=True)

    meta = ffprobe_meta(video)
    dur = meta["duration"] or 0.0
    (wd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    # 1) 前 3 秒密集帧（fps=4, 宽 360）
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", video, "-t", "3",
         "-vf", "fps=4,scale=360:-1", "-q:v", "3", str(front_dir / "front3s_%03d.jpg")])

    # 2) 全片抽帧（按时长三档）
    if dur <= 60:
        full_fps = 1.0
    elif dur <= 180:
        full_fps = 0.5
    else:
        full_fps = 0.25
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", video,
         "-vf", f"fps={full_fps},scale=360:-1", "-q:v", "4", str(frames_dir / "frames_%04d.jpg")])

    # 3) 3x3 拼图总览（fps=1, 宽 320）
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", video,
         "-vf", "fps=1,scale=320:-1,tile=3x3", "-q:v", "3", str(sheets_dir / "sheet_%02d.jpg")])

    # 4) 镜头切点（前 3 秒，scene>0.3）
    cuts = detect_cuts(video)

    # 5) 口播文字
    transcript_path = wd / "transcript.json"
    asr_status = "SKIPPED"
    if args.srt and Path(args.srt).is_file():
        tr = parse_srt(args.srt)
        transcript_path.write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
        asr_status = "user_srt"
    elif not args.no_asr and meta["has_audio"]:
        cmd = [sys.executable, str(HERE / "asr_transcribe.py"), video, "--out", str(transcript_path),
               "--srt", str(wd / "transcript.srt"), "--workdir", str(wd)]
        if args.language and args.language != "auto":
            cmd += ["--language", args.language]
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", env=env)
        asr_status = "faster-whisper" if p.returncode == 0 and transcript_path.exists() else f"FAILED: {p.stderr.strip()[-300:]}"
    elif not meta["has_audio"]:
        asr_status = "SKIPPED: no audio stream"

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
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (wd / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("video", "full_fps", "front3s_count", "frames_count",
                                                  "sheets_count", "cuts_0_3s", "asr_status", "elapsed_sec")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()