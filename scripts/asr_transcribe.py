# -*- coding: utf-8 -*-
"""兼容入口（原命令不变）→ 实际逻辑在 menjin.asr.transcribe。

用法：
  python scripts/asr_transcribe.py <视频或音频路径> --out <transcript.json> [--srt out.srt]
                                   [--language zh] [--workdir tmp目录]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from menjin import asr  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out", required=True)
    ap.add_argument("--srt", default=None)
    ap.add_argument("--language", default=None, help="默认自动检测；中文视频建议传 zh")
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--workdir", default=None, help="wav 临时文件放置目录（默认系统临时目录）")
    args = ap.parse_args()
    try:
        result = asr.transcribe(args.media, args.out, srt=args.srt, language=args.language,
                                model_dir=args.model_dir, threads=args.threads, workdir=args.workdir)
    except (FileNotFoundError, RuntimeError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2
    brief = {k: result.get(k) for k in ("language", "duration", "text", "first_3s_text", "elapsed_sec")}
    brief["segment_count"] = result.get("segment_count")
    brief["out"] = result.get("out")
    print(json.dumps(brief, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())