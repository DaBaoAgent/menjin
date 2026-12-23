# menjin — 视频门禁（短视频 / 口播稿发布前质检门禁）

> 阈值与口径唯一来源：`门禁规则.md`（当前 v1.0）
> 安装与自检记录：`SETUP.md`（TY 原机）；`SETUP_公司2.md`（公司2 已部署 + 自检结果）

## 目录

| 路径 | 说明 |
|---|---|
| `门禁规则.md` | G1 前3秒钩子 / G2 封面·标题·素材体检 / G3 画质技术（DOVER）口径与阈值；口播稿审查范本见 `out\` |
| `scripts\` | `py.cmd`（本机 Python 启动器，自动识别 TY / 公司2，可用 `MENJIN_PY` 覆盖）、`prep_media.py`（抽帧/拼图/切点/转写）、`asr_transcribe.py`、`build_breakdown.py`、`dover_score.py` |
| `hook-analyzer\` | bytedance/agentkit-samples 稀疏克隆（前三秒分镜提取，只提数据不评分） |
| `social-account-doctor\` | 账号诊断框架与词典（外部视觉脚本不跑，不配 `VIDEO_ANALYSIS_*`） |
| `DOVER\` | QualityAssessment/DOVER 源码；`pretrained_weights\` 不入库，见 Release 资产 |
| `out\` | 历史报告（`<YYYYMMDD>_<片名>\gate_report.md` + `.json`；口播稿 `script_gate*.md`） |
| `models\` | 本地 ASR 模型（faster-whisper large-v3-turbo，1.6GB，不入库） |
| `inbox\` / `tmp\` | 待检素材 / 临时文件（不入库） |

## 公司2 部署（Windows）

1. `git clone` 本仓库到 `D:\@kaifa\menjin`。
2. 装依赖（按 `SETUP.md` / `SETUP_公司2.md`）：`torch`、`torchvision`、`timm`、`einops`、`decord`、`scikit-video`、`matplotlib`、`faster-whisper`，再 `pip install -e D:\@kaifa\menjin\DOVER --no-deps --no-build-isolation`。
3. 权重（不入库）：`DOVER.pth`（239,729,097 bytes）、`DOVER-Mobile.pth`（42,794,791 bytes）放入 `DOVER\pretrained_weights\`，可从 Release v1.0（https://github.com/DaBaoAgent/menjin/releases/tag/v1.0）下载，或从 TY 的 `D:\@kaifa\menjin\DOVER\pretrained_weights\` 同步；`convnext_tiny_1k_224_ema.pth`（114,414,741 bytes）放 `%USERPROFILE%\.cache\torch\hub\checkpoints\`。公司2 已本地就位（见 `SETUP_公司2.md`）。
4. ASR 模型：faster-whisper large-v3-turbo 放 `models\faster-whisper-large-v3-turbo\`（公司2 已从本机 `D:\@kaifa\tuangou\runtime\fw-models\large-v3-turbo-ct2` 复制同款；TY 在 `models\faster-whisper-large-v3-turbo\`）。
5. `scripts\py.cmd` 自动选本机 Python（TY = `C:\Users\20200\...\Python312`，公司2 = `C:\Users\Administrator\...\Python311`）；特殊路径用环境变量 `MENJIN_PY` 覆盖。
6. 自检：`scripts\py.cmd scripts\dover_score.py -v DOVER\demo\17734.mp4 --mobile` 应输出 fused ≈ 0.6042（公司2 实测 2.2 s）。
