# -*- coding: utf-8 -*-
"""仓库内路径解析：所有路径都相对仓库根目录，不再写死 D:\\@kaifa\\menjin。

可用环境变量覆盖：
  MENJIN_ROOT        仓库根目录
  MENJIN_DOVER_DIR   DOVER 源码与权重目录（默认 <root>/DOVER）
  MENJIN_ASR_MODEL   faster-whisper 模型目录（默认 <root>/models/faster-whisper-large-v3-turbo）
  MENJIN_CACHE_DIR   缓存目录（默认 <root>/tmp/.cache）
  FFMPEG_BIN / FFPROBE_BIN
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path


def repo_root() -> Path:
    env = os.environ.get("MENJIN_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


ROOT = repo_root()
CONFIG_DIR = ROOT / "config"
RULES_PATH = Path(os.environ.get("MENJIN_RULES", CONFIG_DIR / "rules.yaml")).resolve()
PROJECTS_PATH = Path(os.environ.get("MENJIN_PROJECTS", ROOT / "projects.yaml")).resolve()
RULES_DOC = ROOT / "门禁规则.md"
DOVER_DIR = Path(os.environ.get("MENJIN_DOVER_DIR", ROOT / "DOVER")).resolve()
ASR_MODEL_DIR = Path(
    os.environ.get("MENJIN_ASR_MODEL", ROOT / "models" / "faster-whisper-large-v3-turbo")
).resolve()
CACHE_DIR = Path(os.environ.get("MENJIN_CACHE_DIR", ROOT / "tmp" / ".cache")).resolve()
OUT_DIR = ROOT / "out"
TMP_DIR = ROOT / "tmp"
HEAVY_IMPORTS_HINT = (
    "缺少依赖。装法见 SETUP.md / README「部署」；DOVER 只需要 CPU 版 torch + timm + einops + decord。"
)


def _resolve_tool(env_key: str, name: str) -> str:
    """环境变量 > PATH 上的 name > 本仓常见工具目录（D:\\@kaifa\\tools\\ffmpeg\\bin）。"""
    override = os.environ.get(env_key)
    if override:
        return override
    if shutil.which(name):
        return name
    candidate = Path("D:/@kaifa/tools/ffmpeg/bin") / (name + ".exe")
    return str(candidate) if candidate.is_file() else name


def ffmpeg_bin() -> str:
    return _resolve_tool("FFMPEG_BIN", "ffmpeg")


def ffprobe_bin() -> str:
    return _resolve_tool("FFPROBE_BIN", "ffprobe")


def rel(path: Path | str, base: Path | None = None) -> str:
    """尽量返回相对仓库根目录的路径，便于跨机阅读；不在仓库内则返回绝对路径。"""
    base = base or ROOT
    try:
        return str(Path(path).resolve().relative_to(base.resolve()))
    except Exception:
        return str(Path(path).resolve())