# -*- coding: utf-8 -*-
"""G3 画质技术门禁：DOVER 打分封装（单次前向，输出 JSON）。

相对原 `scripts/dover_score.py` 的改进：
  - 不再 os.chdir：配置里的相对权重路径按 DOVER 目录解析，可在任意 cwd 调用、多进程并行安全；
  - 结果缓存：按 视频 sha256 + 模型配置 + seed 复用（tmp/.cache/dover/），复跑同一素材秒回；
  - 重依赖（torch / dover）延迟导入，轻量命令和单元测试不需要装 torch；
  - 权重缺失时直接给可执行的修复提示。

输出（stdout 仅一行 JSON）：
  fused                          ITU 归一化综合分 [0,1]（官方 fuse_results 公式）
  technical_raw / aesthetic_raw  两个分支的原始回归分
  datasets                       5 个参考库上的技术/美学分位（percentile, 0-100）与 z 分数
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import sys
import time
import warnings
from pathlib import Path

from . import paths

MEAN = [123.675, 116.28, 103.53]
STD = [58.395, 57.12, 57.375]

DATASETS = {
    "livevqc": "LIVE_VQC",
    "kv1k": "KoNViD-1k",
    "ltest": "LSVQ_Test",
    "l1080p": "LSVQ_1080P",
    "ytugc": "YouTube_UGC",
}


def fuse_results(technical: float, aesthetic: float) -> float:
    x = (technical - 0.1107) / 0.07355 * 0.6104 + (aesthetic + 0.08285) / 0.03774 * 0.3896
    return float(1 / (1 + math.exp(-x)))


def _gaussian_rescale(pr) -> float:
    import numpy as np
    pr = np.asarray(pr)
    return float((pr[0] - pr[1:].mean()) / pr[1:].std())


def _uniform_rescale(pr) -> float:
    import numpy as np
    pr = np.asarray(pr)
    order = np.arange(len(pr))[np.argsort(pr.argsort())]
    return float(order[0] / len(pr))


_PKL_CACHE: dict[str, dict] = {}


def _load_pred_labels(abbr: str) -> dict:
    if abbr not in _PKL_CACHE:
        import pickle
        with open(paths.DOVER_DIR / "dover_predictions" / f"val-{abbr}.pkl", "rb") as f:
            _PKL_CACHE[abbr] = pickle.load(f)
    return _PKL_CACHE[abbr]


def percentile_report(technical: float, aesthetic: float) -> dict:
    import numpy as np
    out = {}
    for abbr, full_name in DATASETS.items():
        pr_labels = _load_pred_labels(abbr)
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


def _weights_path(opt: dict, dover_dir: Path) -> Path:
    p = Path(str(opt.get("test_load_path", "")))
    return p if p.is_absolute() else (dover_dir / p).resolve()


def _cache_path(video_sha: str, model_name: str, opt_path: Path, seed: int) -> Path:
    opt_hash = hashlib.sha256(opt_path.read_bytes()).hexdigest()[:8]
    return paths.CACHE_DIR / "dover" / f"{video_sha[:24]}-{model_name}-{opt_hash}-s{seed}.json"


def dover_score(
    video: str | Path,
    mobile: bool = False,
    opt: str | Path | None = None,
    device: str = "cpu",
    seed: int = 0,
    out: str | Path | None = None,
    use_cache: bool = True,
) -> dict:
    from . import media  # 轻量模块

    video_path = str(Path(video).resolve())
    if not Path(video_path).is_file():
        raise FileNotFoundError(f"video not found: {video_path}")
    dover_dir = paths.DOVER_DIR
    opt_path = Path(opt).resolve() if opt else (dover_dir / ("dover-mobile.yml" if mobile else "dover.yml"))
    if not opt_path.is_file():
        raise FileNotFoundError(f"DOVER 配置不存在：{opt_path}")
    model_name = "DOVER-Mobile" if "mobile" in opt_path.name.lower() else "DOVER"

    import yaml
    opt_cfg = yaml.safe_load(opt_path.read_text(encoding="utf-8"))
    weights = _weights_path(opt_cfg, dover_dir)
    if not weights.is_file():
        raise FileNotFoundError(
            f"DOVER 权重不存在：{weights}（从 GitHub Release 下载 DOVER.pth / DOVER-Mobile.pth 放到 "
            f"{dover_dir / 'pretrained_weights'}，见 README「部署」）"
        )

    video_sha = media.sha256_file(video_path)
    cache_file = _cache_path(video_sha, model_name, opt_path, seed) if use_cache else None
    if cache_file and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached["cached"] = True
            cached["elapsed_sec"] = 0.0
            if out:
                _write_out(out, cached)
            return cached
        except Exception:
            pass

    t0 = time.time()
    warnings.filterwarnings("ignore")
    import numpy as np
    import torch
    with contextlib.redirect_stdout(sys.stderr):
        try:
            import dover as _dover_pkg  # noqa: F401  确认 DOVER 可导入
        except ImportError:
            sys.path.insert(0, str(dover_dir))
        from dover.datasets import UnifiedFrameSampler, spatial_temporal_view_decomposition
        from dover.models import DOVER

        np.random.seed(seed)
        torch.manual_seed(seed)
        evaluator = DOVER(**opt_cfg["model"]["args"]).to(device)
        state = torch.load(str(weights), map_location=device)
        evaluator.load_state_dict(state)
        evaluator.eval()

        dopt = opt_cfg["data"]["val-l1080p"]["args"]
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

        views, _ = spatial_temporal_view_decomposition(video_path, dopt["sample_types"], temporal_samplers)
        mean = torch.FloatTensor(MEAN)
        std = torch.FloatTensor(STD)
        for k, v in views.items():
            num_clips = dopt["sample_types"][k].get("num_clips", 1)
            views[k] = (
                ((v.permute(1, 2, 3, 0) - mean) / std)
                .permute(3, 0, 1, 2)
                .reshape(v.shape[0], num_clips, -1, *v.shape[2:])
                .transpose(0, 1)
                .to(device)
            )
        with torch.no_grad():
            results = [r.mean().item() for r in evaluator(views)]

    technical, aesthetic = float(results[0]), float(results[1])
    result = {
        "model": model_name,
        "opt": opt_path.name,
        "video": video_path,
        "device": device,
        "seed": seed,
        "fused": round(fuse_results(technical, aesthetic), 4),
        "technical_raw": round(technical, 4),
        "aesthetic_raw": round(aesthetic, 4),
        "datasets": percentile_report(technical, aesthetic),
        "elapsed_sec": round(time.time() - t0, 1),
        "cached": False,
    }
    if cache_file:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    if out:
        _write_out(out, result)
    return result


def _write_out(out: str | Path, result: dict) -> None:
    p = Path(out).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")