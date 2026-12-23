# SETUP_公司2.md — 视频门禁 公司2 部署与自检记录

> 部署/自检日期：**2026-12-23**
> 来源仓库：`https://github.com/DaBaoAgent/menjin`（main 分支，公开）
> 路径：`D:\@kaifa\menjin\`（与 TY 同路径）
> TY 原机安装记录见同目录 `SETUP.md`（那份是 TY 的环境；本文件只记公司2）

## 0. 本机环境（公司2）

| 项 | 值 |
|---|---|
| OS / Shell | Windows，PowerShell 5.1（Git 2.55.0 / GitHub CLI 已装但 token 过期，匿名拉公开仓库无影响） |
| GPU | NVIDIA GeForce RTX 3050 6GB（**未启用 CUDA**；DOVER 脚本默认 `--device cpu`，实测完整模型 11.3 秒/条，不需要 GPU） |
| Python | `C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe`（3.11.9） |
| 快捷入口 | `D:\@kaifa\menjin\scripts\py.cmd <参数>`（自动按本机路径选 Python，可用 `MENJIN_PY` 覆盖） |
| ffmpeg / ffprobe | `D:\@kaifa\tools\ffmpeg\bin\ffmpeg.exe` / `ffprobe.exe`（已在 PATH） |
| 磁盘 | D: 部署后剩余约 145 GB |

## 1. GitHub 部署过程（2026-12-23）

1. TY 本机 `D:\@kaifa\menjin` 初始化为 git 仓库并推到 `DaBaoAgent/menjin`（public）。
   - `.gitignore` 排除：`/models/`、`/tmp/`、`/inbox/`、`/DOVER/pretrained_weights/`、各上游克隆的 `.git/`、`social-account-doctor/.env`、`__pycache__`。
   - 入库内容 ≈ 76 MB（`门禁规则.md`、`SETUP.md`、`scripts/`、`out/`、`hook-analyzer/`、`social-account-doctor/`、`DOVER/` 源码 + `dover_predictions/`）。
   - 上游克隆的 `.git` 已移到 TY 的 `tmp/git_backup/`，统一由 menjin 仓库管理。
2. 公司2 从 GitHub 拉取 zip（`https://gh-proxy.com/https://github.com/DaBaoAgent/menjin/archive/refs/heads/main.zip`，公司2 直连 GitHub 仅 ~20 KB/s，gh-proxy 约 100–170 KB/s）→ 解压到 `D:\@kaifa\menjin\`（45,028,770 bytes 含首次补丁前版本；随后补齐 `DOVER\dover\models\`）。
3. `scripts\py.cmd` 已是通用版（TY/公司2 自动识别），无需手改。

## 2. 大件（不入库，公司2 本地已有）

| 项 | 公司2 位置 | 来源 / 校验 |
|---|---|---|
| faster-whisper large-v3-turbo | `D:\@kaifa\menjin\models\faster-whisper-large-v3-turbo\`（`model.bin` 1,617,884,929 bytes） | 复制自本机 `D:\@kaifa\tuangou\runtime\fw-models\large-v3-turbo-ct2`（与 TY `models\` 同款同大小：config.json 2263 / preprocessor_config.json 340 / tokenizer.json 2,710,337 / vocabulary.json 1,068,114） |
| DOVER 权重 | `D:\@kaifa\menjin\DOVER\pretrained_weights\DOVER.pth` 239,729,097 bytes、`DOVER-Mobile.pth` 42,794,791 bytes | 与 TY 逐字节一致（源 zip SHA256 `95d0b1ed…cb2f37` 已在公司2 校验通过）；GitHub Release 备用 |
| convnext_tiny 骨干 | `C:\Users\Administrator\.cache\torch\hub\checkpoints\convnext_tiny_1k_224_ema.pth`（114,414,741 bytes） | 来自 TY `D:\cache_backup\torch\hub\checkpoints\`，DOVER 首次加载已复用，可离线跑 |

## 3. Python 依赖（Python 3.11.9，pip 走华为云镜像 `repo.huaweicloud.com`）

- 新增：torch 2.16.0、torchvision 0.29.2、timm 1.0.32、einops 0.8.2、decord 0.6.0、scikit-video 1.1.11、matplotlib 3.11.2、faster-whisper 1.2.1
- 原有（满足）：numpy 2.4.6、scipy 1.17.1、scikit-image 0.26.0、PyYAML 6.0.3、opencv-python 5.1.0.95、av 18.1.0、ctranslate2 4.8.5、onnxruntime 1.31.1、pillow 13.0.0、tqdm 4.70.0
- DOVER：`pip install -e D:\@kaifa\menjin\DOVER --no-deps --no-build-isolation` → `dover 1.0.0`（未装 onnx / wandb / thop，推理不需要）
- 环境变量：`HF_HOME=D:\cache_backup\huggingface`、`HF_ENDPOINT=https://hf-mirror.com`、`HF_HUB_DISABLE_XET=1`（系统已有）；`TORCH_HOME` 未设 → 用默认用户缓存路径，convnext 已放对位置。

## 4. 自检结果（2026-12-23，公司2）

| 项 | 结果 | 耗时 |
|---|---|---|
| `dover_score.py -v DOVER\demo\17734.mp4 --mobile` | **fused 0.6042**（与 TY 一致） | 2.6 s |
| `dover_score.py -v DOVER\demo\17734.mp4`（完整模型，seed=0） | **fused 0.4212**，LSVQ_Test 技术分位 70.2 / 美学 34.2（与 TY 一致） | 11.3 s |
| `asr_transcribe.py` 抽 `DOVER\demo\e4dv6ZsFzHE_000243_000253.mp4`（10s，含音轨） | 正常转写 4 段英文，exit 0 | 10.8 s |
| `import dover` | OK（`D:\@kaifa\menjin\DOVER\dover\__init__.py`） | — |

备注：`DOVER\demo\17734.mp4` 无音轨，`asr_transcribe.py` 对它报 ffmpeg 无流退出属正常，换有音轨素材即可。

## 5. 已知限制 / 注意

1. 本机跑 DOVER 用 CPU 即可（完整模型 11.3 秒/条，比 TY 快得多）；`--device cuda` 未验证（需要 CUDA 版 torch，不要额外装）。
2. 两份 `SETUP.md` 的分工：`SETUP.md` = TY 原机记录；本文件 = 公司2 部署记录。
3. 公司2 直连 GitHub 约 20 KB/s；后续更新仓库建议用 gh-proxy 的 zip，或 TY 同步。
4. 除 `D:\@kaifa\menjin` 外只读（尤其不碰 `D:\@kaifa\AlanXu`、`D:\@kaifa\luhong` 等成片管线）；临时文件只进 `tmp\`，报告只进 `out\<YYYYMMDD>_<片名>\`。
