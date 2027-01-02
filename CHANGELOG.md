# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格；规则阈值变更以 `门禁规则.md` 版本号为准。

## [2.2.0] — 2027-01-02（规则 v1.5，阈值口径未变）

### Added

- **`menjin script --wps` / `--words-per-sec`**：按稿件临时覆盖口播稿估算语速（单位同 `words_per_sec`，中文 字/秒、英文/西语 词/秒），不改 `projects.yaml`、不改代码；非正数报错退出码 1。旧调用方式不变。
- 优先级统一为 **命令行 `--wps` > 项目档案 `projects.yaml` 的 `script.words_per_sec` > 语言默认（`zh` 4.0 / 其他 2.5）**；`script_gate` 输出 `stats.words_per_sec_source`（`cli` / `project` / `default`），`script_gate.md` 标注取值来源。

### Changed

- `projects.yaml` 的 `dabb` 档案 `script.words_per_sec` 由 5.6 改为 **4.2**（实测 4.1–4.4 字/秒，2027-01-02 宝哥批复可灵活变动）。
- README 补「语速 `words_per_sec` 的优先级」说明与 `--wps` 用法；版本号 2.2.0。

## [2.1.0] — 2027-01-02（规则 v1.5）

### Added

- **判定回归评测 `menjin eval`**：`evals/cases/*.json` 边界用例（输入 + 期望判定）+ `--samples <目录>` 回放历史送检 `gate_report.json`（期望取当时记录的 verdict），输出 `{cases, samples, overall}` 通过率与 `failed[]`；边界用例进 CI。现在 20 条边界用例 + 16 条历史送检报告全过（优化前 12/20 + 16/16）。
- `config/rules.yaml` 新增 `g1.require_all_dims` / `g1.rounding` / `g1.dim_aliases` / `g2.core_dims`，`rules --verify` 双向校验这些开关与 `门禁规则.md` §0.1 条款一致。

### Fixed

- **G1 缺维度被按残差求和**：以前只填 3 维就出总分（如 3 个 9 分算成 6.3 判 WARN），现在缺任一维 = 未测、不出总分，总判定落 INCOMPLETE。
- **旧版报告判定不重算**：v1.0 报告的英文维度键（`visual_impact / language_hook / emotion / info_density / pacing`）与只有 `score` 没分维的写法，以前被静默跳过、保留旧判定；现在按别名归一后照常重算（真实样本 001_Tina_Aumont 命中）。
- **G2 计数/维度写法兼容**：只有 `p0_count/p1_count` 的报告不再跳过；旧版 `scores`（`D1_封面` 这种带后缀的键）参与「核心维度 ≤ 2 → WARN」判定。
- **§3.4 硬指标缺测沿用旧 PASS**：硬指标任一缺测时 G3 = 未测（以前保留报告里写死的 PASS）。
- **G1 总分舍入**：改用四舍五入（half-up），4.85 现在记 4.9 而不是 4.8。

### Changed

- `verdict_note` 每条门的判定都带依据：`G1 WARN（6.4/10，PASS ≥ 7.0，WARN ≥ 5.0）｜G2 WARN（P0=0，P1=4）｜G3 BLOCK（fused 0.4487，PASS ≥ 0.70，WARN ≥ 0.55） → 总判定 BLOCK`。
- 门禁规则.md 升 v1.5，新增 §0.1「判定合成口径」，阈值不变。

## [2.0.0] — 2026-12-26

### Added

- **统一 CLI `menjin`**（`python -m menjin` / `menjin.cmd` / 安装后的 `menjin`）：`doctor`、`projects`、`rules`、`probe`、`prep`、`breakdown`、`dover`、`script`、`title`、`cover`、`run`、`report` 共 12 个子命令，stdout 一行 JSON，退出码可脚本判定（PASS/WARN=0，BLOCK=2，INCOMPLETE/未测=3，错误=1）。
- **多项目档案 `projects.yaml`**：`generic / autoxu / luhong / jiuyi / code-promo / donghua`，按 id 或别名（大小写不敏感）套用品类（`dover` / `motion_graphics`）、语言、目标平台、目录命名、收严 spec、口播稿口径；新增项目只改 YAML，不改代码。
- **机器可读规则镜像 `config/rules.yaml`**：`门禁规则.md` 仍是唯一来源，`menjin rules --verify` 逐步校验文档关键阈值与 YAML 一致（CI 强制）。
- **G3 技术体检 `menjin probe`**：单次 ffmpeg 解码同时出解码错误 / 黑帧（blackdetect）/ 冻帧（freezedetect）/ EBU R128 响度与真峰；mp4 faststart 直接扫顶层 box；按平台口径 + 项目 spec 检查画幅、分辨率、帧率、编码、像素格式、YouTube Shorts ≤180s。至此 §3.4「排版动效」品类的硬指标有了完整可执行实现。
- **§3.4 品类判定**：`jiuyi` / `code-promo` 等 `motion_graphics` 项目按硬指标判定（技术分位 ≥80、解码 0 错、黑帧 0、响度 −15.5~−13.0 LUFS & 真峰 ≤−1.0 dBFS、规格全过），DOVER fused / 美学分位仅作提示。
- **口播稿 / 标题 / 封面门禁**：`menjin script`（红线词、估算时长、首末句长度、句数、废话开场、CTA、钩子信号）、`menjin title`（红线词、平台字数、核心词位置、hashtag 数量、标题公式信号）、`menjin cover`（比例、分辨率、对比度、亮度、主色；多平台时主平台 BLOCK、其余平台 WARN 提示另出）。
- **一键送检 `menjin run`**：`probe` + `prep` + `dover` 三个子进程并行，自动生成 `evidence.json` 字段、`gate_report.json` 骨架与 `gate_report.md`，并给出下一步提示；`menjin report` 补全判定并按固定结构渲染 Markdown。
- **缓存与并行**：`prep` 4 个 ffmpeg 任务 + ASR 并行、manifest 指纹命中秒回；DOVER 结果按视频 sha256 + 模型 + opt 哈希 + seed 缓存（`tmp/.cache/dover/`）；`prep --force` / `dover --no-cache` 可强制重算。
- **兼容旧入口**：`scripts/prep_media.py`、`asr_transcribe.py`、`build_breakdown.py`、`dover_score.py` 保留原命令行参数与输出字段，改为调用 `menjin` 包的薄封装。
- 测试（`tests/`，64 个 unittest 用例）、GitHub Actions CI（Python 3.9 / 3.11 / 3.12）、`LICENSE`、`THIRD_PARTY_NOTICES.md`、`CONTRIBUTING.md`、`pyproject.toml`、`.gitattributes`。

### Changed

- 代码不再写死 `D:\@kaifa\menjin`：所有路径相对仓库根（`menjin/paths.py`），可用 `MENJIN_ROOT`、`MENJIN_DOVER_DIR`、`MENJIN_ASR_MODEL`、`MENJIN_CACHE_DIR`、`FFMPEG_BIN`、`FFPROBE_BIN` 覆盖。
- DOVER 封装不再 `os.chdir`：权重按 `DOVER/` 解析，任意 cwd、多进程并行安全；torch / DOVER 延迟导入，轻量命令与单元测试无需装 torch。
- `build_breakdown.py --workdir` 优先调用官方 `analyze_hook_segments.py` 生成 `hook_segments.json`，缺脚本时用等价实现兜底。
- `scripts/py.cmd` 追加 Python 路径探测候选（`MENJIN_PY` > TY Python312 > 公司2 Python311 > 其他 Python312 > PATH）；新增根目录 `menjin.cmd`。
- 门禁规则文档补「工具层」说明与变更记录行（阈值口径未变）。

### Removed

- `DOVER/**/.ipynb_checkpoints/`（13 个编辑器残留文件）。
- `DOVER/dover_predictions/kinetics_400_1.csv`、`yfcc_100m_1.csv`（约 37 MB，运行时未引用，上游 README 仍保留外链）。

## [1.2.0] — 2026-12-26（规则）

- 词表补齐（阈值/判定口径不变）：口播稿 CTA 词典 `cta_markers` 补入西语 `enlace`、`escríbenos`（原缺西语「链接」直译，导致真实西语 CTA 句被判无 CTA，源自 `jiuyi es-02-v3` 送检），同步 `config/rules.yaml` 版本号 1.2。

## [1.1.0] — 2026-12-26（规则）

- `门禁规则.md` 新增 §3.4「排版动效（Auto-Video 风格）」品类 G3 口径：LSVQ_Test 技术分位 ≥80、解码错误 0、blackdetect 0 命中、EBU R128 −15.5~−13.0 LUFS 且真峰 ≤−1.0 dBFS、画幅/帧率/编码符合平台口径；DOVER fused 仅作美学提示。
- 新增校准样本 #8：`jiuyi es-02 v2`（fused 0.3972，技术分位 87.6，按 §3.4 判 PASS）。

## [1.0.0] — 2026-12-22

- 首版：G1 前 3 秒钩子（hook-analyzer 降级拆解 + 宿主模型 5 维打分）、G2 封面/标题/素材体检（6 维 + P0/P1/P2）、G3 画质技术（DOVER fused ≥0.70 / 0.55–0.69 / <0.55）。
- 脚本：`prep_media.py`、`asr_transcribe.py`、`build_breakdown.py`、`dover_score.py`；报告模板与校准样本 #1–#7。