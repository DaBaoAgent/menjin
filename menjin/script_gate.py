# -*- coding: utf-8 -*-
"""口播稿 / 标题 的文本层门禁（确定性、秒级）。

口播稿（`menjin script`）检查：
  - 红线词（极限词 / 医疗承诺 / 站外导流）→ BLOCK
  - 时长估算、首句/末句/单句长度（按项目档案 projects.yaml 的口径）→ BLOCK / WARN
  - 废话开场（大家好/今天给大家…）与 CTA → WARN
  - 钩子类型猜测（数字/提问/反差/承诺/身份）→ 只给信号，最终打分仍由宿主模型做
标题（`menjin title`）检查：
  - 红线词 → BLOCK；平台字数 / 核心词位置 / hashtag 数量 → WARN；命中标题公式 → 信号
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import media, rules as rules_mod

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:['’\-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*")
NUMBER_RE = re.compile(r"\d|[一二三四五六七八九十百千万亿]+")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")
ENUM_RE = re.compile(r"^\s*(?:\d+[\.\)、:：]|[-*•])\s+")
HASHTAG_RE = re.compile(r"#[^\s#]+")

CONTRAST_WORDS = [
    "nobody", "never", "no one", "not ", "but ", "instead", "actually", "only ",
    "其实", "原来", "不是", "却", "反而", "千万", "别", "并没有", "竟然", "居然",
    "ya no", "nunca", "pero ", "en realidad", "no es",
]
SECOND_PERSON = ["you", "your", "tú", "tu ", "你", "您", "te "]
PROMISE_WORDS = ["how to", "教你", "方法", "三步", "三个", "guía", "guia", "paso a paso", "cómo"]
IDENTITY_WORDS = ["i ", "i'", "we ", "my ", "our ", "我是", "我们", "soy ", "mi "]

FORMULA_SIGNALS = [
    ("1 数字+人群+效果", lambda t: bool(NUMBER_RE.search(t))),
    ("2 反认知钩子", lambda t: bool(re.search(r"原来|其实|竟然|居然|不是|actually|myth|not what", t, re.I))),
    ("3 极端体验", lambda t: bool(re.search(r"最|极端|所有|每天|\bevery\b|\bnever\b|\ball\b", t, re.I))),
    ("4 怕错避坑", lambda t: bool(re.search(r"千万|避坑|否则|别\b|don'?t|avoid|mistake", t, re.I))),
    ("5 答案前置", lambda t: bool(re.split(r"[。！？.!?，,]", t.strip())[0] and len(re.split(r"[。！？.!?，,]", t.strip())[0]) <= 16)),
    ("6 身份共鸣", lambda t: any(w in t.lower() for w in IDENTITY_WORDS)),
    ("7 升维加码", lambda t: bool(re.search(r"不是.{0,12}是|不仅|更是|not just", t))),
    ("8 资源诱饵", lambda t: bool(re.search(r"免费|领取|送你|清单|模板|\bfree\b|guide|template", t, re.I))),
    ("9 时间锚定", lambda t: bool(re.search(r"\d+\s*(天|年|周|小时|分钟|days?|weeks?|years?|202\d)", t, re.I))),
    ("10 对比反差", lambda t: bool(re.search(r"\bvs\.?\b|对比|而不是|before|after|instead", t, re.I))),
]


def detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "en"
    cjk = len(CJK_RE.findall(text))
    if cjk / max(1, len(letters)) >= 0.1:
        return "zh"
    low = text.lower()
    if re.search(r"[¿¡ñáéíóúü]", low) or re.search(r"\b(el|la|los|las|de|que|en|para|una|un|por|con|no)\b", low):
        return "es"
    return "en"


def is_cjk_lang(lang: str) -> bool:
    return lang == "zh"


def count_units(text: str, lang: str) -> int:
    """中文按字数（CJK 字 + 拉丁词/数字各算 1），英文/西语按词数。"""
    if is_cjk_lang(lang) or CJK_RE.search(text):
        cjk = len(CJK_RE.findall(text))
        latin = len(LATIN_WORD_RE.findall(CJK_RE.sub(" ", text)))
        return cjk + latin
    return len(LATIN_WORD_RE.findall(text))


def unit_label(lang: str) -> str:
    return "字" if is_cjk_lang(lang) else "词"


def wps_source(lang: str, script_cfg: dict | None = None, wps: float | None = None) -> str:
    if wps is not None:
        return "cli"
    if script_cfg and script_cfg.get("words_per_sec"):
        return "project"
    return "default"


def default_wps(lang: str, script_cfg: dict | None = None, wps: float | None = None) -> float:
    """语速优先级：显式传入（命令行 --wps）> 项目档案 script.words_per_sec > 语言默认（zh 4.0 / 其他 2.5）。"""
    if wps is not None:
        return float(wps)
    if script_cfg and script_cfg.get("words_per_sec"):
        return float(script_cfg["words_per_sec"])
    return 4.0 if is_cjk_lang(lang) else 2.5


def estimate_seconds(units: int, lang: str, wps: float) -> float:
    return round(units / wps, 2) if wps else 0.0


# --------------------------------------------------------------------------- 读取口播稿

def _text_from_item(item: dict, field: str | None, lang: str | None) -> str:
    keys: list[str] = []
    if field:
        keys.append(field)
    if lang:
        keys.append(lang)
    keys += ["text", "line", "sub", "content", "sentence", "script"]
    for k in keys:
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return " ".join(v.split())
    return ""


def _extract_lines(data, field: str | None, lang: str | None) -> list[str]:
    if isinstance(data, str):
        return [data.strip()] if data.strip() else []
    if isinstance(data, list):
        out: list[str] = []
        for item in data:
            if isinstance(item, str):
                if item.strip():
                    out.append(" ".join(item.split()))
            elif isinstance(item, dict):
                txt = _text_from_item(item, field, lang)
                if txt:
                    out.append(txt)
        return out
    if isinstance(data, dict):
        for key in ("lines", "sentences", "script", "items", "segments"):
            if key in data:
                return _extract_lines(data[key], field, lang)
        for key in ([field] if field else []) + ([lang] if lang else []) + ["text", "content"]:
            if key and isinstance(data.get(key), str):
                return _extract_lines(data[key], field, lang)
    return []


def _lines_from_text(raw: str) -> list[str]:
    lines: list[str] = []
    for line in raw.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = ENUM_RE.sub("", s).strip()
        if s:
            lines.append(" ".join(s.split()))
    if len(lines) == 1 and SENT_SPLIT_RE.search(lines[0]):
        lines = [x.strip() for x in SENT_SPLIT_RE.split(lines[0]) if x.strip()]
    return lines


def load_script_lines(path: str | Path, field: str | None = None, lang: str | None = None) -> tuple[list[str], dict]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"script not found: {p}")
    suffix = p.suffix.lower()
    if suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return _extract_lines(data, field, lang), {"format": "json", "field": field or lang or "auto"}
    if suffix == ".srt":
        tr = media.parse_srt(p)
        return [s["text"] for s in tr["segments"] if s["text"].strip()], {"format": "srt"}
    raw = p.read_text(encoding="utf-8-sig", errors="ignore")
    return _lines_from_text(raw), {"format": suffix.lstrip(".") or "txt"}


# --------------------------------------------------------------------------- 词典匹配

def find_lexicon_hits(text: str, rules: dict) -> list[dict]:
    """红线词命中（大小写不敏感；中文按子串、拉丁按词边界附近匹配）。"""
    hits: list[dict] = []
    low = text.lower()
    block = (rules.get("lexicon") or {}).get("block") or {}
    for category, terms in block.items():
        for term in terms or []:
            t = str(term)
            if CJK_RE.search(t):
                pos = text.find(t)
            else:
                pos = low.find(t.lower())
            if pos >= 0:
                hits.append({"category": category, "term": t, "pos": pos, "context": text[max(0, pos - 8): pos + len(t) + 8]})
    return hits


def _starts_with_any(text: str, phrases: list[str]) -> str | None:
    low = re.sub(r"^[\s\"'“”‘’（(【\[]+", "", text).lower()
    for ph in phrases:
        if low.startswith(str(ph).lower()):
            return str(ph)
    return None


def _has_any(text: str, phrases: list[str]) -> str | None:
    low = text.lower()
    for ph in phrases:
        if str(ph).lower() in low:
            return str(ph)
    return None


# --------------------------------------------------------------------------- 口播稿门禁

def gate_script(
    path: str | Path,
    rules: dict | None = None,
    profile: dict | None = None,
    lang: str | None = None,
    field: str | None = None,
    wps: float | None = None,
) -> dict:
    rules = rules or rules_mod.load_rules()
    profile = profile or {}
    script_cfg = profile.get("script") or {}
    wps_arg = wps
    if wps_arg is not None and float(wps_arg) <= 0:
        raise ValueError(f"words_per_sec 必须为正数：{wps_arg}")
    lang_given = lang if lang not in (None, "", "auto") else None
    plang = profile.get("language") if profile.get("language") in ("en", "zh", "es") else None
    lines, meta = load_script_lines(path, field=field, lang=lang_given or plang)
    if lang_given:
        lang = lang_given
    elif lines and plang and not field:
        # 项目档案声明了语言、JSON 稿也按其取到非空行：沿用项目语言（比自动探测更稳）
        lang = plang
    else:
        lang = detect_language(" ".join(lines)) if lines else "en"
    if not lines:
        return {"gate": "script", "verdict": "BLOCK", "project": profile.get("id"),
                "input": str(Path(path).resolve()), "language": lang,
                "checks": [{"id": "nonempty", "severity": "BLOCK", "ok": False, "label": "口播稿非空", "detail": "0 行"}],
                "issues": [{"id": "nonempty", "severity": "BLOCK", "message": "口播稿为空或无法解析"}],
                "stats": {"sentences": 0}, "lines": [], "lexicon_hits": [], "hook_signals": {}}

    wps = default_wps(lang, script_cfg, wps_arg)
    unit = unit_label(lang)
    per_line = []
    for i, text in enumerate(lines, 1):
        u = count_units(text, lang)
        per_line.append({"index": i, "units": u, "seconds": estimate_seconds(u, lang, wps), "text": text})
    total_units = sum(x["units"] for x in per_line)
    est_total = estimate_seconds(total_units, lang, wps)
    first_u, last_u = per_line[0]["units"], per_line[-1]["units"]
    max_u = max(x["units"] for x in per_line)

    checks: list[dict] = []

    def add(cid: str, severity: str, ok: bool, label: str, detail: str) -> None:
        checks.append({"id": cid, "severity": severity, "ok": bool(ok), "label": label, "detail": detail})

    # 1) 红线词
    hits: list[dict] = []
    for line in per_line:
        for h in find_lexicon_hits(line["text"], rules):
            hits.append({**h, "line": line["index"]})
    add("redline_lexicon", "BLOCK", not hits, "无红线词（极限词/医疗承诺/站外导流）",
        "命中：" + "、".join(sorted({f"{h['term']}（{h['category']}，第{h['line']}句）" for h in hits})) if hits else "0 命中")

    # 2) 时长
    if script_cfg.get("max_duration_sec"):
        limit = float(script_cfg["max_duration_sec"])
        add("duration_max", "BLOCK", est_total <= limit, f"估算时长 ≤ {limit:g}s",
            f"估算 {est_total:.1f}s（{total_units} {unit} ÷ {wps:g} {unit}/s）")

    # 3) 首句 / 末句 / 单句
    if script_cfg.get("first_sentence_max_words"):
        limit = int(script_cfg["first_sentence_max_words"])
        add("first_sentence_max_units", "BLOCK", first_u <= limit, f"首句 ≤ {limit} {unit}", f"首句 {first_u} {unit}")
    if script_cfg.get("last_sentence_max_words"):
        limit = int(script_cfg["last_sentence_max_words"])
        add("last_sentence_max_units", "BLOCK", last_u <= limit, f"末句 ≤ {limit} {unit}", f"末句 {last_u} {unit}")
    if script_cfg.get("sentence_max_words"):
        limit = int(script_cfg["sentence_max_words"])
        over = [x for x in per_line if x["units"] > limit]
        add("sentence_max_units", "WARN", not over, f"单句 ≤ {limit} {unit}",
            "超限：" + "、".join(f"第{x['index']}句 {x['units']}" for x in over) if over else f"最长 {max_u} {unit}")
    if script_cfg.get("min_sentences") or script_cfg.get("max_sentences"):
        lo = script_cfg.get("min_sentences")
        hi = script_cfg.get("max_sentences")
        n = len(per_line)
        ok = (lo is None or n >= int(lo)) and (hi is None or n <= int(hi))
        add("sentence_count", "WARN", ok, f"句数 {lo or 0}–{hi or '∞'}", f"{n} 句")

    # 4) 废话开场
    filler = ((rules.get("lexicon") or {}).get("warn") or {}).get("filler_openers") or []
    hit_open = _starts_with_any(lines[0], filler)
    add("filler_opening", "WARN", hit_open is None, "首句无废话开场（大家好/今天给大家…）",
        f"以「{hit_open}」开场" if hit_open else "首句直接进主题")

    # 5) CTA
    cta_markers = (rules.get("lexicon") or {}).get("cta_markers") or []
    tail = " ".join(lines[-2:])
    cta = _has_any(tail, cta_markers)
    add("cta_present", "WARN", cta is not None, "结尾有 CTA / 互动问句", f"命中「{cta}」" if cta else "最后两句无提问/关注/评论等引导")

    # 钩子信号（只给线索，不判定）
    first = lines[0]
    signals: list[str] = []
    if NUMBER_RE.search(first):
        signals.append("数字钩")
    if "?" in first or "？" in first:
        signals.append("提问钩")
    if _has_any(first, CONTRAST_WORDS):
        signals.append("反差钩")
    if _has_any(first, SECOND_PERSON):
        signals.append("身份锁定")
    if _has_any(first, PROMISE_WORDS):
        signals.append("承诺钩")
    if not signals:
        signals.append("未识别")

    issues = [
        {"id": c["id"], "severity": c["severity"], "message": f"{c['label']}：{c['detail']}"}
        for c in checks if not c["ok"]
    ]
    if any(i["severity"] == "BLOCK" for i in issues):
        verdict = "BLOCK"
    elif any(i["severity"] == "WARN" for i in issues):
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "gate": "script",
        "verdict": verdict,
        "project": profile.get("id"),
        "input": str(Path(path).resolve()),
        "source_format": meta.get("format"),
        "language": lang,
        "stats": {
            "sentences": len(per_line),
            "total_units": total_units,
            "unit": unit,
            "est_duration_sec": est_total,
            "first_sentence_units": first_u,
            "last_sentence_units": last_u,
            "max_sentence_units": max_u,
            "words_per_sec": wps,
            "words_per_sec_source": wps_source(lang, script_cfg, wps_arg),
        },
        "checks": checks,
        "issues": issues,
        "lexicon_hits": hits,
        "hook_signals": {"signals": signals, "hook_type_guess": " + ".join(signals)},
        "lines": per_line,
    }


# --------------------------------------------------------------------------- 标题门禁

def gate_title(
    text: str,
    platforms: list[str] | None = None,
    rules: dict | None = None,
    profile: dict | None = None,
    keyword: str | None = None,
    hashtags: list[str] | None = None,
) -> dict:
    rules = rules or rules_mod.load_rules()
    profile = profile or {}
    platforms = list(platforms or profile.get("platforms") or ["tiktok"])
    text = (text or "").strip()
    tags = HASHTAG_RE.findall(text)
    if hashtags:
        tags += [h if h.startswith("#") else "#" + h for h in hashtags]

    checks: list[dict] = []

    def add(platform: str, cid: str, severity: str, ok: bool, label: str, detail: str) -> None:
        checks.append({"platform": platform, "id": cid, "severity": severity, "ok": bool(ok),
                       "label": label, "detail": detail})

    # 红线词（全局）
    hits = find_lexicon_hits(text, rules)
    add("*", "redline_lexicon", "BLOCK", not hits, "无红线词（极限词/医疗承诺/站外导流）",
        "命中：" + "、".join(h["term"] for h in hits) if hits else "0 命中")

    plats = rules.get("platforms", {})
    for plat in platforms:
        cfg = plats.get(plat)
        if not cfg:
            add(plat, "platform_known", "WARN", False, "平台已登记", f"rules.yaml 无此平台：{plat}")
            continue
        max_chars = cfg.get("title_max_chars")
        if max_chars:
            add(plat, "title_max_chars", "WARN", len(text) <= int(max_chars),
                f"{cfg.get('name', plat)} 标题 ≤ {max_chars} 字符", f"{len(text)} 字符")
        core = cfg.get("title_core_chars")
        if core:
            if keyword:
                pos = text.lower().find(keyword.lower())
                ok = 0 <= pos < int(core)
                detail = f"「{keyword}」在第 {pos + 1} 字符" if pos >= 0 else f"标题里没出现「{keyword}」"
            else:
                # 没给核心词：退化为检查前 N 字符里有没有数字/核心信息字样
                head = text[: int(core)]
                ok = bool(NUMBER_RE.search(head)) or len(text) <= int(core)
                detail = f"前 {core} 字符含数字/完整标题（传 --keyword 可精确查核心词位置）"
            add(plat, "title_core_position", "WARN", ok, f"核心信息在前 {core} 字符", detail)
        rng = cfg.get("hashtags")
        if rng:
            lo, hi = int(rng[0]), int(rng[1])
            n = len(tags)
            ok = lo <= n <= hi if hi != lo else (n == lo if lo else n <= int(hi))
            add(plat, "hashtags", "WARN", ok, f"hashtag {lo}–{hi} 个" if hi != lo else f"hashtag {lo} 个", f"当前 {n} 个")

    formulas = [name for name, fn in FORMULA_SIGNALS if fn(text)]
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
        "gate": "title",
        "verdict": verdict,
        "input": text,
        "platforms": platforms,
        "keyword": keyword,
        "stats": {"chars": len(text), "words": count_units(text, detect_language(text) or "en"),
                  "hashtags": len(tags), "hashtag_list": tags},
        "checks": checks,
        "issues": issues,
        "lexicon_hits": hits,
        "formula_signals": formulas,
    }


# --------------------------------------------------------------------------- Markdown 渲染

_BADGE = {
    "PASS": "✅ PASS",
    "WARN": "⚠️ WARN",
    "BLOCK": "❌ BLOCK",
}


_WPS_SOURCE = {"cli": "命令行", "project": "项目档案", "default": "语言默认"}


def render_script_md(r: dict) -> str:
    lines = [f"# {_BADGE.get(r['verdict'], r['verdict'])} — 口播稿门禁（{r.get('project') or '未指定项目'}）", ""]
    st = r.get("stats") or {}
    lines.append(f"- 输入：`{r.get('input')}`（{r.get('source_format', '')}，语言 {r.get('language', '')}）")
    src = _WPS_SOURCE.get(st.get("words_per_sec_source") or "", "")
    src_txt = f"，{src}" if src else ""
    lines.append(
        f"- 句数 {st.get('sentences')} ｜ 总 {st.get('total_units')} {st.get('unit', '')} ｜ "
        f"估算时长 {st.get('est_duration_sec')} s（{st.get('words_per_sec')} {st.get('unit', '')}/s{src_txt}）｜ "
        f"首句 {st.get('first_sentence_units')} ｜ 末句 {st.get('last_sentence_units')} ｜ 最长句 {st.get('max_sentence_units')}"
    )
    hs = r.get("hook_signals") or {}
    if hs.get("hook_type_guess"):
        lines.append(f"- 钩子类型猜测（仅供宿主模型参考）：{hs['hook_type_guess']}")
    lines += ["", "## 检查项", "", "| 结果 | 级别 | 检查 | 实测 |", "|---|---|---|---|"]
    for c in r.get("checks") or []:
        lines.append(f"| {'✅' if c['ok'] else '❌'} | {c['severity']} | {c['label']} | {str(c['detail']).replace('|', '/')} |")
    lines.append("")
    if r.get("issues"):
        lines += ["## 待改项", ""] + [f"- **{i['severity']}** {i['message']}" for i in r["issues"]] + [""]
    if r.get("lexicon_hits"):
        lines += ["## 红线词命中", ""] + [
            f"- 第 {h['line']} 句：「{h['term']}」（{h['category']}）→ …{h['context']}…" for h in r["lexicon_hits"]
        ] + [""]
    lines += ["## 逐句", "", "| # | 单位数 | 估算秒 | 文本 |", "|---|---|---|---|"]
    for x in r.get("lines") or []:
        lines.append(f"| {x['index']} | {x['units']} | {x['seconds']} | {x['text'].replace('|', '/')} |")
    lines += ["", "> 文本层只做确定性检查；G1 五维 / G2 六维的最终打分仍由宿主模型按 门禁规则.md 给出。", ""]
    return "\n".join(lines)


def render_title_md(r: dict) -> str:
    lines = [f"# {_BADGE.get(r['verdict'], r['verdict'])} — 标题门禁", "",
             f"- 标题：{r.get('input')}",
             f"- 平台：{' / '.join(r.get('platforms') or [])} ｜ 字符数 {r['stats']['chars']} ｜ hashtag {r['stats']['hashtags']} 个"]
    if r.get("formula_signals"):
        lines.append(f"- 命中标题公式信号（启发式，仅供参考）：{'、'.join(r['formula_signals'])}")
    lines += ["", "| 平台 | 结果 | 级别 | 检查 | 实测 |", "|---|---|---|---|---|"]
    for c in r.get("checks") or []:
        lines.append(f"| {c['platform']} | {'✅' if c['ok'] else '❌'} | {c['severity']} | {c['label']} | {str(c['detail']).replace('|', '/')} |")
    lines.append("")
    return "\n".join(lines)