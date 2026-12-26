# -*- coding: utf-8 -*-
"""兼容入口（原命令不变）→ 实际逻辑在 menjin.media.prep，推荐直接用 `menjin prep`。

用法：
  python scripts/prep_media.py <视频路径> --workdir <tmp\\片名> [--srt 字幕.srt] [--language zh] [--no-asr] [--force]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from menjin import media  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--srt", default=None, help="用户给了 SRT/字幕就解析它，不跑 ASR")
    ap.add_argument("--language", default="zh", help="ASR 语言，默认 zh；传 auto 走自动检测")
    ap.add_argument("--no-asr", action="store_true")
    ap.add_argument("--force", action="store_true", help="忽略缓存强制重跑")
    args = ap.parse_args()
    try:
        manifest = media.prep(args.video, args.workdir, srt=args.srt, language=args.language,
                              no_asr=args.no_asr, force=args.force)
    except FileNotFoundError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2
    brief = {k: manifest.get(k) for k in (
        "video", "full_fps", "front3s_count", "frames_count", "sheets_count",
        "cuts_0_3s", "asr_status", "elapsed_sec", "cached")}
    print(json.dumps(brief, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())