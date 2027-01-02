# -*- coding: utf-8 -*-
"""规则载入、文档一致性校验、各门禁判定函数。

阈值全部来自 `config/rules.yaml`（`门禁规则.md` 的机器可读镜像），代码里不写死阈值。
"""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import yaml

from . import paths

VERDICTS = ("PASS", "WARN", "BLOCK")
_EMOJI_RE = re.compile(r"[^\w\u4e00-\u9fff]+")
_DIM_PREFIX_RE = re.compile(r"^\s*(D\d+)", re.I)


def round_half_up(value: float, digits: int = 1) -> float:
    """四舍五入（half-up）：AGENTS 口径「保留 1 位小数」用，避免 round() 的银行家舍入与二进制误差。"""
    quant = Decimal(1).scaleb(-digits)
    return float(Decimal(str(round(float(value), 6))).quantize(quant, rounding=ROUND_HALF_UP))


def _dim_aliases(rules: dict) -> dict:
    """G1 维度别名（旧版英文键 → 规范中文键），来自 rules.yaml g1.dim_aliases。"""
    raw = ((rules.get("g1") or {}).get("dim_aliases") or {})
    return {str(k).strip().lower(): str(v) for k, v in raw.items()}


def canonical_g1_key(rules: dict, key: str) -> str | None:
    """把任意写法（中文规范名 / 英文别名 / 大小写变体）归一成 weights 里的维度名；认不出返回 None。"""
    weights = (rules.get("g1") or {}).get("weights") or {}
    if key in weights:
        return key
    alias = _dim_aliases(rules).get(str(key).strip().lower())
    if alias in weights:
        return alias
    return None


def canonical_g2_key(rules: dict, key: str) -> str | None:
    """把 D1 / D1_封面 / d3 之类归一成 D1–D6；认不出返回 None。"""
    m = _DIM_PREFIX_RE.match(str(key))
    if not m:
        return None
    name = m.group(1).upper()
    dims = (rules.get("g2") or {}).get("dims") or []
    return name if name in dims else None


def load_rules(path: str | Path | None = None) -> dict:
    p = Path(path) if path else paths.RULES_PATH
    if not p.is_file():
        raise FileNotFoundError(f"rules file not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        rules = yaml.safe_load(f) or {}
    rules.setdefault("version", "0")
    return rules


def normalize_verdict(value: Any) -> str:
    """把 '✅ PASS（可发）' / {'verdict': 'PASS'} 之类统一成 PASS / WARN / BLOCK / 未测。"""
    if value is None:
        return "未测"
    if isinstance(value, dict):
        value = value.get("verdict")
        if value is None:
            return "未测"
    text = str(value).strip()
    if not text:
        return "未测"
    if text in ("—", "-", "--", "–", "N/A", "n/a", "/"):
        return "未测"
    upper = text.upper()
    for v in VERDICTS:
        if re.search(rf"(?<![A-Z]){v}(?![A-Z])", upper):
            return v
    if "未测" in text or "INCOMPLETE" in upper or "SKIPPED" in upper or "PENDING" in upper:
        return "未测"
    return text


# --------------------------------------------------------------------------- G1

def g1_scores(rules: dict, dims: dict) -> dict:
    """把报告里的 dims（中/英文键、数值或 {score}）解析成 {规范维度名: 分数}，认不出的键丢掉。"""
    scores: dict[str, float] = {}
    for raw_key, item in (dims or {}).items():
        key = canonical_g1_key(rules, str(raw_key))
        if key is None:
            continue
        score = item.get("score") if isinstance(item, dict) else item
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            continue
        scores[key] = float(score)
    return scores


def g1_missing_dims(rules: dict, dims: dict) -> list[str]:
    """返回还缺的维度名（按 weights 顺序）。"""
    scores = g1_scores(rules, dims)
    return [name for name in rules["g1"]["weights"] if name not in scores]


def g1_total(rules: dict, dims: dict) -> tuple[float | None, dict]:
    """按权重算钩子总分（四舍五入保留 1 位小数），返回 (total, 每维 {weight, score, weighted})。

    维度必须齐全（`g1.require_all_dims`）：缺任一维不出总分（total=None），
    避免拿残缺维度按残差求和把「未测」误判成 BLOCK。旧报告的英文维度名按 `g1.dim_aliases` 归一。
    """
    weights = rules["g1"]["weights"]
    scores = g1_scores(rules, dims)
    detail: dict[str, dict] = {}
    raw = 0.0
    for name, w in weights.items():
        score = scores.get(name)
        if score is None:
            continue
        weighted = score * float(w)
        detail[name] = {"weight": float(w), "score": score, "weighted": round_half_up(weighted, 3)}
        raw += weighted
    require_all = bool((rules.get("g1") or {}).get("require_all_dims", True))
    if require_all and len(detail) < len(weights):
        return None, detail
    return round_half_up(raw, 1), detail


def g1_verdict(rules: dict, total: float | None) -> str:
    if total is None:
        return "未测"
    total = round_half_up(total, 1)
    if total >= float(rules["g1"]["pass_min"]):
        return "PASS"
    if total >= float(rules["g1"]["warn_min"]):
        return "WARN"
    return "BLOCK"


# --------------------------------------------------------------------------- G2

def _count(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def g2_verdict(rules: dict, p0: Any = 0, p1: Any = 0, dims: dict | None = None) -> str:
    if _count(p0) > 0:
        return "BLOCK"
    if _count(p1) > 0:
        return "WARN"
    if dims:
        limit = float(rules["g2"].get("core_dim_warn_max", 2))
        core_dims = [str(d).upper() for d in ((rules.get("g2") or {}).get("core_dims") or [])]
        scores = []
        for k, v in dims.items():
            key = canonical_g2_key(rules, k) or str(k).upper()
            if core_dims and key not in core_dims:
                continue
            score = v.get("score") if isinstance(v, dict) else v
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                continue
            scores.append(float(score))
        if scores and min(scores) <= limit:
            return "WARN"
    return "PASS"


# --------------------------------------------------------------------------- G3

def g3_dover_verdict(rules: dict, fused: float | None) -> str:
    if fused is None:
        return "未测"
    fused = float(fused)
    g3 = rules["g3"]["dover"]
    if fused >= float(g3["pass_min"]):
        return "PASS"
    if fused >= float(g3["warn_min"]):
        return "WARN"
    return "BLOCK"


def g3_motion_checks(rules: dict, probe: dict, technical_percentile: float | None) -> list[dict]:
    """§3.4 排版动效品类硬指标：逐项返回 {id, label, ok, detail}。"""
    mg = rules["g3"]["motion_graphics"]
    checks: list[dict] = []

    t_pct = technical_percentile
    min_pct = float(mg["min_technical_percentile"])
    ok = t_pct is not None and float(t_pct) >= min_pct
    checks.append({
        "id": "technical_percentile",
        "label": f"{mg.get('dataset', 'LSVQ_Test')} 技术分位 ≥ {min_pct:g}",
        "ok": ok,
        "detail": f"{t_pct}" if t_pct is not None else "未测（缺 DOVER 结果）",
    })

    dec = probe.get("decode_errors")
    ok = dec is not None and int(dec) <= int(mg["max_decode_errors"])
    checks.append({"id": "decode_errors", "label": "解码错误 = 0", "ok": ok, "detail": str(dec)})

    black = probe.get("blackdetect") or {}
    hits = black.get("hits")
    ok = hits is not None and int(hits) <= int(mg["max_black_hits"])
    checks.append({
        "id": "blackdetect",
        "label": f"黑帧 blackdetect（d={mg['blackdetect']['d']}, pic_th={mg['blackdetect']['pic_th']}）0 命中",
        "ok": ok,
        "detail": f"{hits} 命中",
    })

    loud = probe.get("loudness") or {}
    lufs = loud.get("integrated_lufs")
    peak = loud.get("true_peak_dbfs")
    lo, hi = float(mg["lufs_min"]), float(mg["lufs_max"])
    lufs_ok = lufs is not None and lo <= float(lufs) <= hi
    peak_ok = peak is not None and float(peak) <= float(mg["max_true_peak_dbfs"])
    checks.append({
        "id": "loudness",
        "label": f"响度 EBU R128 {lo} ~ {hi} LUFS，真峰 ≤ {float(mg['max_true_peak_dbfs']):.1f} dBFS",
        "ok": bool(lufs_ok and peak_ok),
        "detail": f"{lufs} LUFS / TP {peak} dBFS" if lufs is not None else "未测（无音轨或未跑响度）",
    })

    spec = probe.get("spec_check") or {}
    spec_ok = spec.get("ok")
    if mg.get("require_spec_ok", True):
        checks.append({
            "id": "spec",
            "label": "画幅/帧率/编码符合平台口径",
            "ok": bool(spec_ok) if spec_ok is not None else False,
            "detail": "全部通过" if spec_ok else "；".join(spec.get("failures") or ["未测"]),
        })
    return checks


def g3_motion_verdict(rules: dict, probe: dict, technical_percentile: float | None) -> dict:
    checks = g3_motion_checks(rules, probe, technical_percentile)
    verdict = "PASS" if all(c["ok"] for c in checks) else "BLOCK"
    loud = probe.get("loudness") or {}
    black = probe.get("blackdetect") or {}
    mg = rules["g3"]["motion_graphics"]
    hard_metrics = {
        "lsvq_test_technical_percentile": technical_percentile,
        "min_technical_percentile": mg["min_technical_percentile"],
        "decode_errors": probe.get("decode_errors"),
        "blackdetect_hits": black.get("hits"),
        "integrated_lufs": loud.get("integrated_lufs"),
        "lufs_range": [mg["lufs_min"], mg["lufs_max"]],
        "true_peak_dbfs": loud.get("true_peak_dbfs"),
        "spec_ok": bool((probe.get("spec_check") or {}).get("ok")),
    }
    return {"verdict": verdict, "hard_metrics": hard_metrics, "checks": checks}


# --------------------------------------------------------------------------- 总判定

def combine_verdicts(verdicts: dict) -> str:
    """§0 总判定：任一 BLOCK → BLOCK；否则任一 WARN → WARN；全 PASS → PASS；否则（有未测）INCOMPLETE。"""
    normalized = [normalize_verdict(v) for v in verdicts.values()]
    if not normalized:
        return "INCOMPLETE"
    if "BLOCK" in normalized:
        return "BLOCK"
    if "WARN" in normalized:
        return "WARN"
    if any(v != "PASS" for v in normalized):
        return "INCOMPLETE"
    return "PASS"


# --------------------------------------------------------------------------- 文档校验

def rules_version(rules: dict) -> str:
    return str(rules.get("version", "")).lstrip("vV")


def _norm(text: str) -> str:
    return (
        text.replace("−", "-")
        .replace("–", "-")
        .replace("\u00a0", " ")
        .replace("\r\n", "\n")
    )


def verify_doc(rules: dict | None = None, doc_path: str | Path | None = None) -> list[str]:
    """校验 config/rules.yaml 与 门禁规则.md 的关键阈值一致；返回问题列表（空 = 一致）。"""
    rules = rules or load_rules()
    doc_file = Path(doc_path) if doc_path else paths.RULES_DOC
    if not doc_file.is_file():
        return [f"规则文档不存在: {doc_file}"]
    doc = _norm(doc_file.read_text(encoding="utf-8", errors="ignore"))
    problems: list[str] = []

    ver = rules_version(rules)
    m = re.search(r"\*\*版本\s*v([0-9.]+)\*\*", doc)
    if not m:
        problems.append("门禁规则.md 未找到 **版本 vX.Y** 声明")
    elif m.group(1) != ver:
        problems.append(f"版本不一致：rules.yaml={ver} 文档=v{m.group(1)}")

    g1 = rules["g1"]
    g2 = rules["g2"]
    g3d = rules["g3"]["dover"]
    mg = rules["g3"]["motion_graphics"]
    plats = rules["platforms"]
    tokens: list[tuple[str, str]] = [
        ("G1 PASS 阈值", f"总分 ≥ {float(g1['pass_min']):.1f}"),
        ("G1 WARN 下限", f"{float(g1['warn_min']):.1f} - 6.9"),
        ("G2 PASS", "无 P0，P1 = 0"),
        ("G2 WARN", "P1 ≥ 1"),
        ("G2 BLOCK", "有 P0 / 一票否决"),
        ("G3 fused PASS", f"`fused` ≥ {float(g3d['pass_min']):.2f}"),
        ("G3 fused WARN", f"{float(g3d['warn_min']):.2f} - 0.69"),
        ("G3 fused BLOCK", f"< {float(g3d['warn_min']):.2f}"),
        ("§3.4 技术分位", f"≥ {int(mg['min_technical_percentile'])}"),
        ("§3.4 响度区间", f"{float(mg['lufs_min']):.1f} ~ {float(mg['lufs_max']):.1f} LUFS"),
        ("§3.4 真峰", f"≤ {float(mg['max_true_peak_dbfs']):.1f} dBFS"),
        ("§3.4 黑帧参数", f"d={mg['blackdetect']['d']}, pic_th={mg['blackdetect']['pic_th']}"),
        ("§3.4 解码错误", "解码错误 | 0"),
        ("§3.4 黑帧命中", "0 命中"),
        ("小红书标题上限", f"标题 ≤ {plats['xiaohongshu']['title_max_chars']} 字"),
        ("小红书核心词前 10", f"前 {plats['xiaohongshu']['title_core_chars']} 字含核心搜索词"),
        ("抖音核心词前 20", f"前 {plats['douyin']['title_core_chars']} 字给核心信息"),
        ("YouTube 核心词前 40", f"前 {plats['youtube']['title_core_chars']} 字符"),
        ("小红书封面 3:4", "1080×1440"),
        ("抖音竖屏 1080×1920", "1080×1920"),
        ("YouTube 缩略图 1280×720", "1280×720"),
        ("YouTube 长视频 1920×1080", "1920×1080"),
    ]
    for label, token in tokens:
        if _norm(token) not in doc:
            problems.append(f"{label}：文档中找不到「{token}」")
    # v1.5 判定合成口径：yaml 开关 ↔ 文档条款 双向对齐
    if g1.get("require_all_dims", True):
        tokens_v5 = [("G1 缺维口径", "缺任一维 = 未测（不出总分，不按残差求和）")]
    else:
        tokens_v5 = []
    if str(g1.get("rounding", "")).lower() == "half_up":
        tokens_v5.append(("G1 舍入口径", "四舍五入（half-up）保留 1 位小数"))
    aliases = _dim_aliases(rules)
    if aliases:
        tokens_v5.append(("G1 旧版别名", " / ".join(aliases.keys())))
    if g2.get("core_dims"):
        tokens_v5.append(("G2 核心维度", "核心维度 = D1–D6"))
    if (rules["g3"].get("motion_graphics") or {}):
        tokens_v5.append(("§3.4 缺测口径", "硬指标任一缺测 = G3 未测"))
    for label, token in tokens_v5:
        if _norm(token) not in doc:
            problems.append(f"{label}：文档中找不到「{token}」")
    if len(set(g2.get("core_dims") or [])) != len(g2.get("dims") or []):
        problems.append("G2 core_dims 应覆盖 dims 的 D1–D6 六维")
    if abs(sum(float(w) for w in g1["weights"].values()) - 1.0) > 1e-6:
        problems.append("G1 五维权重之和 ≠ 1.0")
    if len(g1["weights"]) != 5:
        problems.append(f"G1 维度数 ≠ 5（当前 {len(g1['weights'])}）")
    if g2["dims"] != ["D1", "D2", "D3", "D4", "D5", "D6"]:
        problems.append("G2 维度列表应为 D1–D6")
    return problems