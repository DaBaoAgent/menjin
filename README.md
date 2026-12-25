# menjin — 视频门禁（短视频 / 口播稿发布前质检门禁）

> 阈值与口径唯一来源：`门禁规则.md`（当前 v1.0）
> 安装与自检记录：`SETUP.md`

## 目录

| 路径 | 说明 |
|---|---|
| `门禁规则.md` | G1 前3秒钩子 / G2 封面·标题·素材体检 / G3 画质技术（DOVER）口径与阈值；口播稿审查范本见 `out\` |
| `scripts\` | `py.cmd`（本机 Python 启动器，换机需改路径）、`prep_media.py`（抽帧/拼图/切点/转写）、`asr_transcribe.py`、`build_breakdown.py`、`dover_score.py` |
| `hook-analyzer\` | bytedance/agentkit-samples 稀疏克隆（前三秒分镜提取，只提数据不评分） |
| `social-account-doctor\` | 账号诊断框架与词典（外部视觉脚本不跑，不配 `VIDEO_ANALYSIS_*`） |
| `DOVER\` | QualityAssessment/DOVER 源码；`pretrained_weights\` 不入库，见 Release 资产 |
| `out\` | 历史报告（`<YYYYMMDD>_<片名>\gate_report.md` + `.json`；口播稿 `script_gate*.md`） |
| `models\` | 本地 ASR 模型（faster-whisper large-v3-turbo，1.6GB，不入库） |
| `inbox\` / `tmp\` | 待检素材 / 临时文件（不入库） |

## 公司2 部署（Windows）

1. `git clone` 本仓库到 `D:\@kaifa\menjin`。
2. 重启依赖（按 `SETUP.md` 装）：`torch`、`torchvision`、`timm`、`einops`、`decord`、`scikit-video`、`matplotlib`、`faster-whisper`，再 `pip install -e D:\@kaifa\menjin\DOVER --no-deps --no-build-isolation`。
3. 权重：从本仓库 Release 下载 `DOVER.pth`、`DOVER-Mobile.pth` 放入 `DOVER\pretrained_weights\`；`convnext_tiny_1k_224_ema.pth` 放 `%USERPROFILE%\.cache\torch\hub\checkpoints\`。
4. ASR 模型：faster-whisper large-v3-turbo 放 `models\faster-whisper-large-v3-turbo\`（本机 `D:\@kaifa\tuangou\runtime\fw-models\large-v3-turbo-ct2` 有同款可直接复制）。
5. 改 `scripts\py.cmd` 里的 Python 路径为本机 Python。
6. 自检：`scripts\py.cmd scripts\dover_score.py -v DOVER\demo\17734.mp4 --mobile` 应输出 fused ≈ 0.6042。
