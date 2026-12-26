# -*- coding: utf-8 -*-
"""G3 技术体检：一次解码跑完 解码错误 / 黑帧 / 冻帧 / EBU R128 响度，再按平台口径验规格。

单次 ffmpeg 处理（`-loglevel level+info` + blackdetect + freezedetect + ebur128 + null 输出），
把 4 遍解码压成 1 遍；所有阈值来自 config/rules.yaml。
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from . import media, paths, rules as rules_mod

_ERR_RE = re.compile(r"\[(error|fatal|panic)\]\s+(.*)")
_BLACK_RE = re.compile(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)")
_FREEZE_START_RE = re.compile(r"lavfi\.freezedetect\.freeze_start:\s*([0-9.]+)")
_FREEZE_DUR_RE = re.compile(r"lavfi\.freezedetect\.freeze_duration:\s*([0-9.]+)")
_FREEZE_END_RE = re.compile(r"lavfi\.freezedetect\.freeze_end:\s*([0-9.]+)")
_LUFS_I_RE = re.compile(r"Integrated loudness:\s*\n\s*I:\s*(-?[0-9.]+)\s+LUFS")
_LUFS_LRA_RE = re.compile(r"Loudness range:\s*\n\s*LRA:\s*([0-9.]+)\s+LU")
_LUFS_PEAK_RE = re.compile(r"True peak:\s*\n\s*Peak:\s*(-?[0-9.]+)\s+dBFS")


def parse_blackdetect(text: str) -> list[dict]:
    segs = []
    for m in _BLACK_RE.finditer(text):
        s, e, d = (float(x) for x in m.groups())
        segs.append({"start": round(s, 3), "end": round(e, 3), "duration": round(d, 3)})
    return segs


def parse_freezedetect(text: str, duration: float | None = None) -> list[dict]:
    segs: list[dict] = []
    open_seg: dict | None = None
    for line in text.splitlines():
        m = _FREEZE_START_RE.search(line)
        if m:
            if open_seg is not None:
                segs.append(open_seg)
            open_seg = {"start": round(float(m.group(1)), 3), "end": None, "duration": None}
            continue
        m = _FREEZE_DUR_RE.search(line)
        if m and open_seg is not None:
            open_seg["duration"] = round(float(m.group(1)), 3)
            continue
        m = _FREEZE_END_RE.search(line)
        if m and open_seg is not None:
            open_seg["end"] = round(float(m.group(1)), 3)
            if open_seg["duration"] is None and open_seg["end"] is not None:
                open_seg["duration"] = round(open_seg["end"] - open_seg["start"], 3)
            segs.append(open_seg)
            open_seg = None
    if open_seg is not None:
        if open_seg["duration"] is not None and open_seg["end"] is None:
            open_seg["end"] = round(open_seg["start"] + open_seg["duration"], 3)
        elif open_seg["end"] is None and duration is not None:
            open_seg["end"] = round(duration, 3)
            open_seg["duration"] = round(open_seg["end"] - open_seg["start"], 3)
        segs.append(open_seg)
    return segs


def parse_ebur128(text: str) -> dict | None:
    if "Integrated loudness:" not in text:
        return None
    mi = _LUFS_I_RE.search(text)
    if not mi:
        return None
    out = {"integrated_lufs": float(mi.group(1))}
    m = _LUFS_LRA_RE.search(text)
    out["lra_lu"] = float(m.group(1)) if m else None
    m = _LUFS_PEAK_RE.search(text)
    out["true_peak_dbfs"] = float(m.group(1)) if m else None
    return out


def parse_probe_log(stderr: str, duration: float | None = None) -> dict:
    """解析 ffmpeg `-loglevel level+info` 的全量日志。"""
    errors: list[str] = []
    for line in stderr.splitlines():
        m = _ERR_RE.search(line)
        if m and "Error while filtering" not in line:
            errors.append(m.group(2).strip())
    black = parse_blackdetect(stderr)
    freeze = parse_freezedetect(stderr, duration)
    loud = parse_ebur128(stderr)
    return {
        "decode_errors": len(errors),
        "decode_error_samples": errors[:10],
        "blackdetect": {"hits": len(black), "segments": black},
        "freezedetect": {"hits": len(freeze), "segments": freeze},
        "loudness": loud,
    }


def mp4_faststart(path: str | Path) -> bool | None:
    """moov 是否在 mdat 之前（只对 ISO BMFF / mp4 家族有意义）。"""
    try:
        total = os.path.getsize(path)
        order: list[str] = []
        with open(path, "rb") as f:
            pos = 0
            while pos + 8 <= total and len(order) < 16:
                f.seek(pos)
                hdr = f.read(16)
                if len(hdr) < 8:
                    break
                size = int.from_bytes(hdr[0:4], "big")
                typ = hdr[4:8].decode("latin1")
                if size == 1:
                    if len(hdr) < 16:
                        break
                    size = int.from_bytes(hdr[8:16], "big")
                elif size == 0:
                    size = total - pos
                if size < 8 or not all(32 <= ord(c) < 127 for c in typ):
                    break
                order.append(typ)
                if typ == "moov" and "mdat" in order:
                    break
                if typ == "mdat" and "moov" in order:
                    break
                pos += size
        if "moov" not in order or "mdat" not in order:
            return None
        return order.index("moov") < order.index("mdat")
    except Exception:
        return None


def _ratio(aspect: str) -> float:
    a, b = aspect.split(":")
    return float(a) / float(b)


def _match_aspect(meta: dict, aspect: str, tol: float = 0.01) -> bool:
    w, h = meta.get("width"), meta.get("height")
    if not w or not h:
        return False
    return abs((w / h) / _ratio(aspect) - 1) <= tol


def check_spec(meta: dict, faststart: bool | None, rules: dict,
               platform: str | None = None, spec: dict | None = None) -> dict:
    """按平台口径 + 项目 spec 收严，检查画幅/帧率/编码/封装。"""
    vs = rules.get("video_spec", {})
    plats = rules.get("platforms", {})
    spec = spec or {}
    checks: list[dict] = []

    def add(cid: str, label: str, ok: bool, detail: str) -> None:
        checks.append({"id": cid, "label": label, "ok": bool(ok), "detail": detail})

    plat = plats.get(platform) if platform else None
    w, h = meta.get("width"), meta.get("height")

    # ---- 画幅 ----
    if plat:
        allowed = plat.get("allowed_aspects") or [plat.get("aspect")]
        # YouTube 横屏自动按长视频口径
        if platform == "youtube" and w and h and w > h and plat.get("long_aspect"):
            allowed = [plat["long_aspect"]]
        ok = any(a and _match_aspect(meta, a) for a in allowed)
        add("aspect", "画幅比例", ok, f"{w}x{h} vs {'/'.join(a for a in allowed if a)}")
    # ---- 分辨率 ----
    exp_w, exp_h = spec.get("width"), spec.get("height")
    if exp_w and exp_h:
        add("resolution", "分辨率", w == int(exp_w) and h == int(exp_h), f"{w}x{h} vs {exp_w}x{exp_h}")
    elif plat:
        if platform == "youtube" and w and h and w > h and plat.get("long_size"):
            lw, lh = plat["long_size"]
            add("resolution", "分辨率", w == int(lw) and h == int(lh), f"{w}x{h} vs {lw}x{lh}")
        elif plat.get("width") and plat.get("height"):
            add("resolution", "分辨率", w == int(plat["width"]) and h == int(plat["height"]),
                f"{w}x{h} vs {plat['width']}x{plat['height']}")
        elif plat.get("min_side"):
            add("resolution", "短边", min(w or 0, h or 0) >= int(plat["min_side"]), f"短边 {min(w or 0, h or 0)}")
    # ---- 帧率 ----
    fps = meta.get("fps")
    if spec.get("fps"):
        add("fps", "帧率", fps is not None and abs(float(fps) - float(spec["fps"])) <= 0.02,
            f"{fps} vs {spec['fps']}")
    elif fps is not None and vs.get("fps_allowed"):
        ok = any(abs(float(fps) - float(a)) <= 0.02 for a in vs["fps_allowed"])
        add("fps", "帧率", ok, f"{fps}（允许 {vs['fps_allowed']}）")
    # ---- 编码 / 像素格式 / faststart ----
    add("codec", "视频编码", meta.get("vcodec") == vs.get("codec", "h264"), str(meta.get("vcodec")))
    add("pix_fmt", "像素格式", meta.get("pix_fmt") == vs.get("pix_fmt", "yuv420p"), str(meta.get("pix_fmt")))
    fmt = str(meta.get("format_name", ""))
    if any(k in fmt for k in ("mp4", "mov")):
        ok = faststart is True if vs.get("faststart", True) else True
        add("faststart", "faststart（moov 前置）", ok, str(faststart))
    # ---- 时长 ----
    if plat and platform == "youtube" and w and h and w >= h and plat.get("max_shorts_sec") is None:
        pass
    if plat and plat.get("max_shorts_sec"):
        is_vertical = bool(w and h and h > w)
        if is_vertical:
            dur = float(meta.get("duration") or 0)
            add("duration", f"YouTube Shorts ≤ {plat['max_shorts_sec']}s", dur <= float(plat["max_shorts_sec"]),
                f"{dur:.2f}s")

    failures = [f"{c['label']}：{c['detail']}" for c in checks if not c["ok"]]
    return {
        "platform": platform,
        "project_spec": spec or None,
        "ok": not failures,
        "checks": checks,
        "failures": failures,
    }


def _build_ffmpeg_cmd(video: str, has_audio: bool, bd: dict, fd: dict) -> list[str]:
    vf = (f"blackdetect=d={bd['d']}:pic_th={bd['pic_th']},"
          f"freezedetect=n={fd['n']}:d={fd['d']}")
    cmd = [paths.ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "level+info",
           "-i", video, "-vf", vf]
    if has_audio:
        cmd += ["-af", "ebur128=peak=true"]
    cmd += ["-f", "null", "-"]
    return cmd


def probe(video: str | Path, platform: str | None = None, spec: dict | None = None,
          rules: dict | None = None, timeout: float | None = None) -> dict:
    t0 = time.time()
    video = str(Path(video).resolve())
    if not Path(video).is_file():
        raise FileNotFoundError(f"video not found: {video}")
    rules = rules or rules_mod.load_rules()
    meta = media.ffprobe_meta(video)
    digest = media.sha256_file(video)
    faststart = mp4_faststart(video)

    pcfg = rules.get("probe", {})
    bd = pcfg.get("blackdetect", {"d": 0.05, "pic_th": 0.98})
    fd = pcfg.get("freezedetect", {"n": "-60dB", "d": 2})
    cmd = _build_ffmpeg_cmd(video, bool(meta.get("has_audio")), bd, fd)
    code, _, err = media.run(cmd, timeout=timeout) if timeout else media.run(cmd)
    parsed = parse_probe_log(err, meta.get("duration"))

    result = {
        "video": video,
        "sha256": digest,
        "size_bytes": meta.get("size_bytes"),
        "duration": meta.get("duration"),
        "container": meta.get("format_name"),
        "video_stream": {
            "codec": meta.get("vcodec"),
            "profile": meta.get("vcodec_profile"),
            "pix_fmt": meta.get("pix_fmt"),
            "width": meta.get("width"),
            "height": meta.get("height"),
            "fps": meta.get("fps"),
            "avg_fps": meta.get("avg_fps"),
            "frames": meta.get("nb_frames"),
            "bit_rate": meta.get("video_bit_rate"),
            "color_space": meta.get("color_space"),
        },
        "audio_stream": ({
            "codec": meta.get("acodec"),
            "sample_rate": meta.get("audio_sample_rate"),
            "channels": meta.get("audio_channels"),
            "bit_rate": meta.get("audio_bit_rate"),
        } if meta.get("has_audio") else None),
        "faststart": faststart,
        "decode_errors": parsed["decode_errors"],
        "decode_error_samples": parsed["decode_error_samples"],
        "blackdetect": {"params": bd, **parsed["blackdetect"]},
        "freezedetect": {"params": fd, **parsed["freezedetect"]},
        "loudness": parsed["loudness"],
        "ffmpeg_rc": code,
        "spec_check": check_spec(meta, faststart, rules, platform=platform, spec=spec),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return result