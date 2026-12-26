# -*- coding: utf-8 -*-
"""封面技术体检（确定性）：尺寸 / 比例 / 分辨率 / 对比度 / 亮度 / 主色。

只做客观技术检查，不做美学打分——封面模板（A–E）、大字占比、人群锚定等仍由宿主模型看 图给分。
"""
from __future__ import annotations

from pathlib import Path

from . import rules as rules_mod


def _aspect_value(text: str) -> float:
    a, b = text.split(":")
    return float(a) / float(b)


def image_stats(path: str | Path) -> dict:
    import numpy as np
    from PIL import Image

    p = Path(path)
    with Image.open(p) as im:
        fmt = im.format
        mode = im.mode
        width, height = im.size
        rgb = im.convert("RGB")
        # 主色（缩到 64 像素再量化，快）
        small = rgb.resize((64, 64))
        q = small.quantize(colors=3)
        pal = q.getpalette() or []
        counts = q.getcolors() or []
        total = sum(c for c, _ in counts) or 1
        dominant = []
        for cnt, idx in sorted(counts, reverse=True):
            r, g, b = pal[idx * 3: idx * 3 + 3]
            dominant.append({"hex": f"#{r:02X}{g:02X}{b:02X}", "share": round(cnt / total, 3)})

        # 计算用的小图（长边 512 足够估亮度/对比度/边缘密度）
        scale = min(1.0, 512.0 / max(width, height))
        w2, h2 = max(1, int(width * scale)), max(1, int(height * scale))
        arr = np.asarray(rgb.resize((w2, h2)), dtype=np.float32)
        r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        p5, p95 = np.percentile(luma, [5, 95])
        mx = arr.max(axis=2)
        mn = arr.min(axis=2)
        sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
        gx = np.abs(np.diff(luma, axis=1)).mean() if w2 > 1 else 0.0
        gy = np.abs(np.diff(luma, axis=0)).mean() if h2 > 1 else 0.0

    return {
        "path": str(p.resolve()),
        "format": fmt,
        "mode": mode,
        "width": width,
        "height": height,
        "ratio": round(width / height, 4) if height else None,
        "size_bytes": p.stat().st_size,
        "brightness_mean": round(float(luma.mean()), 1),
        "contrast": round(float(p95 - p5), 1),
        "saturation_mean": round(float(sat.mean()), 3),
        "edge_density": round(float((gx + gy) / 255.0), 4),
        "dominant_colors": dominant,
    }


def gate_cover(
    path: str | Path,
    platforms: list[str] | None = None,
    rules: dict | None = None,
    profile: dict | None = None,
) -> dict:
    rules = rules or rules_mod.load_rules()
    profile = profile or {}
    platforms = list(platforms or profile.get("platforms") or ["tiktok"])
    st = image_stats(path)
    cc = rules.get("cover", {})
    plats = rules.get("platforms", {})
    checks: list[dict] = []

    def add(platform: str, cid: str, severity: str, ok: bool, label: str, detail: str) -> None:
        checks.append({"platform": platform, "id": cid, "severity": severity, "ok": bool(ok),
                       "label": label, "detail": detail})

    w, h, ratio = st["width"], st["height"], st["ratio"]

    primary = platforms[0] if platforms else None
    for plat in platforms:
        cfg = plats.get(plat)
        if not cfg:
            add(plat, "platform_known", "WARN", False, "平台已登记", f"rules.yaml 无此平台：{plat}")
            continue
        # 一张图只能匹配一个主平台比例：主平台按 BLOCK，其余平台降为 WARN 提示"该平台需另出一张"
        sev = "BLOCK" if plat == primary else "WARN"
        suffix = "" if plat == primary else f"（{plat} 封面需另出一张）"
        cr = cfg.get("cover_ratio")
        if cr:
            target = _aspect_value(cr)
            ok = ratio is not None and abs(ratio / target - 1) <= 0.01
            add(plat, "aspect", sev, ok, f"封面比例 {cr}{suffix}", f"{w}x{h}（{ratio}）")
        csize = cfg.get("cover_size")
        if csize:
            cw, ch = int(csize[0]), int(csize[1])
            ok = w >= cw and h >= ch
            add(plat, "resolution", sev, ok, f"封面分辨率 ≥ {cw}x{ch}{suffix}", f"{w}x{h}")

    if cc.get("min_side"):
        add("*", "min_side", "WARN", min(w, h) >= int(cc["min_side"]),
            f"短边 ≥ {cc['min_side']}px", f"短边 {min(w, h)}px")
    if cc.get("min_contrast") is not None:
        add("*", "contrast", "WARN", st["contrast"] >= float(cc["min_contrast"]),
            f"对比度（亮度 p95−p5）≥ {cc['min_contrast']}", f"{st['contrast']}")
    if cc.get("min_brightness") is not None and cc.get("max_brightness") is not None:
        ok = float(cc["min_brightness"]) <= st["brightness_mean"] <= float(cc["max_brightness"])
        add("*", "brightness", "WARN", ok,
            f"平均亮度 {cc['min_brightness']}–{cc['max_brightness']}", f"{st['brightness_mean']}")

    issues = [
        {"severity": c["severity"], "platform": c["platform"], "id": c["id"],
         "message": f"[{c['platform']}] {c['label']}：{c['detail']}"}
        for c in checks if not c["ok"]
    ]
    if any(i["severity"] == "BLOCK" for i in issues):
        verdict = "BLOCK"
    elif any(i["severity"] == "WARN" for i in issues):
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "gate": "cover",
        "verdict": verdict,
        "platforms": platforms,
        "measurements": st,
        "checks": checks,
        "issues": issues,
        "note": "技术检查（比例/分辨率/对比度/亮度/主色）；封面模板、大字占比、人群锚定等美学分仍由宿主模型给。",
    }


def render_cover_md(r: dict) -> str:
    badge = {"PASS": "✅ PASS", "WARN": "⚠️ WARN", "BLOCK": "❌ BLOCK"}.get(r["verdict"], r["verdict"])
    m = r["measurements"]
    colors = "、".join(f"{c['hex']}({c['share']})" for c in m["dominant_colors"])
    lines = [f"# {badge} — 封面技术体检", "",
             f"- 文件：`{m['path']}`（{m['format']} {m['width']}×{m['height']}，{m['size_bytes']} bytes）",
             f"- 平台：{' / '.join(r.get('platforms') or [])}",
             f"- 平均亮度 {m['brightness_mean']} ｜ 对比度 p95−p5 {m['contrast']} ｜ 饱和度 {m['saturation_mean']} ｜ 边缘密度 {m['edge_density']}",
             f"- 主色：{colors}",
             "", "| 平台 | 结果 | 级别 | 检查 | 实测 |", "|---|---|---|---|---|"]
    for c in r.get("checks") or []:
        lines.append(f"| {c['platform']} | {'✅' if c['ok'] else '❌'} | {c['severity']} | {c['label']} | {str(c['detail']).replace('|', '/')} |")
    lines += ["", f"> {r.get('note', '')}", ""]
    return "\n".join(lines)