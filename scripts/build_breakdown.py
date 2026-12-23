# -*- coding: utf-8 -*-
"""降级版 video-breakdown：用 本地帧 + 本地转写 + 宿主模型人工标注 拼出 hook-analyzer 要的 breakdown.json。

背景：官方 video-breakdown skill 需要上传 TOS / 调外部模型；本机不接外部服务，走降级方案。
它要求 breakdown.json 的 segments 字段：segment_index/start_time/end_time/duration/visual_content/
speech_text/shot_type/camera_movement/function_tag/frame_urls...（见 hook-analyzer-skill/SKILL.md）。

用法：
  1) 先跑 prep_media.py 得到 manifest.json / front3s 帧 / transcript.json
  2) 宿主模型看完前 3 秒帧与转写，写 annotations.json（按分镜标注画面与镜头语言）
  3) python build_breakdown.py --workdir <dir> [--annotations ann.json] [--out breakdown.json]
输出：breakdown.json（可再喂给 .skills/hook-analyzer-skill/scripts/analyze_hook_segments.py）
"""
import argparse
import json
from pathlib import Path


def load_annotation(path):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--annotations", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--max-frames", type=int, default=3, help="每个分镜最多挂几张关键帧（hook-analyzer 上限 3）")
    args = ap.parse_args()

    wd = Path(args.workdir).resolve()
    manifest = json.loads((wd / "manifest.json").read_text(encoding="utf-8"))
    dur = float(manifest["meta"]["duration"] or 0)
    end_lim = min(3.0, dur) if dur > 0 else 3.0
    front_dir = wd / "front3s"
    frame_files = sorted(front_dir.glob("front3s_*.jpg"))
    frame_times = [i / 4.0 for i in range(len(frame_files))]  # fps=4 → t=0,0.25,0.5...

    cuts = [c for c in manifest.get("cuts_0_3s", []) if 0.2 <= c <= end_lim - 0.15]
    bounds = [0.0] + cuts + [end_lim] if cuts else [0.0] + [t for t in (1.0, 2.0) if t < end_lim - 0.2] + [end_lim]

    transcript = {}
    if manifest.get("transcript") and Path(manifest["transcript"]).is_file():
        transcript = json.loads(Path(manifest["transcript"]).read_text(encoding="utf-8"))
    words = transcript.get("words") or []
    t_segs = transcript.get("segments") or []
    annot = load_annotation(args.annotations)

    segments = []
    for idx in range(len(bounds) - 1):
        s, e = round(bounds[idx], 2), round(bounds[idx + 1], 2)
        picks = [f for f, t in zip(frame_files, frame_times) if s - 0.01 <= t < e - 0.01]
        if not picks:
            # 极短分镜：取离区间中点最近的一帧
            mid = (s + e) / 2
            nearest = min(range(len(frame_files)), key=lambda i: abs(frame_times[i] - mid)) if frame_files else None
            picks = [frame_files[nearest]] if nearest is not None else []
        if len(picks) > args.max_frames:
            k = args.max_frames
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
        "shot_cuts_0_3s": cuts,
        "segment_count": len(segments),
        "segments": segments,
    }
    out = Path(args.out) if args.out else wd / "breakdown.json"
    out.write_text(json.dumps(breakdown, ensure_ascii=False, indent=1), encoding="utf-8")
    brief = [{"i": s["segment_index"], "t": [s["start_time"], s["end_time"]], "speech": s["speech_text"],
              "frames": s["frame_count"], "annotated": bool(s["visual_content"])} for s in segments]
    print(json.dumps({"out": str(out), "segments": brief}, ensure_ascii=False))


if __name__ == "__main__":
    main()