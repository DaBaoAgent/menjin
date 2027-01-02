# menjin · 视频门禁

**发布前几分钟，把一条短视频 / 口播稿 / 封面 / 标题过一遍可复现的质检门禁。**

[![CI](https://github.com/DaBaoAgent/menjin/actions/workflows/ci.yml/badge.svg)](https://github.com/DaBaoAgent/menjin/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](#部署)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Rules](https://img.shields.io/badge/%E9%97%A8%E7%A6%81%E8%A7%84%E5%88%99-v1.1-blue.svg)](%E9%97%A8%E7%A6%81%E8%A7%84%E5%88%99.md)

`menjin` 把短视频发布前的「**G1 前 3 秒钩子 · G2 封面/标题/素材体检 · G3 画质技术**」三道门禁收进一个命令行工具：确定性检查全部由脚本完成并输出证据，需要「看片」的美学/钩子评分留给宿主模型，分数怎么合、报告怎么写，规则和代码说了算。

它给多个内容项目共用——`AutoXu`、`luhong`、`jiuyi`、代码宣传片、`donghua`……新增一个项目只改 `projects.yaml`，不改一行代码。

---

## 为什么用它

- **阈值只写一处**：`门禁规则.md` 是唯一口径来源，`config/rules.yaml` 是它的机器可读镜像；`menjin rules --verify` 与 CI 强制二者一致，脚本里不写死任何阈值。
- **一条命令跑完能自动跑的全部**：`menjin run` 并行跑技术体检 + 抽帧转写 + DOVER 打分，产出 `gate_report.json` 骨架与 `gate_report.md`；宿主模型只需补 G1/G2 打分。
- **快且省**：一次 ffmpeg 解码同时出解码错误 / 黑帧 / 冻帧 / 响度；DOVER 结果按素材指纹缓存；抽帧、转写互不等待；同一素材复跑秒回。
- **不同项目不同口径**：竖屏真人实拍（`dover`）与排版动效（`motion_graphics`，规则 §3.4）用不同 G3 判法；语言、目标平台、命名、口播稿字数全部按项目档案自动套用。
- **轻量可测试**：核心逻辑 85 个单元测试，`pip install pyyaml numpy pillow` 即可在 CI 跑全量测试，不需要 GPU、torch 或 ffmpeg。

## 三道门禁

| 门禁 | 管什么 | 判定 | 谁来测 | 命令 |
|---|---|---|---|---|
| **G1 前 3 秒钩子** | 前 3 秒留不留人 | 5 维加权总分 ≥7.0 PASS ｜ 5.0–6.9 WARN ｜ ≤4.9 BLOCK | 脚本抽前 3 秒帧 / 切点 / 首 3 秒转写 → 宿主模型打分 | `menjin prep` · `menjin breakdown` |
| **G2 封面 / 标题 / 素材** | 点不点进来、首帧是否货不对板 | 无 P0 且 P1=0 PASS ｜ P1≥1 或核心维 ≤2 分 WARN ｜ 有 P0 BLOCK | 脚本做封面与标题技术体检 → 宿主模型看片打 6 维 | `menjin cover` · `menjin title` |
| **G3 画质技术** | 清晰度 / 压缩 / 噪点 / 规格达标 | `dover` 品类：DOVER `fused` ≥0.70 / 0.55–0.69 / <0.55；`motion_graphics` 品类：§3.4 硬指标全达标 PASS | 脚本全自动 | `menjin probe` · `menjin dover` |
| 口播稿 | 红线词、时长、首末句、废话开场、CTA | 红线词 / 超时 / 首末句超限 BLOCK；其余 WARN | 脚本全自动 | `menjin script` |

总判定：任一 BLOCK → **BLOCK**；否则任一 WARN → **WARN**；三门全 PASS → **PASS**；有门未测且无 BLOCK/WARN → **INCOMPLETE**。

```
G1 钩子  ─┐
G2 体检  ─┼─► 任一 BLOCK → ❌ BLOCK（别发）
G3 技术  ─┤    否则任一 WARN → ⚠️ WARN（可发但建议先改）
口播/封面/标题 ─┘    全 PASS → ✅ PASS（可发）｜有未测 → ⏳ INCOMPLETE
```

### §3.4 排版动效（`motion_graphics`）硬指标

`jiuyi`、`code-promo` 等动效类项目不使用 `fused` 阈值，改看 5 条硬指标（全部来自 `menjin probe` + `menjin dover`，一次跑完）：

| 指标 | 达标线 |
|---|---|
| DOVER LSVQ_Test 技术分位 | ≥ 80 |
| 解码错误（`ffmpeg -loglevel level+info` 的 `[error]/[fatal]/[panic]`） | = 0 |
| 黑帧 `blackdetect(d=0.05, pic_th=0.98)` | 0 命中 |
| EBU R128 响度 / 真峰 | −15.5 ~ −13.0 LUFS 且真峰 ≤ −1.0 dBFS |
| 画幅 / 帧率 / 编码 / faststart | 符合平台口径 + 项目 spec |

DOVER `fused` 与美学分位仅作提示，不作 BLOCK。

## 架构

```mermaid
flowchart LR
    U[宿主模型 / 人] --> CLI["menjin CLI<br/>python -m menjin / menjin.cmd"]
    subgraph CFG[单一来源配置]
        DOC[门禁规则.md]
        RY[config/rules.yaml]
        PY[projects.yaml]
        DOC -. rules --verify .-> RY
    end
    CLI --> RUN["menjin run<br/>并行调度"]
    RUN --> PROBE["probe<br/>1 次 ffmpeg 解码<br/>解码错/黑帧/冻帧/响度/规格"]
    RUN --> PREP["prep<br/>前3秒帧 · 全片帧 · 拼图 · 切点<br/>faster-whisper 转写"]
    RUN --> DOVER["dover<br/>DOVER / DOVER-Mobile<br/>结果缓存"]
    PREP --> BD["breakdown<br/>→ hook_segments.json"]
    PROBE --> VERDICT["verdict<br/>G3 + 三门合成"]
    DOVER --> VERDICT
    CLI --> TEXT["script · title · cover<br/>口播稿 / 标题 / 封面体检"]
    VERDICT --> REP["report<br/>gate_report.json + gate_report.md"]
    TEXT --> REP
    CFG --> CLI
    U -. 看前3秒帧/封面/标题 填 G1 G2 .-> REP
```

## 快速开始

需要 Python ≥ 3.9。轻量命令（`doctor` / `rules` / `script` / `title` / `cover`）只依赖 `PyYAML`（封面体检另需 `numpy`、`Pillow`）；`probe` / `prep` 需要 `ffmpeg`、`ffprobe`；`dover` 需要 DOVER 权重与 torch；`prep` 的转写需要 faster-whisper 模型。部署细节见「[部署](#部署)」。

```powershell
# Windows（仓库自带启动器，自动找本机 Python）
git clone https://github.com/DaBaoAgent/menjin.git D:\@kaifa\menjin
cd D:\@kaifa\menjin
.\menjin.cmd doctor              # 环境自检：依赖 / 权重 / 模型 / 规则一致性
.\menjin.cmd projects            # 看已登记的项目档案
```

```bash
# Linux / macOS / 任何装了 Python 的机器
python -m pip install pyyaml numpy pillow   # 或 pip install -e .
python -m menjin doctor
```

`doctor` 的每项检查都有 `✅ / ⚠️ / ❌` 与修复提示；加 `--json` 输出机器可读结果。

### 送检一条成片

```powershell
.\menjin.cmd run D:\@kaifa\jiuyi\04_成片\es-02-v2\es-02-v2_1080x1920.mp4 `
  --project jiuyi --slug es-02-v2 `
  --cover D:\@kaifa\jiuyi\04_成片\es-02-v2\cover_1080x1920.png
```

`run` 会并行做三件事，然后自动写报告骨架：

1. `probe`：解码错误 / 黑帧 / 冻帧 / 响度 / 平台与项目规格 → `tmp/<片名>/probe.json`
2. `prep`：前 3 秒帧（4 fps、宽 360，给宿主模型看）+ 全片帧 + 拼图 + 0–3 秒切点 + faster-whisper 词级转写 → `tmp/<片名>/manifest.json`、`transcript.json`
3. `dover`：DOVER 完整模型打分（结果缓存）→ `tmp/<片名>/dover.json`
4. `breakdown` + `hook_segments`：本地降级拆解 → `breakdown.json`，前三秒结构交官方 `analyze_hook_segments.py`
5. 合成 G3 判定，生成 `out/<日期>_<片名>/gate_report.json`（G1/G2 为「未测」）与 `gate_report.md`

stdout 一行 JSON 摘要（实测 `jiuyi es-02-v2`，44.3 s 竖屏成片）：

```json
{
  "project": "jiuyi", "slug": "es-02-v2-selftest",
  "out_dir": "D:\\@kaifa\\menjin\\out\\20261226_jiuyi_es-02-v2",
  "verdict": "INCOMPLETE",
  "gates": {"G1": "未测", "G2": "未测", "G3": "PASS"},
  "g3": {
    "verdict": "PASS",
    "rule_applied": "门禁规则 v1.1 §3.4 排版动效（Auto-Video 风格） 品类口径",
    "fused": 0.3972,
    "hard_metrics": {
      "lsvq_test_technical_percentile": 87.6, "decode_errors": 0, "blackdetect_hits": 0,
      "integrated_lufs": -14.2, "true_peak_dbfs": -1.3, "spec_ok": true
    }
  },
  "next": "宿主模型看 workdir/front3s 前 3 秒帧、封面与标题后，把 gates.G1 / gates.G2 填进 gate_report.json，再跑 report --write --md",
  "elapsed_sec": 60.9
}
```

接下来宿主模型只需看 `tmp/<片名>/front3s/`（前 3 秒帧）与转写，把 `gates.G1`、`gates.G2` 填进 `gate_report.json`，再跑：

```powershell
.\menjin.cmd report out\20261226_jiuyi_es-02-v2\gate_report.json `
  --write --md out\20261226_jiuyi_es-02-v2\gate_report.md
```

`report` 会按权重重算 G1、按 P0/P1 重算 G2、重算 G3 与总判定，并渲染固定结构的 `gate_report.md`（第一行总判定 → 输入四件套 → 总表 → 必改 Top 3 → G1/G2/G3 → 数据来源/耗时/失败项）。不传 `--write` 时只读不改，适合复核历史报告：

```powershell
.\menjin.cmd report out\20261226_es-02-v2\gate_report.json --md tmp\preview.md
```

### 判定回归评测（改规则 / 改代码后必跑）

```powershell
.\menjin.cmd eval --samples <历史送检目录> --md tmp\eval.md    # 边界用例 + 历史 gate_report 回放
```

- 边界用例在 `evals/cases/*.json`（输入 + 期望判定，改规则必须保持全过）；`--samples` 回放历史送检报告，期望取报告里当时记录的 verdict。
- 输出 `{cases, samples, overall}` 三组通过率与 `failed[]`；全过退出码 0，有失败退出码 2。CI 跑边界用例。

### 分项命令

```powershell
# 口播稿：红线词 / 估算时长 / 首末句 / 句数 / 废话开场 / CTA / 钩子信号
.\menjin.cmd script D:\@kaifa\luhong\video-01-persona\work\ip\ep55_test_ride\script_lines.json --project luhong
.\menjin.cmd script script.txt --project autoxu --lang zh --out-dir out\20261226_xxx
# 按稿件临时改语速（不改项目档案、不改代码）：--wps 等价 --words-per-sec
.\menjin.cmd script script.txt --project dabb --wps 4.4

# 标题：红线词 / 平台字数 / 核心词位置 / hashtag 数量 / 标题公式信号
.\menjin.cmd title "这款轮椅我骑了 300 天，才发现一个秘密 #轮椅 #测评 #真实体验" --platforms tiktok --keyword 轮椅

# 封面：比例 / 分辨率 / 对比度 / 亮度 / 主色（主平台 BLOCK，其余平台提示另出）
.\menjin.cmd cover cover_1080x1920.png --platforms tiktok,youtube

# 技术体检：解码错误 / 黑帧 / 冻帧 / 响度 / 规格
.\menjin.cmd probe video.mp4 --project luhong --out tmp\video\probe.json

# DOVER 打分（--mobile 快筛只看 fused；正式判定用完整模型）
.\menjin.cmd dover video.mp4 --out tmp\video\dover.json
.\menjin.cmd dover video.mp4 --mobile

# 只抽帧/转写/拆解（调试或单独重跑）
.\menjin.cmd prep video.mp4 --workdir tmp\ep60 --srt subtitles.srt --language en
.\menjin.cmd breakdown --workdir tmp\ep60 --hook-segments
```

旧脚本入口保持兼容，参数不变（内部调用 `menjin` 包）：

```powershell
.\scripts\py.cmd scripts\prep_media.py video.mp4 --workdir tmp\ep60 --no-asr
.\scripts\py.cmd scripts\build_breakdown.py --workdir tmp\ep60 --hook-segments
.\scripts\py.cmd scripts\dover_score.py -v video.mp4 --out tmp\ep60\dover.json
.\scripts\py.cmd scripts\asr_transcribe.py video.mp4 --out tmp\ep60\transcript.json --language en
```

## 项目档案（`projects.yaml`）

`menjin run --project <id|别名>` 会套用下面这些口径；别名解析大小写不敏感：

| id | 显示名 | 别名 | G3 品类 | 口播语言 | 默认平台 | 报告目录 / spec |
|---|---|---|---|---|---|---|
| `generic` | 通用（未登记项目） | default、通用 | `dover` | auto | tiktok | `{date}_{slug}` |
| `autoxu` | AutoXu / 艾伦系列 | AutoXu、alanxu、艾伦 | `dover` | zh | youtube / tiktok / x | `{date}_{slug}`，口播 4.0 字/秒 |
| `luhong` | 陆鸿新 IP | 陆鸿 | `dover` | en | tiktok / youtube / x | `{date}_luhong_{slug}`，1080×1920@24；口播 ≤30 s、首句 ≤12 词、末句 ≤10 词、单句 ≤16 词、4–12 句、2.4 词/秒 |
| `jiuyi` | 就医项目 | 就医 | `motion_graphics` | es | tiktok / youtube | `{date}_{slug}`，1080×1920@30 |
| `code-promo` | 代码宣传片 | code_promo、codepromo、代码宣传片 | `motion_graphics` | zh | douyin / xiaohongshu | `{date}_{slug}` |
| `donghua` | donghua 动画 | 动画 | `dover` | zh | douyin / tiktok | `{date}_{slug}` |
| `dabb` | DabaoAi XHP（AI 口播视频） | dabb、DabaoAi、xhp、XHP | `motion_graphics` | zh | douyin | `{date}_{slug}`，1080×1920@30；口播 4.2 字/秒 |

> 平台键名见 `config/rules.yaml` 的 `platforms`（`douyin` / `xiaohongshu` / `youtube` / `tiktok` / `x`）。
>
> **语速 `words_per_sec` 的优先级**（`menjin script` 估算时长的除数，中文单位「字/秒」，英文/西语「词/秒」）：
> 1. 命令行 `--wps` / `--words-per-sec`（只影响这一稿，不改文件）；
> 2. 项目档案 `projects.yaml` 里该项目的 `script.words_per_sec`（如 `dabb` 4.2、`autoxu` 4.0、`luhong` 2.4）；
> 3. 语言默认：`zh` 4.0，其他 2.5。
>
> 实测评测语速可以浮动，所以数值不写死在代码里；需要用哪个值就改 `projects.yaml`（按项目）或在命令上加 `--wps`（按稿件）。输出 JSON 的 `stats.words_per_sec_source` 会标明这次取的是 `cli` / `project` / `default`。

新项目直接追加一段即可，不必改代码：

```yaml
  xiangge:
    name: 翔哥系列
    aliases: [xiangge, 翔哥]
    category: dover          # 或 motion_graphics
    language: zh
    platforms: [douyin, tiktok]
    naming: "{date}_xiangge_{slug}"
    script: {words_per_sec: 4.2}
```

## 规则单一来源

- **唯一来源**：`门禁规则.md`（当前 **v1.1**，生效 2026-12-26）。改阈值/口径：文档版本号 +1 → 写日期与原因 → 文末「变更记录」追加一行 → 同步 `config/rules.yaml`。
- **一致性校验**：`menjin rules --verify` 逐项检查文档里的关键阈值字符串（版本号、G1 7.0/5.0、G3 0.70/0.55、§3.4 的 80 / −15.5~−13.0 LUFS / ≤−1.0 dBFS / `blackdetect d=0.05,pic_th=0.98` / 解码错误 0、平台口径表）是否与 `config/rules.yaml` 一致；CI 与 `menjin doctor` 都会跑。
- 运行时所有判定阈值来自 `config/rules.yaml`；`projects.yaml` 只放项目口径（品类、语言、平台、收严 spec、口播稿限制）。

## 性能（实测 · 公司2 · 12 逻辑核 CPU / 16 GB）

| 场景 | 耗时 |
|---|---|
| `probe` 44.3 s 1080×1920 成片（解码 + 黑帧 + 冻帧 + 响度 + 规格，单次解码） | **2.5 s** |
| `prep` 10 s 演示片（4 路 ffmpeg 并行：前 3 秒帧 / 全片帧 / 拼图 / 切点） | 1.2 s；同参数复跑命中缓存 **0 s** |
| `prep` 44.3 s 成片 + faster-whisper large-v3-turbo CPU 转写 | 59.8 s（ASR 占绝大部分） |
| `dover` 完整模型 10 s 演示片 | 首次 15.1 s（含模型加载）；同素材再跑命中缓存 **0 s** |
| `menjin run` 44.3 s 成片（probe + prep + dover 并行，含转写与拆解） | **60.9 s**（串行约 118 s；瓶颈是 ASR 与 DOVER 抢 CPU） |
| 85 个单元测试 | 1.1 s |

缓存位置：`tmp/.cache/dover/<视频sha前24>-<模型>-<opt前8>-s<seed>.json`；`prep` 用「视频大小 + mtime + 字幕 + 语言 + ASR 开关」指纹命中 `manifest.json`。强制重算：`prep --force`、`dover --no-cache`、`run --force-prep` / `--no-cache`。

## 目录与产物

```
menjin/
├─ 门禁规则.md             # 唯一口径来源（v1.1）
├─ config/rules.yaml       # 机器可读规则镜像（阈值 / 平台表 / 词典）
├─ projects.yaml           # 项目档案（新增项目只改这里）
├─ menjin/                 # 工具包
│  ├─ cli.py               # 统一入口（13 个子命令）
│  ├─ paths.py             # 路径解析（环境变量可覆盖）
│  ├─ rules.py             # 规则加载 / 判定函数 / 文档一致性校验
│  ├─ profiles.py          # 项目档案
│  ├─ media.py             # ffprobe / 抽帧 / 拼图 / 切点 / SRT / prep 缓存
│  ├─ asr.py               # faster-whisper 转写（延迟导入）
│  ├─ probe.py             # G3 技术体检（单次解码 + faststart + 规格）
│  ├─ dover.py             # DOVER 打分（缓存，无 chdir）
│  ├─ breakdown.py         # 降级拆解 + hook_segments
│  ├─ script_gate.py       # 口播稿 / 标题门禁
│  ├─ cover_gate.py        # 封面技术体检
│  ├─ verdict.py           # G3 合成 / 三门判定 / gate_report 归一
│  ├─ report.py            # gate_report.md 渲染
│  ├─ evaluate.py          # 判定回归评测（menjin eval：边界用例 + 历史报告回放）
│  └─ doctor.py            # 环境自检
├─ evals/cases/            # 判定边界用例（输入 + 期望判定）与 fixtures
├─ scripts/                # py.cmd 启动器 + 4 个兼容薄封装
├─ tests/                  # 85 个 unittest 用例
├─ out/<YYYYMMDD>_<片名>/  # 历史报告与校准证据（gate_report.md/.json、script_gate*.md、cover/title_gate）
├─ tmp/<片名>/             # 中间产物（不看片不入库）：front3s/、frames/、sheets/、manifest.json、transcript.json、probe.json、dover.json、breakdown.json、hook_segments.json
├─ tmp/.cache/             # DOVER 结果缓存
├─ DOVER/                  # QualityAssessment/DOVER 源码 + 参考分位库（权重不入库）
├─ hook-analyzer/          # bytedance/agentkit-samples 稀疏克隆（只用 analyze_hook_segments.py）
├─ social-account-doctor/  # G2 体检框架与红线词典参考
├─ models/                 # faster-whisper 模型（1.6 GB，不入库）
└─ inbox/                  # 待检素材（不入库）
```

报告字段约定（`gate_report.json` 最小骨架，可自由加字段，`report` 只补不改）：

```json
{
  "rules_version": "门禁规则.md v1.1",
  "date": "2026-12-26", "project": "jiuyi", "slug": "es-02-v2", "platforms": ["tiktok", "youtube"],
  "gates": {
    "G1": {"dims": {"视觉冲击力": 8, "语言钩子": 7, "情绪唤起": 6, "信息密度": 7, "节奏掌控": 8}},
    "G2": {"p0": 0, "p1": 0, "dims": {"D1": 4, "D2": 4, "D3": 4, "D4": 4, "D5": 3, "D6": 4}},
    "G3": {"rule_applied": "门禁规则 v1.1 §3.4 排版动效", "hard_metrics": {"lsvq_test_technical_percentile": 87.6,
            "decode_errors": 0, "blackdetect_hits": 0, "integrated_lufs": -14.2, "true_peak_dbfs": -1.3, "spec_ok": true}}
  },
  "top3": ["..."], "inputs": {"video": "...", "cover": "...", "title": "...", "platforms": ["tiktok"]}
}
```

### 退出码（脚本判定用）

| 子命令 | 退出码 |
|---|---|
| `script` / `title` / `cover` / `report` | `0` PASS 或 WARN ｜ `2` BLOCK ｜ `3` 未测 / INCOMPLETE ｜ `1` 运行错误；加 `--no-fail` 一律 `0` |
| `eval` | `0` 用例全过 ｜ `2` 有用例失败 ｜ `1` 运行错误 |
| `run` | 只要流程跑完就 `0`（摘要里看 `gates` 与 `errors`） |
| `probe` / `prep` / `breakdown` / `dover` | `0` 成功（结果看 JSON）；`1` 运行错误 |

stdout 一律一行 JSON（`ensure_ascii=False`），stderr 留给日志。

## 部署

两台 Windows 机器的安装与自检记录在 [`SETUP.md`](SETUP.md)（TY）与 [`SETUP_公司2.md`](SETUP_公司2.md)（公司2），要点：

1. `git clone https://github.com/DaBaoAgent/menjin.git D:\@kaifa\menjin`（其他路径可设 `MENJIN_ROOT`）。
2. Python 依赖：`pip install pyyaml numpy pillow`（轻量）；`pip install -e DOVER --no-deps --no-build-isolation` + CPU 版 `torch torchvision timm einops decord scikit-video matplotlib faster-whisper`（完整能力）。
3. DOVER 权重（不入库）：从本仓库 GitHub Release 下载 `DOVER.pth`、`DOVER-Mobile.pth` 放到 `DOVER\pretrained_weights\`；`convnext_tiny_1k_224_ema.pth` 放 `%USERPROFILE%\.cache\torch\hub\checkpoints\`。
4. ASR 模型（不入库）：faster-whisper large-v3-turbo 放 `models\faster-whisper-large-v3-turbo\`。
5. ffmpeg / ffprobe 在 PATH 上即可（找不到时回退到 `D:\@kaifa\tools\ffmpeg\bin\`；也可用 `FFMPEG_BIN` / `FFPROBE_BIN` 指定）。
6. 自检：`.\menjin.cmd doctor` 应全部 ✅；`.\menjin.cmd dover DOVER\demo\17734.mp4 --mobile` 应得 `fused = 0.6042`，完整模型应得 `0.4212`。

环境变量覆盖：`MENJIN_ROOT`、`MENJIN_RULES`、`MENJIN_PROJECTS`、`MENJIN_DOVER_DIR`、`MENJIN_ASR_MODEL`、`MENJIN_CACHE_DIR`、`FFMPEG_BIN`、`FFPROBE_BIN`、`MENJIN_PY`（`py.cmd` 用的解释器）。

## 开发与测试

```powershell
.\scripts\py.cmd -m unittest discover -s tests -v     # 85 个用例
.\scripts\py.cmd -m menjin rules --verify             # 规则镜像一致性
.\scripts\py.cmd -m menjin doctor --json              # 环境自检
```

CI（GitHub Actions，Python 3.9 / 3.11 / 3.12）只装 `pyyaml numpy pillow`，跑规则一致性、项目档案与全量单元测试。贡献指南与约定见 [`CONTRIBUTING.md`](CONTRIBUTING.md)，版本记录见 [`CHANGELOG.md`](CHANGELOG.md)。

## 许可与第三方

- 本项目代码：[MIT](LICENSE)。
- 随仓第三方组件与裁剪说明：[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)（DOVER · S-Lab License 1.0；hook-analyzer · Apache-2.0；social-account-doctor · MIT）。
- 权重大件（`*.pth`）、ASR 模型、`models/`、`tmp/`、`inbox/` 不入库；`out/` 下的历史报告随仓保留，作为判定口径的校准证据。

## FAQ

**Q：封面是 9:16，为什么 `--platforms tiktok,youtube` 不是 BLOCK？**
一张图只能匹配一个主平台比例。主平台（第一个）按 BLOCK 判，其余平台降为 WARN 提示「该平台需另出一张」（YouTube 缩略图要 16:9 1280×720）。

**Q：`run` 之后为什么总判定是 INCOMPLETE？**
G1（看前 3 秒帧）和 G2（看封面/标题）需要宿主模型打分，`run` 只填 G3。填好 `gate_report.json` 的 `gates.G1` / `gates.G2` 后 `menjin report ... --write --md ...` 即可得到最终 PASS/WARN/BLOCK。

**Q：DOVER 打分复跑结果一样吗？**
一样。固定 `seed=0`、CPU 推理，并按视频 sha256 + 模型 + opt 哈希 + seed 缓存；`--no-cache` 可强制重算。`DOVER-Mobile` 只做快筛（只看 fused，分位表不适用），正式 G3 判定用完整模型。

**Q：新项目怎么接入？**
在 `projects.yaml` 追加一段（见上），`menjin projects` 能看到、`menjin run --project <新id>` 能跑通即可；若品类特殊，在 `config/rules.yaml` 与 `门禁规则.md` 里同步新增口径并跑 `rules --verify`。

**Q：`scripts\py.cmd` 找错 Python 怎么办？**
设环境变量 `MENJIN_PY` 指向目标 `python.exe`，或直接 `python -m menjin ...`。