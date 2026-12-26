# -*- coding: utf-8 -*-
"""兼容入口（原命令不变）→ 实际逻辑在 menjin.dover.dover_score。

用法：
  python scripts/dover_score.py -v <视频路径> [--mobile] [--out result.json] [--seed 0] [--no-cache]

stdout 仅一行 JSON：fused / technical_raw / aesthetic_raw / datasets / elapsed_sec / cached。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from menjin import dover  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--video_path", required=True)
    ap.add_argument("--mobile", action="store_true", help="用 DOVER-Mobile 快筛模型（只看 fused）")
    ap.add_argument("--opt", default=None, help="自定义 yml（默认 dover.yml / dover-mobile.yml）")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None, help="同时把 JSON 写到这个文件")
    ap.add_argument("--no-cache", action="store_true", help="忽略缓存强制重算")
    args = ap.parse_args()
    try:
        result = dover.dover_score(args.video_path, mobile=args.mobile, opt=args.opt, device=args.device,
                                   seed=args.seed, out=args.out, use_cache=not args.no_cache)
    except FileNotFoundError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())