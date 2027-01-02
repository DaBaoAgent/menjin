# -*- coding: utf-8 -*-
"""判定合成：把 evidence（probe / dover / 文本层检查）变成 G3 对象，或把 gate_report.json 的三门归一汇总。"""
from __future__ import annotations

import copy

from . import rules as rules_mod


def _weakest(dover_result: dict | None, dataset: str = "LSVQ_Test") -> str | None:
    if not dover_result:
        return None
    d = ((dover_result.get("datasets") or {}).get(dataset)) or {}
    t, a = d.get("technical_percentile"), d.get("aesthetic_percentile")
    if t is None or a is None:
        return None
    if t == a:
        return "均衡"
    return "技术" if t < a else "美学"


def compact_datasets(dover_result: dict | None) -> dict:
    out = {}
    for name, v in ((dover_result or {}).get("datasets") or {}).items():
        out[name] = {
            "technical_percentile": v.get("technical_percentile"),
            "aesthetic_percentile": v.get("aesthetic_percentile"),
        }
    return out


def g3_from_evidence(rules: dict, category: str, dover_result: dict | None, probe_result: dict | None) -> dict:
    """按项目品类（dover / motion_graphics）把 DOVER 与 probe 结果合成 G3 对象。"""
    category = "motion_graphics" if str(category).lower() in ("motion_graphics", "排版动效") else "dover"
    probe_result = probe_result or {}
    dover_result = dover_result or {}
    dataset = (rules["g3"]["dover"].get("main_dataset") or "LSVQ_Test")

    if category == "motion_graphics":
        mg = rules["g3"]["motion_graphics"]
        ds_name = mg.get("dataset", dataset)
        t_pct = ((dover_result.get("datasets") or {}).get(ds_name) or {}).get("technical_percentile")
        mv = rules_mod.g3_motion_verdict(rules, probe_result, t_pct)
        g3 = {
            "verdict": mv["verdict"] if (dover_result and probe_result) else "未测",
            "rule_applied": f"门禁规则 v{rules_mod.rules_version(rules)} {mg['rule']} 品类口径",
            "hard_metrics": mv["hard_metrics"],
            "checks": mv["checks"],
            "dover_note_only": True,
            "weakest": _weakest(dover_result, ds_name),
        }
    else:
        fused = dover_result.get("fused")
        g3 = {
            "verdict": rules_mod.g3_dover_verdict(rules, fused),
            "rule_applied": f"门禁规则 v{rules_mod.rules_version(rules)} §3.3 DOVER fused 阈值",
            "weakest": _weakest(dover_result, dataset),
        }

    if dover_result:
        g3.update({
            "model": f"{dover_result.get('model')} + {dover_result.get('opt')} ({dover_result.get('device')}, seed={dover_result.get('seed')})",
            "fused": dover_result.get("fused"),
            "technical_raw": dover_result.get("technical_raw"),
            "aesthetic_raw": dover_result.get("aesthetic_raw"),
            "lsvq_test": (dover_result.get("datasets") or {}).get(dataset),
            "datasets": compact_datasets(dover_result),
            "dover_elapsed_sec": dover_result.get("elapsed_sec"),
        })
    return g3


def _motion_verdict_from_hard(rules: dict, hm: dict) -> str | None:
    need = ["lsvq_test_technical_percentile", "decode_errors", "blackdetect_hits",
            "integrated_lufs", "true_peak_dbfs", "spec_ok"]
    if not hm or any(hm.get(k) is None for k in need):
        return None
    mg = rules["g3"]["motion_graphics"]
    ok = (
        float(hm["lsvq_test_technical_percentile"]) >= float(mg["min_technical_percentile"])
        and int(hm["decode_errors"]) <= int(mg["max_decode_errors"])
        and int(hm["blackdetect_hits"]) <= int(mg["max_black_hits"])
        and float(mg["lufs_min"]) <= float(hm["integrated_lufs"]) <= float(mg["lufs_max"])
        and float(hm["true_peak_dbfs"]) <= float(mg["max_true_peak_dbfs"])
        and (bool(hm["spec_ok"]) or not mg.get("require_spec_ok", True))
    )
    return "PASS" if ok else "BLOCK"


def finalize_report(report: dict, rules: dict | None = None) -> dict:
    """补全 / 重算三门判定与总判定（原地改副本并返回）。"""
    rules = rules or rules_mod.load_rules()
    rep = copy.deepcopy(report)
    gates = rep.setdefault("gates", {})

    # ---- G1 ----
    g1 = gates.get("G1")
    if isinstance(g1, dict):
        dims = g1.get("dims")
        numeric_dims = isinstance(dims, dict) and any(
            isinstance(v, (int, float)) or (isinstance(v, dict) and v.get("score") is not None)
            for v in dims.values()
        )
        if numeric_dims:
            total, detail = rules_mod.g1_total(rules, dims)
            if total is None:
                # 五维不全：不出总分、也不沿用旧判定（残缺维度按残差求和会把「未测」误判成 BLOCK）
                missing = rules_mod.g1_missing_dims(rules, dims)
                g1.pop("total", None)
                g1["missing_dims"] = missing
                g1["verdict"] = "未测"
            else:
                g1["total"] = total
                new_dims = {}
                for name, d in detail.items():
                    orig = None
                    for raw_key, raw_val in dims.items():
                        if rules_mod.canonical_g1_key(rules, str(raw_key)) == name:
                            orig = raw_val
                            break
                    merged = dict(orig) if isinstance(orig, dict) else {}
                    merged.update(d)
                    new_dims[name] = merged
                g1["dims"] = new_dims
                g1["verdict"] = rules_mod.g1_verdict(rules, total)
                losses = {k: round((10 - v["score"]) * v["weight"], 2) for k, v in detail.items()}
                if losses:
                    g1["max_loss_dim"] = max(losses, key=losses.get)
                    g1["max_loss"] = max(losses.values())
        else:
            # 只有总分、没有分维（旧版报告用 score）：认 total > score 两种写法
            score = None
            for key in ("total", "score"):
                v = g1.get(key)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    score = float(v)
                    break
            if score is not None:
                g1["total"] = score
                g1["verdict"] = rules_mod.g1_verdict(rules, score)

    # ---- G2 ----
    g2 = gates.get("G2")
    if isinstance(g2, dict):
        if any(k in g2 for k in ("p0", "p1", "p0_count", "p1_count", "dims", "scores")):
            p0, p1 = g2.get("p0"), g2.get("p1")
            g2["p0_count"] = _count(p0) if p0 is not None else _count(g2.get("p0_count"))
            g2["p1_count"] = _count(p1) if p1 is not None else _count(g2.get("p1_count"))
            dims = g2.get("dims") if isinstance(g2.get("dims"), dict) else None
            if dims is None and isinstance(g2.get("scores"), dict):
                dims = g2["scores"]
            g2["verdict"] = rules_mod.g2_verdict(rules, g2["p0_count"], g2["p1_count"], dims)

    # ---- G3 ----
    g3 = gates.get("G3")
    if isinstance(g3, dict):
        applied = str(g3.get("rule_applied", ""))
        if "§3.4" in applied or "motion" in applied.lower() or "排版动效" in applied:
            v = _motion_verdict_from_hard(rules, g3.get("hard_metrics") or {})
            # 硬指标缺测不得沿用旧判定（缺测 = 未测，交回宿主模型补齐）
            g3["verdict"] = v or "未测"
        elif g3.get("fused") is not None:
            g3["verdict"] = rules_mod.g3_dover_verdict(rules, g3["fused"])

    verdicts = {
        "G1": (gates.get("G1") or {}).get("verdict") if isinstance(gates.get("G1"), dict) else gates.get("G1"),
        "G2": (gates.get("G2") or {}).get("verdict") if isinstance(gates.get("G2"), dict) else gates.get("G2"),
        "G3": (gates.get("G3") or {}).get("verdict") if isinstance(gates.get("G3"), dict) else gates.get("G3"),
    }
    overall = rules_mod.combine_verdicts(verdicts)
    rep["verdict"] = overall
    rep.setdefault("rules_version", f"门禁规则.md v{rules_mod.rules_version(rules)}")
    if not rep.get("verdict_note") or rep.get("_auto_note"):
        rep["verdict_note"] = "｜".join(
            f"{k} {rules_mod.normalize_verdict(v)}{_gate_reason(k, gates.get(k), rules)}"
            for k, v in verdicts.items()
        ) + f" → 总判定 {overall}"
        rep.pop("_auto_note", None)
    return rep


def _count(value) -> int:
    if value is None:
        return 0
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _gate_reason(gate: str, g, rules: dict) -> str:
    """判定备注里跟在门禁后面的那句「为什么」，没有可说的就返回空串。"""
    if not isinstance(g, dict):
        return ""
    if gate == "G1":
        total = g.get("total")
        if total is None:
            missing = g.get("missing_dims")
            return f"（缺维 {'、'.join(missing)}）" if missing else ""
        return (f"（{total}/10，PASS ≥ {float(rules['g1']['pass_min']):.1f}，"
                f"WARN ≥ {float(rules['g1']['warn_min']):.1f}）")
    if gate == "G2":
        p0, p1 = g.get("p0_count"), g.get("p1_count")
        if p0 is None and p1 is None:
            return ""
        return f"（P0={_count(p0)}，P1={_count(p1)}）"
    if gate == "G3":
        hm = g.get("hard_metrics")
        if isinstance(hm, dict) and hm:
            checks = g.get("checks")
            if isinstance(checks, list) and checks:
                ok = sum(1 for c in checks if c.get("ok"))
                return f"（§3.4 硬指标 {ok}/{len(checks)} 达标）"
        if g.get("fused") is not None:
            d = rules["g3"]["dover"]
            return f"（fused {g['fused']}，PASS ≥ {float(d['pass_min']):.2f}，WARN ≥ {float(d['warn_min']):.2f}）"
    return ""