# -*- coding: utf-8 -*-
"""项目档案：projects.yaml 的读取与解析，新增项目只需改 YAML，不改代码。"""
from __future__ import annotations

from pathlib import Path

import yaml

from . import paths

CATEGORIES = {
    "dover": "dover",
    # 常见别名 → 标准品类
    "live": "dover",
    "doc": "dover",
    "default": "dover",
    "motion_graphics": "motion_graphics",
    "motion-graphics": "motion_graphics",
    "motion": "motion_graphics",
    "排版动效": "motion_graphics",
}


def load_projects(path: str | Path | None = None) -> dict:
    p = Path(path) if path else paths.PROJECTS_PATH
    if not p.is_file():
        raise FileNotFoundError(f"projects file not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("projects", {})
    return data


def list_projects(path: str | Path | None = None) -> list[dict]:
    data = load_projects(path)
    rows = []
    for pid, prof in data["projects"].items():
        rows.append({
            "id": pid,
            "name": prof.get("name", pid),
            "aliases": prof.get("aliases", []),
            "category": normalize_category(prof.get("category", "dover")),
            "language": prof.get("language", "auto"),
            "platforms": prof.get("platforms", ["tiktok"]),
            "naming": prof.get("naming", "{date}_{slug}"),
            "script": prof.get("script") or {},
            "spec": prof.get("spec") or {},
        })
    return rows


def normalize_category(value: str | None) -> str:
    key = str(value or "dover").strip().lower()
    if key not in CATEGORIES:
        raise ValueError(f"未知 category: {value}（可选：dover / motion_graphics）")
    return CATEGORIES[key]


def resolve_project(name: str | None, path: str | Path | None = None) -> tuple[str, dict]:
    """按 id 或别名解析项目档案（大小写不敏感）；找不到直接报错并列出可选项。"""
    data = load_projects(path)
    projects = data["projects"]
    wanted = (name or "generic").strip()
    # 1) id 精确/忽略大小写
    for pid, prof in projects.items():
        if wanted.lower() == pid.lower():
            return pid, _normalize(prof, pid)
    # 2) 别名
    for pid, prof in projects.items():
        for alias in prof.get("aliases", []) or []:
            if wanted.lower() == str(alias).strip().lower():
                return pid, _normalize(prof, pid)
    known = ", ".join(projects.keys())
    raise KeyError(f"未知项目「{name}」，已登记：{known}（新增项目见 projects.yaml）")


def _normalize(prof: dict, pid: str) -> dict:
    out = dict(prof)
    out["id"] = pid
    out["name"] = prof.get("name", pid)
    out["category"] = normalize_category(prof.get("category", "dover"))
    out["language"] = prof.get("language", "auto")
    out["platforms"] = list(prof.get("platforms", ["tiktok"]))
    out["naming"] = prof.get("naming", "{date}_{slug}")
    out["script"] = dict(prof.get("script") or {})
    out["spec"] = dict(prof.get("spec") or {})
    return out


def out_dir_name(profile: dict, date: str, slug: str) -> str:
    template = profile.get("naming", "{date}_{slug}")
    return template.format(date=date, slug=slug)