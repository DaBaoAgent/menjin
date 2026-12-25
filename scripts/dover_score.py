# -*- coding: utf-8 -*-
"""G3 画质技术门禁：DOVER 打分封装（单次前向，输出 JSON）。

用法：
  python dover_score.py -v <视频路径> [--mobile] [--out result.json] [--seed 0]

说明：
  - 复用 DOVER 仓库 evaluate_one_video.py 的同一套预处理/模型/融合公式；
  - 本机无 CUDA，默认 device=cpu（可用 --device 覆盖）；
  - 固定 numpy/torch 随机种子，保证同一视频重复打分一致（官方脚本未设种子，抽样有 ±0.01 抖动）；
  - --mobile 用 DOVER-Mobile.pth + dover-mobile.yml（CPU 快档，约 30s；完整版约 80s）。
输出（stdout 仅一行 JSON）：
  fused            ITU 归一化综合分 [0,1]（官方 fuse_results 公式）
  technical_raw / aesthetic_raw   两个分支的原始回归分
  datasets         5 个参考库上的技术/美学分位（percentile, 0-100）与 z 分数
"""
import argparse
import contextlib
import json
import os
import pickle
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

DOVER_DIR = Path(r"D:\@kaifa\menjin\DOVER")

import numpy as np  # noqa: E402
import torch  # noqa: E402
import yaml  # noqa: E402

from dover.datasets import UnifiedFrameSampler, spatial_temporal_view_decomposition  # noqa: E402
from dover.models import DOVER  # noqa: E402

MEAN = torch.FloatTensor([123.675, 116.28, 103.53])
STD = torch.FloatTensor([58.395, 57.12, 57.375])

DATASETS = {
    "livevqc": "LIVE_VQC",
    "kv1k": "KoNViD-1k",
    "ltest": "LSVQ_Test",
    "l1080p": "LSVQ_1080P",
    "ytugc": "YouTube_UGC",
}


def fuse_results(technical: float, aesthetic: float) -> float:
    x = (technical - 0.1107) / 0.07355 * 0.6104 + (aesthetic + 0.08285) / 0.03774 * 0.3896
    return float(1 / (1 + np.exp(-x)))


def _gaussian_rescale(pr):
    pr = np.asarray(pr)
    return float((pr[0] - pr[1:].mean()) / pr[1:].std())


def _uniform_rescale(pr):
    pr = np.asarray(pr)
    order = np.arange(len(pr))[np.argsort(pr.argsort())]
    return float(order[0] / len(pr))


def percentile_report(technical: float, aesthetic: float):
    out = {}
    for abbr, full_name in DATASETS.items():
        with open(DOVER_DIR / "dover_predictions" / f"val-{abbr}.pkl", "rb") as f:
            pr_labels = pickle.load(f)
        aqe_set = np.asarray(pr_labels["resize"], dtype=float)
        tqe_set = np.asarray(pr_labels["fragments"], dtype=float)
        tqe_p = np.concatenate((np.array([technical]), tqe_set), 0)
        aqe_p = np.concatenate((np.array([aesthetic]), aqe_set), 0)
        out[full_name] = {
            "technical_percentile": round(_uniform_rescale(tqe_p) * 100, 1),
            "technical_z": round(_gaussian_rescale(tqe_p), 3),
            "aesthetic_percentile": round(_uniform_rescale(aqe_p) * 100, 1),
            "aesthetic_z": round(_gaussian_rescale(aqe_p), 3),
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--video_path", required=True)
    ap.add_argument("--mobile", action="store_true", help="用 DOVER-Mobile 快档模型")
    ap.add_argument("--opt", default=None, help="自定义 yml（默认 dover.yml / dover-mobile.yml）")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None, help="同时把 JSON 写到这个文件")
    args = ap.parse_args()

    video = str(Path(args.video_path).resolve())
    if not Path(video).is_file():
        print(json.dumps({"error": f"video not found: {video}"}, ensure_ascii=False))
        sys.exit(2)

    opt_path = Path(args.opt) if args.opt else DOVER_DIR / ("dover-mobile.yml" if args.mobile else "dover.yml")
    model_name = "DOVER-Mobile" if "mobile" in opt_path.name.lower() else "DOVER"

    out_path = str(Path(args.out).resolve()) if args.out else None  # 先转绝对路径：下面会 chdir(DOVER_DIR)
    os.chdir(DOVER_DIR)  # 配置里的相对路径（权重、val-*.pkl）都以 DOVER 目录为基准
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    t0 = time.time()
    # 模型构建/推理期间的杂项输出全部导到 stderr，stdout 只留最终 JSON
    with contextlib.redirect_stdout(sys.stderr):
        with open(opt_path, "r", encoding="utf-8") as f:
            opt = yaml.safe_load(f)
        evaluator = DOVER(**opt["model"]["args"]).to(args.device)
        state = torch.load(opt["test_load_path"], map_location=args.device)
        evaluator.load_state_dict(state)
        evaluator.eval()

        dopt = opt["data"]["val-l1080p"]["args"]
        temporal_samplers = {}
        for stype, sopt in dopt["sample_types"].items():
            if "t_frag" not in sopt:
                temporal_samplers[stype] = UnifiedFrameSampler(
                    sopt["clip_len"], sopt["num_clips"], sopt["frame_interval"]
                )
            else:
                temporal_samplers[stype] = UnifiedFrameSampler(
                    sopt["clip_len"] // sopt["t_frag"],
                    sopt["t_frag"],
                    sopt["frame_interval"],
                    sopt["num_clips"],
                )

        views, _ = spatial_temporal_view_decomposition(video, dopt["sample_types"], temporal_samplers)
        for k, v in views.items():
            num_clips = dopt["sample_types"][k].get("num_clips", 1)
            views[k] = (
                ((v.permute(1, 2, 3, 0) - MEAN) / STD)
                .permute(3, 0, 1, 2)
                .reshape(v.shape[0], num_clips, -1, *v.shape[2:])
                .transpose(0, 1)
                .to(args.device)
            )
        with torch.no_grad():
            results = [r.mean().item() for r in evaluator(views)]

    technical, aesthetic = float(results[0]), float(results[1])
    result = {
        "model": model_name,
        "opt": opt_path.name,
        "video": video,
        "device": args.device,
        "seed": args.seed,
        "fused": round(fuse_results(technical, aesthetic), 4),
        "technical_raw": round(technical, 4),
        "aesthetic_raw": round(aesthetic, 4),
        "datasets": percentile_report(technical, aesthetic),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    text = json.dumps(result, ensure_ascii=False)
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()