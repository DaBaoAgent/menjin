# -*- coding: utf-8 -*-
"""menjin 统一命令行入口：`python -m menjin <子命令>` 或 `menjin <子命令>`。

子命令：
  doctor     环境自检
  projects   列出项目档案（projects.yaml）
  rules      查看/校验规则（--verify 校验 rules.yaml 与 门禁规则.md 一致）
  probe      G3 技术体检（解码错误 / 黑帧 / 冻帧 / 响度 / 平台规格），单次解码
  prep       抽帧 / 拼图 / 切点 / 转写 → manifest.json（并行 + 缓存）
  breakdown  生成 breakdown.json（可顺带写 hook_segments.json）
  dover      DOVER 打分（缓存 + 任意 cwd）
  script     口播稿文本层门禁
  title      标题门禁
  cover      封面技术体检
  run        成片一键送检：probe + prep + dover 并行 → evidence + gate_report 骨架
  report     合成三门判定 + 渲染标准 gate_report.md
  eval       判定回归评测：边界用例 + 历史送检报告回放，量「判定 vs 人工口径」准确率
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import (
    __version__,
    breakdown as breakdown_mod,
    cover_gate,
    doctor as doctor_mod,
    dover as dover_mod,
    evaluate as evaluate_mod,
    media,
    paths,
    probe as probe_mod,
    profiles,
    report as report_mod,
    rules as rules_mod,
    script_gate,
    verdict as verdict_mod,
)


# --------------------------------------------------------------------------- 小工具

def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _split_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [x.strip() for x in str(value).replace("，", ",").replace(" ", ",").split(",") if x.strip()]


def _write_json(path: str | Path, obj) -> None:
    p = Path(path).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def _write_text(path: str | Path, text: str) -> None:
    p = Path(path).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _child_env() -> dict:
    env = dict(os.environ)
    env["MENJIN_ROOT"] = str(paths.ROOT)
    env["PYTHONIOENCODING"] = "utf-8"
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(paths.ROOT) + (os.pathsep + old if old else "")
    return env


def _run_sub(cmd: list[str], env: dict) -> tuple[int, str, str]:
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       encoding="utf-8", errors="ignore", env=env, cwd=str(paths.ROOT))
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def _parse_json_stdout(stdout_text: str):
    s = (stdout_text or "").strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        pass
    for line in reversed(s.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except Exception:
                continue
    return None


def _exit_for(verdict: str, no_fail: bool = False) -> int:
    if no_fail:
        return 0
    v = rules_mod.normalize_verdict(verdict)
    if v == "BLOCK":
        return 2
    if v == "未测" or v == "INCOMPLETE":
        return 3
    return 0


def _maybe_read_json(path: Path):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


# --------------------------------------------------------------------------- doctor / projects / rules

def cmd_doctor(args) -> int:
    res = doctor_mod.check_environment()
    if args.json:
        print(_dump(res))
    else:
        print(f"menjin doctor — 环境自检（{res['root']}）")
        for c in res["checks"]:
            mark = "✅" if c["ok"] else ("❌" if c["required"] else "⚠️ ")
            tag = "必需" if c["required"] else "可选"
            print(f"{mark} [{tag}] {c['label']}：{c['detail']}")
            if not c["ok"] and c.get("fix"):
                print(f"      → {c['fix']}")
        print("结论：" + ("必需项全部通过 ✅" if res["ok"] else "有必需项未通过 ❌")
              + (f"；可选缺项：{', '.join(res['missing_optional'])}" if res["missing_optional"] else ""))
    return 0 if res["ok"] else 1


def cmd_projects(args) -> int:
    print(_dump(profiles.list_projects()))
    return 0


def cmd_rules(args) -> int:
    rules = rules_mod.load_rules()
    if args.verify:
        problems = rules_mod.verify_doc(rules)
        print(_dump({"ok": not problems, "version": rules_mod.rules_version(rules),
                     "doc": str(paths.RULES_DOC), "rules": str(paths.RULES_PATH), "problems": problems}))
        return 0 if not problems else 2
    print(_dump({
        "version": rules_mod.rules_version(rules),
        "effective_date": rules.get("effective_date"),
        "g1": rules.get("g1"),
        "g3": rules.get("g3"),
        "platforms": {k: {"aspect": v.get("aspect"), "cover_size": v.get("cover_size"),
                          "title_max_chars": v.get("title_max_chars")} for k, v in (rules.get("platforms") or {}).items()},
    }))
    return 0


# --------------------------------------------------------------------------- probe

def cmd_probe(args) -> int:
    rules = rules_mod.load_rules()
    platform = args.platform
    spec = None
    if args.project:
        _, profile = profiles.resolve_project(args.project)
        spec = profile.get("spec") or None
        if not platform and profile.get("platforms"):
            platform = profile["platforms"][0]
    res = probe_mod.probe(args.video, platform=platform, spec=spec, rules=rules)
    if args.out:
        _write_json(args.out, res)
    print(_dump(res))
    return 0


# --------------------------------------------------------------------------- prep / breakdown / dover

def cmd_prep(args) -> int:
    manifest = media.prep(
        args.video, args.workdir, srt=args.srt, language=args.language,
        no_asr=args.no_asr, force=args.force,
    )
    brief = {k: manifest.get(k) for k in (
        "video", "workdir", "full_fps", "front3s_count", "frames_count", "sheets_count",
        "cuts_0_3s", "asr_status", "elapsed_sec", "cached", "errors")}
    print(_dump(brief))
    return 0


def cmd_breakdown(args) -> int:
    bd = breakdown_mod.build(args.workdir, annotations=args.annotations, out=args.out)
    hs = None
    if args.hook_segments:
        hs = breakdown_mod.write_hook_segments(Path(args.out) if args.out else Path(args.workdir) / "breakdown.json")
    brief = [{"i": s["segment_index"], "t": [s["start_time"], s["end_time"]], "speech": s["speech_text"],
              "frames": s["frame_count"], "annotated": bool(s["visual_content"])} for s in bd["segments"]]
    out = {"out": str(Path(args.out).resolve() if args.out else (Path(args.workdir) / "breakdown.json").resolve()),
           "segments": brief}
    if args.hook_segments and hs is not None:
        out["hook_segments"] = {"segment_count": hs.get("segment_count"), "total_duration": hs.get("total_duration")}
    print(_dump(out))
    return 0


def cmd_dover(args) -> int:
    video = args.video or args.video_opt
    if not video:
        raise SystemExit("dover: 需要视频路径（位置参数或 -v）")
    result = dover_mod.dover_score(
        video, mobile=args.mobile, opt=args.opt, device=args.device,
        seed=args.seed, out=args.out, use_cache=not args.no_cache,
    )
    print(_dump(result))
    return 0


# --------------------------------------------------------------------------- script / title / cover

def cmd_script(args) -> int:
    if args.wps is not None and args.wps <= 0:
        print(f"error: --wps 必须为正数：{args.wps}", file=sys.stderr)
        return 1
    rules = rules_mod.load_rules()
    _, profile = profiles.resolve_project(args.project) if args.project else (None, {})
    res = script_gate.gate_script(args.path, rules=rules, profile=profile, lang=args.lang, field=args.field,
                                  wps=args.wps)
    md = script_gate.render_script_md(res)
    if args.out_dir:
        od = Path(args.out_dir).resolve()
        _write_json(od / "script_gate.json", res)
        _write_text(od / "script_gate.md", md)
    if args.md:
        _write_text(args.md, md)
    print(_dump(res))
    return _exit_for(res["verdict"], args.no_fail)


def cmd_title(args) -> int:
    rules = rules_mod.load_rules()
    profile = profiles.resolve_project(args.project)[1] if args.project else {}
    platforms = _split_list(args.platforms) or None
    hashtags = _split_list(args.hashtags) or None
    res = script_gate.gate_title(args.text, platforms=platforms, rules=rules, profile=profile,
                                 keyword=args.keyword, hashtags=hashtags)
    if args.out:
        _write_json(args.out, res)
    if args.md:
        _write_text(args.md, script_gate.render_title_md(res))
    print(_dump(res))
    return _exit_for(res["verdict"], args.no_fail)


def cmd_cover(args) -> int:
    rules = rules_mod.load_rules()
    profile = profiles.resolve_project(args.project)[1] if args.project else {}
    platforms = _split_list(args.platforms) or None
    res = cover_gate.gate_cover(args.image, platforms=platforms, rules=rules, profile=profile)
    if args.out:
        _write_json(args.out, res)
    if args.md:
        _write_text(args.md, cover_gate.render_cover_md(res))
    print(_dump(res))
    return _exit_for(res["verdict"], args.no_fail)


# --------------------------------------------------------------------------- run

def _media_report(probe_res: dict | None, prep_manifest: dict | None, dover_res: dict | None) -> dict:
    out: dict = {}
    if probe_res:
        vs = probe_res.get("video_stream") or {}
        aud = probe_res.get("audio_stream") or {}
        out["spec"] = (f"{vs.get('width')}x{vs.get('height')}@{vs.get('fps')}, {probe_res.get('duration')}s, "
                       f"{vs.get('codec')} {vs.get('pix_fmt')}, {probe_res.get('size_bytes')} bytes")
        out["sha256"] = probe_res.get("sha256")
        out["duration_sec"] = probe_res.get("duration")
        out["size_bytes"] = probe_res.get("size_bytes")
        out["decode_errors"] = probe_res.get("decode_errors")
        out["blackdetect_hits"] = (probe_res.get("blackdetect") or {}).get("hits")
        out["freezedetect_hits"] = (probe_res.get("freezedetect") or {}).get("hits")
        out["loudness"] = probe_res.get("loudness")
        out["spec_ok"] = (probe_res.get("spec_check") or {}).get("ok")
        out["spec_failures"] = (probe_res.get("spec_check") or {}).get("failures")
        if aud:
            out["audio"] = f"{aud.get('codec')} {aud.get('sample_rate')}Hz {aud.get('channels')}ch {aud.get('bit_rate')}bps"
    if prep_manifest:
        out["sampling"] = (f"front3s {prep_manifest.get('front3s_count')} 张（fps=4，宽 360）/ "
                           f"frames {prep_manifest.get('frames_count')} 张（fps={prep_manifest.get('full_fps')}）/ "
                           f"sheets {prep_manifest.get('sheets_count')} 张（3x3）")
        out["asr_status"] = prep_manifest.get("asr_status")
    if dover_res:
        out["dover_elapsed_sec"] = dover_res.get("elapsed_sec")
        out["dover_cached"] = dover_res.get("cached")
    return out


def cmd_run(args) -> int:
    t0 = time.time()
    rules = rules_mod.load_rules()
    pid, profile = profiles.resolve_project(args.project)
    platforms = _split_list(args.platforms) or list(profile["platforms"])
    date = args.date or time.strftime("%Y%m%d")
    slug = args.slug
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (paths.OUT_DIR / profiles.out_dir_name(profile, date, slug)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.workdir:
        workdir = Path(args.workdir).resolve()
    else:
        name = out_dir.name
        if name.startswith(date + "_"):
            name = name[len(date) + 1:]
        workdir = (paths.TMP_DIR / name).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    video = str(Path(args.video).resolve())
    if not Path(video).is_file():
        raise FileNotFoundError(f"video not found: {video}")
    language = args.language if args.language is not None else profile.get("language", "auto")
    env = _child_env()
    errors: list[str] = []
    skipped: list[str] = []

    jobs: dict[str, list[str]] = {}
    if not args.skip_probe:
        cmd = [sys.executable, "-m", "menjin", "probe", video, "--platform", platforms[0],
               "--project", pid, "--out", str(workdir / "probe.json")]
        jobs["probe"] = cmd
    else:
        skipped.append("probe（--skip-probe）")
    if not args.skip_prep:
        cmd = [sys.executable, "-m", "menjin", "prep", video, "--workdir", str(workdir), "--language", str(language)]
        if args.srt:
            cmd += ["--srt", args.srt]
        if args.no_asr:
            cmd += ["--no-asr"]
        if args.force_prep:
            cmd += ["--force"]
        jobs["prep"] = cmd
    else:
        skipped.append("prep（--skip-prep）")
    if not args.skip_dover:
        cmd = [sys.executable, "-m", "menjin", "dover", video, "--out", str(workdir / "dover.json")]
        if args.mobile:
            cmd += ["--mobile"]
        if args.no_cache:
            cmd += ["--no-cache"]
        jobs["dover"] = cmd
    else:
        skipped.append("dover（--skip-dover）")

    timings: dict[str, float] = {}
    results: dict[str, dict] = {}
    if jobs:
        with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            futs = {}
            for name, cmd in jobs.items():
                t_start = time.time()
                futs[name] = (ex.submit(_run_sub, cmd, env), t_start)
            for name, (fut, t_start) in futs.items():
                rc, out, err = fut.result()
                results[name] = {"rc": rc, "json": _parse_json_stdout(out), "stderr": err[-400:]}
                timings[name] = round(time.time() - t_start, 1)
                if rc != 0:
                    errors.append(f"{name}: rc={rc} {err[-200:]}")

    probe_res = results.get("probe", {}).get("json") or _maybe_read_json(workdir / "probe.json")
    prep_manifest = results.get("prep", {}).get("json") or _maybe_read_json(workdir / "manifest.json")
    dover_res = results.get("dover", {}).get("json") or _maybe_read_json(workdir / "dover.json")
    if args.skip_prep and prep_manifest:
        tm = _maybe_read_json(workdir / "transcript.json") or {}
        prep_manifest = {"transcript": str(workdir / "transcript.json") if tm else None}

    evidence: dict[str, str | None] = {}
    bd_ok = False
    if (workdir / "manifest.json").is_file() and (workdir / "front3s").is_dir():
        try:
            breakdown_mod.build(workdir, annotations=args.annotations, out=workdir / "breakdown.json")
            breakdown_mod.write_hook_segments(workdir / "breakdown.json", workdir / "hook_segments.json")
            bd_ok = True
        except Exception as e:  # noqa: BLE001
            errors.append(f"breakdown: {e}")

    cover_res = title_res = script_res = None
    if args.cover:
        try:
            cover_res = cover_gate.gate_cover(args.cover, [platforms[0]], rules=rules, profile=profile)
            _write_json(out_dir / "cover_gate.json", cover_res)
            _write_text(out_dir / "cover_gate.md", cover_gate.render_cover_md(cover_res))
            evidence["cover_gate"] = paths.rel(out_dir / "cover_gate.json")
        except Exception as e:  # noqa: BLE001
            errors.append(f"cover_gate: {e}")
    if args.title:
        title_res = script_gate.gate_title(args.title, platforms=platforms, rules=rules, profile=profile,
                                           keyword=args.keyword)
        _write_json(out_dir / "title_gate.json", title_res)
        _write_text(out_dir / "title_gate.md", script_gate.render_title_md(title_res))
        evidence["title_gate"] = paths.rel(out_dir / "title_gate.json")
    if args.script:
        script_res = script_gate.gate_script(args.script, rules=rules, profile=profile, field=args.script_field)
        _write_json(out_dir / "script_gate.json", script_res)
        _write_text(out_dir / "script_gate.md", script_gate.render_script_md(script_res))
        evidence["script_gate"] = paths.rel(out_dir / "script_gate.json")

    for key, fname in (("probe", "probe.json"), ("dover", "dover.json")):
        if (workdir / fname).is_file():
            evidence[key] = paths.rel(workdir / fname)
    if (workdir / "manifest.json").is_file():
        evidence["prep_manifest"] = paths.rel(workdir / "manifest.json")
    if (workdir / "transcript.json").is_file():
        evidence["transcript"] = paths.rel(workdir / "transcript.json")
    if bd_ok:
        evidence["breakdown"] = paths.rel(workdir / "breakdown.json")
        evidence["hook_segments"] = paths.rel(workdir / "hook_segments.json")

    if dover_res or probe_res:
        g3 = verdict_mod.g3_from_evidence(rules, profile["category"], dover_res, probe_res)
    else:
        g3 = {"verdict": "未测"}

    date_iso = f"{date[:4]}-{date[4:6]}-{date[6:8]}" if len(date) == 8 and date.isdigit() else date
    report = {
        "verdict": "INCOMPLETE",
        "_auto_note": True,
        "rules_version": f"门禁规则.md v{rules_mod.rules_version(rules)}",
        "date": date_iso,
        "project": pid,
        "slug": slug,
        "platforms": platforms,
        "category": profile["category"],
        "gates": {"G1": {"verdict": "未测"}, "G2": {"verdict": "未测"}, "G3": g3},
        "top3": [],
        "inputs": {"video": video, "cover": str(Path(args.cover).resolve()) if args.cover else None,
                   "title": args.title, "platforms": platforms},
        "media_report": _media_report(probe_res, prep_manifest, dover_res),
        "source": {
            "run": f"menjin run --project {pid} --slug {slug}",
            "prep_asr": (prep_manifest or {}).get("asr_status"),
        },
        "evidence": evidence,
        "skipped": errors + skipped,
        "elapsed_sec": {"total": round(time.time() - t0, 1), **timings},
    }
    report = verdict_mod.finalize_report(report, rules)
    _write_json(out_dir / "gate_report.json", report)
    _write_text(out_dir / "gate_report.md", report_mod.render_md(report, rules))

    summary = {
        "project": pid, "slug": slug, "date": date_iso,
        "out_dir": str(out_dir), "workdir": str(workdir),
        "verdict": report["verdict"],
        "gates": {"G1": "未测", "G2": "未测", "G3": (g3 or {}).get("verdict")},
        "g3": {k: g3.get(k) for k in ("verdict", "rule_applied", "fused", "hard_metrics", "checks", "weakest") if k in (g3 or {})},
        "cover_verdict": (cover_res or {}).get("verdict"),
        "title_verdict": (title_res or {}).get("verdict"),
        "script_verdict": (script_res or {}).get("verdict"),
        "evidence": evidence,
        "errors": errors,
        "skipped": skipped,
        "next": ("宿主模型看 workdir/front3s 前 3 秒帧、封面与标题后，把 gates.G1 / gates.G2 填进 gate_report.json，"
                 f"再跑 `menjin report {paths.rel(out_dir / 'gate_report.json')} --write --md {paths.rel(out_dir / 'gate_report.md')}`"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(_dump(summary))
    return 0


# --------------------------------------------------------------------------- report

def cmd_report(args) -> int:
    rules = rules_mod.load_rules()
    p = Path(args.report).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"report not found: {p}")
    raw = json.loads(p.read_text(encoding="utf-8"))
    rep = verdict_mod.finalize_report(raw, rules)
    md_path = Path(args.md).resolve() if args.md else None
    if args.write:
        _write_json(p, rep)
    md = report_mod.render_md(rep, rules)
    if md_path:
        _write_text(md_path, md)
    if args.print_md:
        print(md)
        return _exit_for(rep["verdict"], args.no_fail)
    gates = {}
    for g in ("G1", "G2", "G3"):
        gv = (rep.get("gates") or {}).get(g)
        gates[g] = (gv or {}).get("verdict") if isinstance(gv, dict) else gv
    print(_dump({
        "verdict": rep["verdict"],
        "gates": gates,
        "verdict_note": rep.get("verdict_note"),
        "report": str(p),
        "md": str(md_path) if md_path else None,
        "written": bool(args.write),
    }))
    return _exit_for(rep["verdict"], args.no_fail)


# --------------------------------------------------------------------------- eval

def cmd_eval(args) -> int:
    res = evaluate_mod.run_eval(cases_dir=args.cases, samples_dir=args.samples)
    md_path = Path(args.md).resolve() if args.md else None
    if md_path:
        _write_text(md_path, evaluate_mod.render_eval_md(res))
    if args.out:
        _write_json(args.out, res)
    if args.md and not args.json:
        print(_dump({k: res[k] for k in ("rules_version", "cases", "samples", "overall", "failed")}))
    elif args.print_md:
        print(evaluate_mod.render_eval_md(res))
    else:
        print(_dump({k: res[k] for k in ("rules_version", "cases", "samples", "overall", "failed")}))
    return 0 if res["overall"]["failed"] == 0 else 2


# --------------------------------------------------------------------------- argparse

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="menjin",
        description=f"menjin v{__version__} — 视频 / 口播稿 / 封面 / 标题 发布前质检门禁",
    )
    ap.add_argument("--version", action="version", version=f"menjin {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="环境自检（依赖 / 权重 / 模型 / 规则一致性）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("projects", help="列出 projects.yaml 里的项目档案")
    p.set_defaults(func=cmd_projects)

    p = sub.add_parser("rules", help="查看规则 / 校验 rules.yaml 与 门禁规则.md 一致")
    p.add_argument("--verify", action="store_true")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("probe", help="G3 技术体检：解码错误 / 黑帧 / 冻帧 / 响度 / 平台规格（单次解码）")
    p.add_argument("video")
    p.add_argument("--platform", default=None, help="平台口径：tiktok/douyin/xiaohongshu/youtube/x")
    p.add_argument("--project", "-p", default=None, help="项目档案（套用 spec 宽高帧率）")
    p.add_argument("--out", default=None, help="同时写 JSON 到文件")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("prep", help="抽帧 / 拼图 / 切点 / 本地转写（并行 + 缓存）")
    p.add_argument("video")
    p.add_argument("--workdir", required=True)
    p.add_argument("--srt", default=None, help="已有字幕：解析它，不跑 ASR")
    p.add_argument("--language", default="zh", help="ASR 语言，默认 zh；自动检测传 auto")
    p.add_argument("--no-asr", action="store_true")
    p.add_argument("--force", action="store_true", help="忽略缓存强制重跑")
    p.set_defaults(func=cmd_prep)

    p = sub.add_parser("breakdown", help="生成 breakdown.json（并可写 hook_segments.json）")
    p.add_argument("--workdir", required=True)
    p.add_argument("--annotations", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--hook-segments", action="store_true", help="同时调用官方 analyze_hook_segments.py")
    p.set_defaults(func=cmd_breakdown)

    p = sub.add_parser("dover", help="DOVER 画质打分（缓存 + 任意 cwd）")
    p.add_argument("video", nargs="?", default=None)
    p.add_argument("-v", "--video_path", dest="video_opt", default=None)
    p.add_argument("--mobile", action="store_true", help="DOVER-Mobile 快筛（只看 fused）")
    p.add_argument("--opt", default=None)
    p.add_argument("--device", default="cpu")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default=None)
    p.add_argument("--no-cache", action="store_true")
    p.set_defaults(func=cmd_dover)

    p = sub.add_parser("script", help="口播稿文本层门禁（红线词/时长/首末句/废话开场/CTA）")
    p.add_argument("path", help="口播稿 txt / md / srt / json")
    p.add_argument("--project", "-p", default=None)
    p.add_argument("--lang", default=None, help="en/zh/es；默认自动识别")
    p.add_argument("--field", default=None, help="JSON 稿取哪个字段（默认按项目语言）")
    p.add_argument("--wps", "--words-per-sec", dest="wps", type=float, default=None,
                   help="覆盖估算语速（字/秒或词/秒）；优先级：--wps > 项目档案 > 语言默认")
    p.add_argument("--out-dir", default=None, help="写 script_gate.json + script_gate.md 到此目录")
    p.add_argument("--md", default=None)
    p.add_argument("--no-fail", action="store_true", help="BLOCK 也返回退出码 0")
    p.set_defaults(func=cmd_script)

    p = sub.add_parser("title", help="标题门禁（红线词/平台字数/核心词位置/hashtag/标题公式信号）")
    p.add_argument("text")
    p.add_argument("--platforms", default=None, help="逗号分隔：tiktok,youtube,xiaohongshu,douyin,youtube")
    p.add_argument("--project", "-p", default=None)
    p.add_argument("--keyword", default=None, help="核心关键词（用来查是否在前 N 字符）")
    p.add_argument("--hashtags", default=None, help="额外 hashtag（逗号分隔）")
    p.add_argument("--out", default=None)
    p.add_argument("--md", default=None)
    p.add_argument("--no-fail", action="store_true")
    p.set_defaults(func=cmd_title)

    p = sub.add_parser("cover", help="封面技术体检（比例/分辨率/对比度/亮度/主色）")
    p.add_argument("image")
    p.add_argument("--platforms", default=None)
    p.add_argument("--project", "-p", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--md", default=None)
    p.add_argument("--no-fail", action="store_true")
    p.set_defaults(func=cmd_cover)

    p = sub.add_parser("run", help="成片一键送检：probe + prep + dover 并行 → evidence + gate_report 骨架")
    p.add_argument("video")
    p.add_argument("--project", "-p", default="generic")
    p.add_argument("--slug", required=True, help="片名/集名（报告目录与 tmp 目录用）")
    p.add_argument("--date", default=None, help="YYYYMMDD，默认今天")
    p.add_argument("--platforms", default=None)
    p.add_argument("--srt", default=None)
    p.add_argument("--language", default=None)
    p.add_argument("--no-asr", action="store_true")
    p.add_argument("--cover", default=None)
    p.add_argument("--title", default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--script", default=None)
    p.add_argument("--script-field", default=None)
    p.add_argument("--annotations", default=None)
    p.add_argument("--workdir", default=None)
    p.add_argument("--out-dir", default=None)
    p.add_argument("--mobile", action="store_true", help="DOVER 用 Mobile 快筛（不作正式判定）")
    p.add_argument("--skip-dover", action="store_true")
    p.add_argument("--skip-prep", action="store_true")
    p.add_argument("--skip-probe", action="store_true")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--force-prep", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("report", help="合成三门判定 + 渲染标准 gate_report.md")
    p.add_argument("report")
    p.add_argument("--write", action="store_true", help="把补全后的判定写回 JSON")
    p.add_argument("--md", default=None, help="渲染标准 gate_report.md 写到此路径")
    p.add_argument("--print-md", action="store_true", help="把 markdown 打到 stdout")
    p.add_argument("--no-fail", action="store_true")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("eval", help="判定回归评测：边界用例 + 历史送检报告回放")
    p.add_argument("--cases", default=str(paths.ROOT / "evals" / "cases"), help="边界用例目录（*.json）")
    p.add_argument("--samples", default=None, help="历史送检产物目录（子目录含 gate_report.json）")
    p.add_argument("--out", default=None, help="写完整结果 JSON 到此路径")
    p.add_argument("--md", default=None, help="写逐条对照 markdown 到此路径")
    p.add_argument("--print-md", action="store_true")
    p.add_argument("--json", action="store_true", help="（配合 --md）stdout 只打摘要 JSON")
    p.set_defaults(func=cmd_eval)

    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        print(_dump({"error": f"{type(e).__name__}: {e}"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())