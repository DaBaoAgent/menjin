# -*- coding: utf-8 -*-
"""环境自检：一条命令看清本机能不能跑 probe / prep / dover / ASR / 封面。"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

from . import paths, rules as rules_mod


def _module_ok(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _which(bin_name: str) -> str | None:
    p = Path(bin_name)
    if p.is_file():
        return str(p)
    return shutil.which(bin_name)


def _version_cmd(bin_path: str) -> str:
    import subprocess
    try:
        out = subprocess.run([bin_path, "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf-8", errors="ignore", timeout=10).stdout
        return (out.splitlines() or [""])[0].strip()
    except Exception as e:  # noqa: BLE001
        return f"ERROR: {e}"


def check_environment() -> dict:
    checks: list[dict] = []

    def add(cid: str, label: str, ok: bool, detail: str, required: bool, fix: str = "") -> None:
        checks.append({"id": cid, "label": label, "ok": bool(ok), "detail": detail,
                       "required": required, "fix": fix if not ok else ""})

    # Python
    v = sys.version_info
    add("python", "Python ≥ 3.9", v >= (3, 9), f"{v.major}.{v.minor}.{v.micro} ({sys.executable})", True)

    # ffmpeg / ffprobe
    for cid, b in (("ffmpeg", paths.ffmpeg_bin()), ("ffprobe", paths.ffprobe_bin())):
        found = _which(b)
        add(cid, f"{cid} 可执行", bool(found), _version_cmd(found) if found else f"找不到：{b}", True,
            "装 ffmpeg 并加入 PATH，或设环境变量 FFMPEG_BIN / FFPROBE_BIN")

    # 配置
    try:
        rules = rules_mod.load_rules()
        add("rules", "config/rules.yaml 可读", True,
            f"v{rules_mod.rules_version(rules)}（{paths.RULES_PATH}）", True)
        problems = rules_mod.verify_doc(rules)
        add("rules_sync", "rules.yaml ↔ 门禁规则.md 一致", not problems,
            "一致" if not problems else "；".join(problems), True,
            "改阈值后同步 门禁规则.md 与 config/rules.yaml，再跑 menjin rules --verify")
    except Exception as e:  # noqa: BLE001
        add("rules", "config/rules.yaml 可读", False, str(e), True)

    try:
        from . import profiles
        projs = profiles.list_projects()
        add("projects", "projects.yaml 可读", True, f"{len(projs)} 个项目：{', '.join(p['id'] for p in projs)}", True)
    except Exception as e:  # noqa: BLE001
        add("projects", "projects.yaml 可读", False, str(e), True)

    # Python 包
    add("yaml", "PyYAML", _module_ok("yaml"), "import yaml", True, "pip install pyyaml")
    add("numpy", "numpy（DOVER / 封面体检）", _module_ok("numpy"), "import numpy", False, "pip install numpy")
    add("PIL", "Pillow（封面体检）", _module_ok("PIL"), "import PIL", False, "pip install pillow")

    for mod in ("torch", "timm", "einops", "decord"):
        add(mod, f"{mod}（DOVER 依赖）", _module_ok(mod), f"import {mod}", False,
            "见 README「部署」；DOVER 用 CPU 版 torch 即可")
    add("dover", "DOVER 包可导入", _module_ok("dover") or (paths.DOVER_DIR / "dover").is_dir(),
        str(paths.DOVER_DIR), False, "pip install -e DOVER --no-deps --no-build-isolation")

    # 权重
    weights_dir = paths.DOVER_DIR / "pretrained_weights"
    for name in ("DOVER.pth", "DOVER-Mobile.pth"):
        f = weights_dir / name
        add(name, f"权重 {name}", f.is_file(), f"{f}（{f.stat().st_size if f.is_file() else 0} bytes）", False,
            "从 GitHub Release 下载放到 DOVER/pretrained_weights/")
    pkls = [paths.DOVER_DIR / "dover_predictions" / f"val-{a}.pkl"
            for a in ("livevqc", "kv1k", "ltest", "l1080p", "ytugc")]
    add("dover_predictions", "DOVER 分位参考库（5 个 val-*.pkl）", all(p.is_file() for p in pkls),
        f"{sum(p.is_file() for p in pkls)}/5", False, "仓库自带；缺了重新 clone")

    # ASR
    model_bin = paths.ASR_MODEL_DIR / "model.bin"
    add("asr_model", "faster-whisper large-v3-turbo 模型", model_bin.is_file(),
        f"{paths.ASR_MODEL_DIR}（model.bin {'存在' if model_bin.is_file() else '缺失'}）", False,
        "把 faster-whisper large-v3-turbo-ct2 放到 models/faster-whisper-large-v3-turbo/（准入网络搜索或复制同款）")
    add("faster_whisper", "faster_whisper 包", _module_ok("faster_whisper"), "import faster_whisper", False,
        "pip install faster-whisper")

    # 第三方组件
    hook = (paths.ROOT / "hook-analyzer" / "python" / "02-use-cases" / "video_breakdown_agent"
            / ".skills" / "hook-analyzer-skill" / "scripts" / "analyze_hook_segments.py")
    add("hook_analyzer", "hook-analyzer 官方脚本", hook.is_file(), str(hook), False)
    soc = paths.ROOT / "social-account-doctor"
    add("social_account_doctor", "social-account-doctor 框架", soc.is_dir(), str(soc), False)

    # 目录可写
    for d in (paths.OUT_DIR, paths.TMP_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe_f = d / ".write_test"
            probe_f.write_text("ok", encoding="utf-8")
            probe_f.unlink()
            add(f"write_{d.name}", f"{d.name}/ 可写", True, str(d), True)
        except Exception as e:  # noqa: BLE001
            add(f"write_{d.name}", f"{d.name}/ 可写", False, str(e), True)

    ok = all(c["ok"] for c in checks if c["required"])
    return {"ok": ok, "root": str(paths.ROOT), "checks": checks,
            "missing_optional": [c["id"] for c in checks if not c["ok"] and not c["required"]]}