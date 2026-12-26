# -*- coding: utf-8 -*-
"""把 gate_report.json 渲染成结构固定的 gate_report.md（门禁规则 §4）。

固定结构：第一行总判定 → 判定合成 → 输入四件套 → 总表 → 必改 Top 3 → G1 → G2 → G3 → 数据来源/耗时/失败项。
宿主模型只需填 JSON，不用再手写 Markdown 排版。
"""
from __future__ import annotations

from . import rules as rules_mod

BADGE = {
    "PASS": "✅ PASS（可发）",
    "WARN": "⚠️ WARN（可发但建议先改）",
    "BLOCK": "❌ BLOCK（别发）",
    "INCOMPLETE": "⏳ INCOMPLETE（待补全评分）",
}
GATE_BADGE = {"PASS": "✅ PASS", "WARN": "⚠️ WARN", "BLOCK": "❌ BLOCK", "未测": "— 未测"}
G2_DIM_NAMES = {
    "D1": "封面（第 1 张）",
    "D2": "标题",
    "D3": "开头",
    "D4": "结构",
    "D5": "CTA / 评论区引导",
    "D6": "首帧—封面—标题一致性",
}
G1_DEFAULT_DIMS = ["视觉冲击力", "语言钩子", "情绪唤起", "信息密度", "节奏掌控"]


def _cell(v) -> str:
    if v is None:
        return "—"
    return str(v).replace("|", "\\|").replace("\n", " ").strip() or "—"


def _verdict_of(gate) -> str:
    if isinstance(gate, dict):
        v = rules_mod.normalize_verdict(gate.get("verdict"))
    else:
        v = rules_mod.normalize_verdict(gate)
    return v if v in rules_mod.VERDICTS else "未测"


def _fmt_num(v) -> str:
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) < 1 else f"{v:g}"
    return str(v)


def _g2_counts(g2: dict) -> tuple[int, int]:
    def cnt(v):
        if v is None:
            return 0
        if isinstance(v, (list, tuple, dict)):
            return len(v)
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0
    return cnt(g2.get("p0")), cnt(g2.get("p1"))


def _g2_dims_summary(g2: dict) -> str:
    dims = g2.get("dims") or {}
    parts = []
    for k in sorted(dims.keys()):
        v = dims[k]
        score = v.get("score") if isinstance(v, dict) else v
        parts.append(f"{k} {_fmt_num(score)}")
    p0, p1 = _g2_counts(g2)
    tail = f"；P0={p0}，P1={p1}"
    return ("｜".join(parts) + tail) if parts else f"P0={p0}，P1={p1}"


def _g1_key_issue(g1: dict) -> str:
    if g1.get("key_issue"):
        return str(g1["key_issue"])
    if g1.get("max_loss_dim"):
        loss = g1.get("max_loss")
        return f"最大失分维度＝{g1['max_loss_dim']}" + (f"（加权失分 {loss}）" if loss is not None else "")
    return "—"


def _g3_score_summary(g3: dict) -> str:
    parts = []
    if g3.get("fused") is not None:
        parts.append(f"DOVER fused {_fmt_num(g3['fused'])}")
    hm = g3.get("hard_metrics") or {}
    if hm:
        if hm.get("lsvq_test_technical_percentile") is not None:
            parts.append(f"LSVQ_Test 技术分位 {hm['lsvq_test_technical_percentile']}")
        if hm.get("integrated_lufs") is not None:
            parts.append(f"{hm['integrated_lufs']} LUFS")
    lsvq = g3.get("lsvq_test") or {}
    if lsvq and not hm:
        parts.append(f"技术分位 {lsvq.get('technical_percentile')}｜美学分位 {lsvq.get('aesthetic_percentile')}")
    return "；".join(parts) if parts else "—"


def _g3_key_issue(g3: dict) -> str:
    if g3.get("key_issue"):
        return str(g3["key_issue"])
    if g3.get("weakest"):
        return f"最弱项＝{g3['weakest']}"
    return "—"


def _render_g1(g1: dict) -> list[str]:
    out = ["## G1 前 3 秒钩子门禁", ""]
    placeholder = "未测（宿主模型看 workdir/front3s 前 3 秒帧 + transcript.first_3s_text，按 5 维权重打分后填 gates.G1）"
    if not g1 or _verdict_of(g1) == "未测":
        return out + [placeholder, ""]
    dims = g1.get("dims") or {}
    if dims:
        out += ["| 维度 | 权重 | 得分 | 加权 | 理由 |", "|---|---|---|---|---|"]
        order = list(G1_DEFAULT_DIMS) + [k for k in dims.keys() if k not in G1_DEFAULT_DIMS]
        for name in order:
            if name not in dims:
                continue
            v = dims[name]
            if isinstance(v, dict):
                weight = v.get("weight")
                score = v.get("score")
                weighted = v.get("weighted")
                reason = v.get("reason", "")
            else:
                weight, score, weighted, reason = None, v, None, ""
            w_txt = f"{float(weight) * 100:.0f}%" if isinstance(weight, (int, float)) else "—"
            if weighted is None and isinstance(weight, (int, float)) and isinstance(score, (int, float)):
                weighted = round(score * float(weight), 3)
            out.append(f"| {name} | {w_txt} | {_cell(_fmt_num(score))} | {_cell(_fmt_num(weighted)) if weighted is not None else '—'} | {_cell(reason)} |")
        if g1.get("total") is not None:
            out.append(f"| **总分** | 100% | | **{_fmt_num(g1['total'])}** | |")
        out.append("")
    elif g1.get("total") is not None:
        out += [f"**钩子总分**：{_fmt_num(g1['total'])} / 10", ""]
    if g1.get("hook_type"):
        out.append(f"**钩子类型**：{g1['hook_type']}")
    if g1.get("first_3s_speech"):
        out.append(f"**前 3 秒口播**：{g1['first_3s_speech']}")
    if g1.get("cuts_0_3s") is not None:
        cuts = g1.get("cuts_0_3s") or []
        out.append(f"**0–3s 镜头切点**：{cuts if cuts else '无'}")
    if g1.get("max_loss_dim"):
        extra = f"（加权失分 {g1['max_loss']}）" if g1.get("max_loss") is not None else ""
        out.append(f"**最大失分维度**：{g1['max_loss_dim']}{extra}")
    out.append("")
    if g1.get("per_second_issue"):
        out += ["**前 3 秒逐秒问题**", ""] + [f"- {x}" for x in g1["per_second_issue"]] + [""]
    if g1.get("fixes"):
        out += ["**具体改法**", ""] + [f"{i}. {x}" for i, x in enumerate(g1["fixes"], 1)] + [""]
    return out


def _render_g2(g2: dict) -> list[str]:
    out = ["## G2 封面 / 标题 / 素材体检", ""]
    placeholder = "未测（宿主模型看封面、标题与 `menjin cover/title` 结果后，按 D1–D6 六维 + P0/P1 填 gates.G2）"
    if not g2:
        return out + [placeholder, ""]
    dims = g2.get("dims") or {}
    if _verdict_of(g2) == "未测" and not dims and not g2.get("p0") and not g2.get("p1"):
        return out + [placeholder, ""]
    reasons = g2.get("reasons") or {}
    if dims:
        out += ["| # | 维度 | 分数 | 理由 |", "|---|---|---|---|"]
        for k in sorted(dims.keys()):
            v = dims[k]
            score = v.get("score") if isinstance(v, dict) else v
            reason = (v.get("reason") if isinstance(v, dict) else None) or reasons.get(k, "")
            out.append(f"| {k} | {G2_DIM_NAMES.get(k, k)} | {_cell(_fmt_num(score))} | {_cell(reason)} |")
        out.append("")
    p0, p1 = _g2_counts(g2)
    out.append(f"**P0（一票否决）**：{p0 if p0 else '无'}")
    out.append(f"**P1（应改）**：{p1 if p1 else '无'}")
    p2 = g2.get("p2")
    if p2:
        out.append("**P2（可优化）**：")
        if isinstance(p2, (list, tuple)):
            out += [f"- {x}" for x in p2]
        else:
            out.append(f"- {p2}")
    out.append("")
    cands = g2.get("title_candidates")
    if cands:
        out += ["### 3 个候选标题", ""]
        for i, c in enumerate(cands, 1):
            if isinstance(c, dict):
                out.append(f"{i}. **{c.get('title', '')}** — {c.get('formula', '')}".rstrip(" —"))
            else:
                out.append(f"{i}. {c}")
        out.append("")
    if g2.get("cover_advice"):
        out += ["### 封面第 1 张改法", "", str(g2["cover_advice"]), ""]
    if g2.get("opening_line"):
        out += ["### 可直接粘贴的开头句", "", f"> {g2['opening_line']}", ""]
    if g2.get("benchmark"):
        out += ["### 对标", "", str(g2["benchmark"]), ""]
    return out


def _render_g3(g3: dict) -> list[str]:
    out = ["## G3 画质技术门禁", ""]
    if not g3 or (_verdict_of(g3) == "未测" and not g3.get("fused") and not g3.get("hard_metrics")):
        return out + ["未测（跑 `menjin probe` + `menjin dover`，或 `menjin run` 自动填；独立命令：`menjin dover <视频>`）", ""]
    rows = []
    if g3.get("rule_applied"):
        rows.append(("规则口径", g3["rule_applied"]))
    if g3.get("model"):
        rows.append(("模型 / 配置", g3["model"]))
    fused = g3.get("fused")
    if fused is not None:
        txt = f"**{_fmt_num(fused)}**"
        if "hard_metrics" in g3 or "§3.4" in str(g3.get("rule_applied", "")) or g3.get("dover_note_only"):
            txt += "（仅作美学提示，不作 BLOCK）"
        rows.append(("ITU 综合分 fused", txt))
    if g3.get("technical_raw") is not None or g3.get("aesthetic_raw") is not None:
        rows.append(("technical_raw / aesthetic_raw", f"{g3.get('technical_raw')} / {g3.get('aesthetic_raw')}"))
    lsvq = g3.get("lsvq_test") or {}
    if lsvq:
        rows.append(("技术分位 / 美学分位（LSVQ_Test，主参考）",
                     f"{lsvq.get('technical_percentile')} / {lsvq.get('aesthetic_percentile')}"))
    datasets = g3.get("datasets") or {}
    if datasets:
        rows.append(("其他库（技术/美学分位）",
                     "｜".join(f"{k} {v.get('technical_percentile')} / {v.get('aesthetic_percentile')}"
                               for k, v in datasets.items() if k != "LSVQ_Test")))
    if g3.get("weakest"):
        rows.append(("最弱项", g3["weakest"]))
    if rows:
        out += ["| 项 | 值 |", "|---|---|"] + [f"| {_cell(k)} | {_cell(v)} |" for k, v in rows] + [""]
    hm = g3.get("hard_metrics") or {}
    if hm:
        out += ["### §3.4 硬指标（排版动效品类）", ""]
        checks = g3.get("checks") or []
        if checks:
            for c in checks:
                mark = "✅" if c.get("ok") else "❌"
                out.append(f"- {mark} {c.get('label', c.get('id', ''))}：{c.get('detail', '')}")
        else:
            for k, v in hm.items():
                out.append(f"- {k}: {v}")
        out.append("")
    if g3.get("key_issue"):
        out += [f"**关键问题**：{g3['key_issue']}", ""]
    return out


def _render_sources(rep: dict) -> list[str]:
    out = ["## 数据来源 / 耗时 / 失败项", ""]
    src = rep.get("source")
    if isinstance(src, dict):
        out += [f"- **{k}**：{v}" for k, v in src.items()]
    elif isinstance(src, list):
        out += [f"- {x}" for x in src]
    elif src:
        out.append(f"- **来源**：{src}")
    mr = rep.get("media_report")
    if isinstance(mr, dict):
        out += [f"- **素材体检 {k}**：{v}" for k, v in mr.items() if not isinstance(v, (dict, list))]
    elapsed = rep.get("elapsed_sec")
    if isinstance(elapsed, dict):
        out.append("- **耗时**：" + "；".join(f"{k} {v}" for k, v in elapsed.items()))
    elif elapsed is not None:
        out.append(f"- **耗时**：{elapsed} s")
    ev = rep.get("evidence")
    if isinstance(ev, dict) and ev:
        out.append("- **证据文件**：" + "；".join(f"{k}={v}" for k, v in ev.items() if v))
    skipped = rep.get("skipped")
    if skipped:
        out.append("- **失败 / 跳过项**：" + "；".join(str(x) for x in skipped))
    elif "skipped" in rep:
        out.append("- **失败 / 跳过项**：无")
    out.append("")
    return out


def render_md(report: dict, rules: dict | None = None) -> str:
    rules = rules or rules_mod.load_rules()
    rep = report
    verdict = rep.get("verdict") if rep.get("verdict") in BADGE else "INCOMPLETE"
    project = rep.get("project") or ""
    slug = rep.get("slug") or rep.get("episode") or ""
    platforms = rep.get("platforms") or (rep.get("inputs") or {}).get("platform") or (rep.get("inputs") or {}).get("platforms") or ""
    if isinstance(platforms, (list, tuple)):
        platforms = " / ".join(str(p) for p in platforms)
    date = rep.get("date") or ""
    title_bits = [b for b in [f"{project} {slug}".strip(), platforms, date] if b]
    lines = [f"# {BADGE[verdict]}" + (f" — {' ｜ '.join(title_bits)}" if title_bits else ""), ""]
    lines.append(f"> 规则版本：门禁规则.md v{rules_mod.rules_version(rules)} ｜ 判定合成：任一 BLOCK → BLOCK；否则任一 WARN → WARN；三门全 PASS → PASS")
    gates = rep.get("gates") or {}
    if gates:
        lines.append("> " + " ｜ ".join(
            f"{g} {GATE_BADGE.get(_verdict_of(gates.get(g)), _verdict_of(gates.get(g)))}"
            for g in ("G1", "G2", "G3")
        ))
    if rep.get("verdict_note"):
        lines.append(f"> {rep['verdict_note']}")
    lines.append("")

    inputs = rep.get("inputs") or {}
    if inputs:
        lines += ["**输入四件套**", "", "| 项 | 内容 |", "|---|---|"]
        for label, key in (("视频", "video"), ("封面", "cover"), ("标题/文案", "title"), ("目标平台", "platforms")):
            val = inputs.get(key, inputs.get("platform") if key == "platforms" else None)
            if isinstance(val, (list, tuple)):
                val = " / ".join(str(x) for x in val)
            lines.append(f"| {label} | {_cell(val)} |")
        lines.append("")

    g1, g2, g3 = gates.get("G1") or {}, gates.get("G2") or {}, gates.get("G3") or {}
    lines += ["## 总表", "", "| 门禁 | 工具 | 分数 | 判定 | 关键问题 |", "|---|---|---|---|---|"]
    g1_score = f"{_fmt_num(g1.get('total'))} / 10" if isinstance(g1, dict) and g1.get("total") is not None else "—"
    if isinstance(g1, dict) and g1.get("dims"):
        dims = g1["dims"]
        bits = []
        for k, v in dims.items():
            s = v.get("score") if isinstance(v, dict) else v
            bits.append(f"{k} {_fmt_num(s)}")
        g1_score += "（" + "｜".join(bits) + "）"
    lines.append(f"| G1 前 3 秒钩子 | hook-analyzer 降级拆解 + 宿主模型 5 维打分 | {_cell(g1_score)} | {GATE_BADGE.get(_verdict_of(g1), '— 未测')} | {_cell(_g1_key_issue(g1) if isinstance(g1, dict) else '—')} |")
    lines.append(f"| G2 封面/标题/素材 | social-account-doctor 框架 + 宿主模型看片 | {_cell(_g2_dims_summary(g2) if isinstance(g2, dict) else '—')} | {GATE_BADGE.get(_verdict_of(g2), '— 未测')} | {_cell((g2.get('key_issue') if isinstance(g2, dict) else None) or '—')} |")
    lines.append(f"| G3 画质技术 | DOVER 完整模型 + 技术体检 | {_cell(_g3_score_summary(g3) if isinstance(g3, dict) else '—')} | {GATE_BADGE.get(_verdict_of(g3), '— 未测')} | {_cell(_g3_key_issue(g3) if isinstance(g3, dict) else '—')} |")
    lines.append("")

    top3 = rep.get("top3") or []
    lines += ["## 必改 Top 3", ""]
    if top3:
        for i, item in enumerate(top3, 1):
            if isinstance(item, dict):
                item = item.get("text") or item.get("item") or str(item)
            lines.append(f"{i}. {item}")
    else:
        lines.append("（无）")
    lines.append("")

    lines += _render_g1(g1 if isinstance(g1, dict) else {})
    lines += _render_g2(g2 if isinstance(g2, dict) else {})
    lines += _render_g3(g3 if isinstance(g3, dict) else {})
    lines += _render_sources(rep)
    return "\n".join(lines).rstrip() + "\n"