# -*- coding: utf-8 -*-
"""兼容入口（原命令不变）→ 实际逻辑在 menjin.breakdown.build。

用法：
  1) 先跑 prep（`menjin prep` 或 scripts/prep_media.py）
  2) 宿主模型看完前 3 秒帧与转写，写 annotations.json
  3) python scripts/build_breakdown.py --workdir <dir> [--annotations ann.json] [--hook-segments]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from menjin import breakdown  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--annotations", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--max-frames", type=int, default=3, help="每个分镜最多挂几张关键帧（hook-analyzer 上限 3）")
    ap.add_argument("--hook-segments", action="store_true", help="同时生成 hook_segments.json")
    args = ap.parse_args()

    bd = breakdown.build(args.workdir, annotations=args.annotations, out=args.out, max_frames=args.max_frames)
    out_path = Path(args.out) if args.out else Path(args.workdir) / "breakdown.json"
    if args.hook_segments:
        breakdown.write_hook_segments(out_path)
    brief = [{"i": s["segment_index"], "t": [s["start_time"], s["end_time"]], "speech": s["speech_text"],
              "frames": s["frame_count"], "annotated": bool(s["visual_content"])} for s in bd["segments"]]
    print(json.dumps({"out": str(out_path.resolve()), "segments": brief}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())