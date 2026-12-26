# -*- coding: utf-8 -*-
"""降级版 video-breakdown：本地帧 + 本地转写 + 宿主模型标注 → hook-analyzer 要的 breakdown.json。

流程：
  1) menjin prep 得到 manifest.json / front3s 帧 / transcript.json
  2) 宿主模型看完前 3 秒帧与转写，写 annotations.json（按分镜标注画面与镜头语言）
  3) build() / `menjin breakdown --workdir <dir>` → breakdown.json
  4) 官方 hook-analyzer-skill 的 analyze_hook_segments.py 只做前三秒数据提取（不评分），
     结果写 hook_segments.json；缺该脚本时用本文件里的等价实现兜底。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import paths

HOOK_SCRIPT = (
    paths.ROOT / "hook-analyzer" / "python" / "02-use-cases" / "video_breakdown_agent"
    / ".skills" / "hook-analyzer-skill" / "scripts" / "analyze_hook_segments.py"
)


def load_annotation(path: str | Path | None) -> dict:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        segs = data.get("segments", None)
        if isinstance(segs, list):
            data = segs
        else:
            return {int(k): v for k, v in data.items()}
    return {int(item.get("segment_index", i)): item for i, item in enumerate(data)}


def segment_bounds(manifest: dict) -> tuple[list[float], float]:
    dur = float(manifest["meta"]["duration"] or 0)
    end_lim = min(3.0, dur) if dur > 0 else 3.0
    cuts = [c for c in manifest.get("cuts_0_3s", []) if 0.2 <= c <= end_lim - 0.15]
    if cuts:
        bounds = [0.0] + cuts + [end_lim]
    else:
        bounds = [0.0] + [t for t in (1.0, 2.0) if t < end_lim - 0.2] + [end_lim]
    return bounds, end_lim


def build(workdir: str | Path, annotations: str | Path | None = None,
          out: str | Path | None = None, max_frames: int = 3) -> dict:
    wd = Path(workdir).resolve()
    manifest = json.loads((wd / "manifest.json").read_text(encoding="utf-8"))
    dur = float(manifest["meta"]["duration"] or 0)
    bounds, end_lim = segment_bounds(manifest)
    frame_files = sorted((wd / "front3s").glob("front3s_*.jpg"))
    frame_times = [i / 4.0 for i in range(len(frame_files))]  # fps=4 → t=0,0.25,0.5...

    transcript: dict = {}
    tr = manifest.get("transcript")
    if isinstance(tr, dict):
        transcript = tr
    elif tr and Path(tr).is_file():
        transcript = json.loads(Path(tr).read_text(encoding="utf-8"))
    words = transcript.get("words") or []
    t_segs = transcript.get("segments") or []
    annot = load_annotation(annotations)

    segments = []
    for idx in range(len(bounds) - 1):
        s, e = round(bounds[idx], 2), round(bounds[idx + 1], 2)
        picks = [f for f, t in zip(frame_files, frame_times) if s - 0.01 <= t < e - 0.01]
        if not picks:
            mid = (s + e) / 2
            nearest = min(range(len(frame_files)), key=lambda i: abs(frame_times[i] - mid)) if frame_files else None
            picks = [frame_files[nearest]] if nearest is not None else []
        if len(picks) > max_frames:
            k = max_frames
            steps = [round(i * (len(picks) - 1) / (k - 1)) for i in range(k)]
            picks = [picks[i] for i in steps]

        if words:
            speech = "".join(w["word"] for w in words if s - 0.01 <= w["start"] < e - 0.01).strip()
        else:
            speech = "".join(x["text"] for x in t_segs if s - 0.01 <= x["start"] < e - 0.01).strip()

        a = annot.get(idx, {})
        segments.append({
            "segment_index": idx,
            "start_time": s,
            "end_time": e,
            "duration": round(e - s, 2),
            "visual_content": a.get("visual_content", ""),
            "speech_text": a.get("speech_text", speech) or speech,
            "shot_type": a.get("shot_type", ""),
            "camera_movement": a.get("camera_movement", ""),
            "function_tag": a.get("function_tag", ""),
            "headline": a.get("headline", ""),
            "content_tags": a.get("content_tags", []),
            "voice_type": a.get("voice_type", ""),
            "frame_urls": [str(p) for p in picks],
            "frame_count": len(picks),
        })

    breakdown = {
        "task_id": wd.name,
        "video": manifest["video"],
        "duration": dur,
        "resolution": f"{manifest['meta'].get('width')}x{manifest['meta'].get('height')}",
        "source": "degraded-local: ffmpeg 4fps frames + local faster-whisper + host-LLM vision annotation",
        "shot_cuts_0_3s": [c for c in manifest.get("cuts_0_3s", []) if 0.2 <= c <= end_lim - 0.15],
        "segment_count": len(segments),
        "segments": segments,
    }
    out_path = Path(out) if out else wd / "breakdown.json"
    out_path.write_text(json.dumps(breakdown, ensure_ascii=False, indent=1), encoding="utf-8")
    return breakdown


def extract_hook_segments(breakdown: dict) -> dict:
    """与官方 analyze_hook_segments.py（agentkit-samples 15b9d8a）同 schema 的前三秒提取。"""
    segments = breakdown.get("segments", [])
    if not segments:
        return {"error": "没有分镜数据", "segment_count": 0, "total_duration": 0, "segments": []}
    first, cumulative = [], 0
    for seg in segments:
        if cumulative >= 3.0 and first:
            break
        first.append(seg)
        cumulative = seg.get("end_time", 0)
    context = {
        "segment_count": len(first),
        "total_duration": cumulative,
        "total_video_segments": len(segments),
        "analysis_mode": "multimodal",
        "segments": [],
    }
    for s in first:
        frame_urls = s.get("frame_urls", [])
        info = {
            "index": s.get("segment_index", 0),
            "start_time": s.get("start_time", 0),
            "end_time": s.get("end_time", 0),
            "duration": s.get("duration", 0),
            "visual_content": s.get("visual_content", ""),
            "speech_text": s.get("speech_text", ""),
            "shot_type": s.get("shot_type", ""),
            "camera_movement": s.get("camera_movement", ""),
            "function_tag": s.get("function_tag", ""),
            "headline": s.get("headline", ""),
            "content_tags": s.get("content_tags", []),
            "voice_type": s.get("voice_type", ""),
            "clip_url": s.get("clip_url", ""),
        }
        info["frame_images"] = [
            {"type": "image_url", "image_url": {"url": url}} for url in frame_urls[:3]
        ]
        info["frame_count"] = len(frame_urls)
        context["segments"].append(info)
    return context


def write_hook_segments(breakdown_path: str | Path, out_path: str | Path | None = None) -> dict:
    """优先调用官方脚本（保 provenance），缺脚本时用等价实现。"""
    breakdown_path = Path(breakdown_path).resolve()
    out_path = Path(out_path) if out_path else breakdown_path.parent / "hook_segments.json"
    if HOOK_SCRIPT.is_file():
        p = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT), str(breakdown_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore",
        )
        if p.returncode == 0 and p.stdout.strip():
            out_path.write_text(p.stdout, encoding="utf-8")
            return json.loads(p.stdout)
    breakdown = json.loads(breakdown_path.read_text(encoding="utf-8"))
    data = extract_hook_segments(breakdown)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data