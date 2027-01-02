# -*- coding: utf-8 -*-
"""判定回归评测（`menjin eval`）：拿历史送检报告 + 边界用例回放，量「判定 vs 人工口径」对不对得上。

两路用例：
  1) `evals/cases/*.json`  仓库自带边界用例（输入 + 期望判定），改规则/改代码后必须全过；
  2) `--samples <目录>`    历史送检产物（每个子目录放 `gate_report.json`，可带 `script_gate.json`），
                            期望判定取报告里记录的 verdict / 各门 verdict。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from . import rules as rules_mod
from . import script_gate, verdict as verdict_mod

GATES = ("G1", "G2", "G3")


def _gate_verdicts(rep: dict) -> dict:
    gates = rep.get("gates") or {}
    out = {}
    for g in GATES:
        v = gates.get(g)
        v = v.get("verdict") if isinstance(v, dict) else v
        out[g] = rules_mod.normalize_verdict(v)
    return out


def _compare(expect: dict, rep: dict, rules: dict) -> list[str]:
    """按期望里给出的键逐项比对，返回不一致的说明（空 = 通过）。"""
    fails: list[str] = []
    if "verdict" in expect:
        want = rules_mod.normalize_verdict(expect["verdict"])
        got = rules_mod.normalize_verdict(rep.get("verdict"))
        if want != got:
            fails.append(f"总判定 期望 {expect['verdict']} 实得 {got}")
    got_gates = _gate_verdicts(rep)
    for g in GATES:
        if g in expect:
            want = rules_mod.normalize_verdict(expect[g])
            if want != got_gates[g]:
                fails.append(f"{g} 期望 {expect[g]} 实得 {got_gates[g]}")
    for g in GATES:
        key = f"{g}.total"
        if key in expect:
            gate = (rep.get("gates") or {}).get(g) or {}
            got = gate.get("total") if isinstance(gate, dict) else None
            if expect[key] != got:
                fails.append(f"{g} 总分 期望 {expect[key]} 实得 {got}")
    if "note_contains" in expect:
        note = str(rep.get("verdict_note") or "")
        for token in expect["note_contains"]:
            if str(token) not in note:
                fails.append(f"verdict_note 缺「{token}」")
    if "missing_dims" in expect:
        gate = (rep.get("gates") or {}).get("G1") or {}
        got = gate.get("missing_dims") if isinstance(gate, dict) else None
        if expect["missing_dims"] != got:
            fails.append(f"G1 missing_dims 期望 {expect['missing_dims']} 实得 {got}")
    return fails


def run_case(case: dict, rules: dict, base_dir: Path | None = None) -> dict:
    kind = case.get("kind", "report")
    expect = case.get("expect") or {}
    if kind == "report":
        rep = verdict_mod.finalize_report(copy.deepcopy(case.get("input") or {}), rules)
        fails = _compare(expect, rep, rules)
        got = {"verdict": rep.get("verdict"), "gates": _gate_verdicts(rep), "note": rep.get("verdict_note")}
    elif kind == "script":
        path = Path(case["input"]["path"])
        if base_dir is not None and not path.is_absolute():
            path = base_dir / path
        res = script_gate.gate_script(path, rules=rules, profile=case.get("profile") or {},
                                      lang=case.get("lang"), field=case.get("field"))
        fails = []
        if "verdict" in expect and rules_mod.normalize_verdict(expect["verdict"]) != res["verdict"]:
            fails.append(f"口播稿判定 期望 {expect['verdict']} 实得 {res['verdict']}")
        got = {"verdict": res["verdict"], "issues": [i["id"] for i in res.get("issues") or []]}
    elif kind == "title":
        res = script_gate.gate_title(case["input"]["text"], platforms=case["input"].get("platforms"),
                                     rules=rules, keyword=case["input"].get("keyword"),
                                     hashtags=case["input"].get("hashtags"))
        fails = []
        if "verdict" in expect and rules_mod.normalize_verdict(expect["verdict"]) != res["verdict"]:
            fails.append(f"标题判定 期望 {expect['verdict']} 实得 {res['verdict']}")
        got = {"verdict": res["verdict"], "issues": [i["id"] for i in res.get("issues") or []]}
    else:
        raise ValueError(f"unknown case kind: {kind}")
    return {"id": case.get("id", "?"), "kind": kind, "title": case.get("title", ""),
            "ok": not fails, "fails": fails, "got": got}


def load_cases(cases_dir: str | Path) -> list[dict]:
    d = Path(cases_dir)
    if not d.is_dir():
        return []
    out: list[dict] = []
    for f in sorted(d.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else [data]
        for item in items:
            item.setdefault("id", f.stem)
            out.append(item)
    return out


def sample_cases(samples_dir: str | Path) -> list[dict]:
    """历史送检样本 → 期望判定 = 报告里记录的 verdict（人工/当时口径的结论）。"""
    d = Path(samples_dir)
    if not d.is_dir():
        return []
    cases: list[dict] = []
    for sub in sorted(p for p in d.iterdir() if p.is_dir()):
        rep_file = sub / "gate_report.json"
        if not rep_file.is_file():
            continue
        rep = json.loads(rep_file.read_text(encoding="utf-8"))
        expect = {"verdict": rep.get("verdict")}
        expect.update(_gate_verdicts(rep))
        cases.append({"id": f"sample:{sub.name}", "kind": "report", "title": "历史送检报告回放",
                      "input": rep, "expect": expect})
    return cases


def run_eval(cases_dir: str | Path | None = None, samples_dir: str | Path | None = None,
             rules: dict | None = None) -> dict:
    rules = rules or rules_mod.load_rules()
    results: list[dict] = []

    case_path = Path(cases_dir) if cases_dir else None
    base_dir = case_path if case_path else None
    for case in load_cases(cases_dir) if cases_dir else []:
        results.append({**run_case(case, rules, base_dir=base_dir), "source": "cases"})
    for case in sample_cases(samples_dir) if samples_dir else []:
        results.append({**run_case(case, rules), "source": "samples"})

    def _rate(items: list[dict]) -> dict:
        total = len(items)
        passed = sum(1 for r in items if r["ok"])
        return {"total": total, "passed": passed, "failed": total - passed,
                "score": round(passed / total, 4) if total else None}

    return {
        "rules_version": rules_mod.rules_version(rules),
        "cases": _rate([r for r in results if r["source"] == "cases"]),
        "samples": _rate([r for r in results if r["source"] == "samples"]),
        "overall": _rate(results),
        "failed": [{"id": r["id"], "fails": r["fails"]} for r in results if not r["ok"]],
        "results": results,
    }


def render_eval_md(res: dict) -> str:
    lines = [f"# 判定回归评测（规则 v{res['rules_version']}）", "",
             f"- 边界用例 {res['cases']['passed']}/{res['cases']['total']}"
             f"｜历史送检回放 {res['samples']['passed']}/{res['samples']['total']}"
             f"｜合计 {res['overall']['passed']}/{res['overall']['total']}（score {res['overall']['score']}）", "",
             "| 结果 | 用例 | 来源 | 期望→实得 |", "|---|---|---|---|"]
    for r in res["results"]:
        mark = "✅" if r["ok"] else "❌"
        detail = "；".join(r["fails"]) if r["fails"] else "一致"
        lines.append(f"| {mark} | {r['id']} | {r['source']} | {detail} |")
    return "\n".join(lines) + "\n"
