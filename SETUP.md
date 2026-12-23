# SETUP.md — 视频门禁 TY 安装自检记录

> 安装/自检日期：**2026-12-22**（本机 Windows，完全访问模式）
> 唯一工作区：`D:\@kaifa\menjin\`（`hook-analyzer\`、`social-account-doctor\`、`DOVER\`、`scripts\`、`models\`、`inbox\`、`out\`、`tmp\`、`门禁规则.md`、`SETUP.md`）

## 0. 本机环境

| 项 | 值 |
|---|---|
| OS / Shell | Windows，PowerShell 7.6.4 |
| GPU | 无 NVIDIA CUDA（Intel 集显）→ 全部 CPU 推理 |
| CPU | 16 线程 |
| Python（装包用这个） | `C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe`（3.12.10） |
| 快捷入口 | `D:\@kaifa\menjin\scripts\py.cmd <参数>` = 用上面这个 Python312 执行 |
| 注意 | PATH 里的 `python` 是豆包沙箱自带的 3.13，**不是**装包的那个；跑脚本请用 `scripts\py.cmd` 或绝对路径 |
| ffmpeg / ffprobe | `C:\Users\20200\bin\ffmpeg.exe` / `ffprobe.exe`（已在 PATH） |
| 网络 | github.com、hf-mirror.com 可达；pip 走华为云镜像 |

## 1. hook-analyzer（bytedance/agentkit-samples，稀疏克隆）

- 路径：`D:\@kaifa\menjin\hook-analyzer\python\02-use-cases\video_breakdown_agent\`
- **commit**：`15b9d8aa2f7b49dfbf5f4473410f9f64c4f48648`（2026-12-22 08:05:41 +0000）
- sparse-checkout：`python/02-use-cases/video_breakdown_agent`（含 `.skills\hook-analyzer-skill`、`.skills\video-breakdown-skill`）
- 用到的官方文件：
  - `.skills\hook-analyzer-skill\scripts\analyze_hook_segments.py` —— 前三秒分镜提取，**只做数据提取不评分**，评分由宿主模型按 5 维权重做（见 `门禁规则.md` §1）
  - `.skills\hook-analyzer-skill\SKILL.md` / `.skills\video-breakdown-skill\SKILL.md` —— 输出 schema 与术语
- **video-breakdown 官方脚本评估**：`.skills\video-breakdown-skill\scripts\process_video.py` 只收 http(s) 视频 URL（先 httpx 下载到临时目录、跑完即删），输出字段是 `index/start/end/frame_paths`，与 hook-analyzer 期望的 `segment_index/start_time/end_time/duration/visual_content/speech_text/shot_type/camera_movement/function_tag/frame_urls` 不一致；仓库里的 `video_breakdown_agent` 整机还要外部模型与 TOS 上传。
  → **按方案走降级链路（不接外部服务/密钥）**：
  1. `scripts\prep_media.py`：ffmpeg 抽前 3 秒密集帧（fps=4, 宽 360）+ 全片帧 + 3x3 拼图 + 本地转写 + 0–3s 镜头切点
  2. 宿主模型亲眼看帧 + 读转写 → 写 `annotations.json`
  3. `scripts\build_breakdown.py`：合成 schema 对齐的 `breakdown.json`（有切点按切点切，无切点按 1 秒一段；每段 ≤3 帧）
  4. 官方 `analyze_hook_segments.py breakdown.json > hook_segments.json`
- **自检结果**：用 6 秒合成测试片（TTS 中文口播 + testsrc 画面）跑通 1→4：`前三秒提取完成: 3个分镜, 总时长3.0s, 关键帧9张`，`hook_segments.json` 输出 `segment_count=3, total_duration=3.0`，每段含 `visual_content/speech_text/shot_type/camera_movement/function_tag` 与 3 张 `frame_images`。✅

## 2. social-account-doctor

- 路径：`D:\@kaifa\menjin\social-account-doctor\`
- **commit**：`fbe7c19efc396e87296df4595710ee1463fb2c15`（2026-12-04 18:20:51 -0800）
- 依赖：`pip install -r requirements.txt` 成功（新增 openai 3.74.1 / pydantic 2.14.4 / fpdf2 2.9.0 / markdown-it-py 4.4.0 等；Pillow 13.0.0 已有）。Windows 不跑 `install_as_skill.sh`。
- `.env`（已建，且 `.gitignore` 已忽略 `.env`）就绪状态：

| 变量 | 状态 |
|---|---|
| `VIDEO_ANALYSIS_API_KEY` / `VIDEO_ANALYSIS_BASE_URL` / `VIDEO_ANALYSIS_MODEL_NAME` | **故意不配置**（按方案：不调外部视觉 API，看视频/看封面由宿主多模态模型做；`scripts\analyze_video.py`、`analyze_image.py`、`ocr_screenshot.py` 等外部视觉脚本**跳过不用**，报告注明「已用宿主模型替代」） |
| `TIKHUB_API_KEY` | 未配置（付费按次计费；要用先问老板）。平台数据源优先级：宿主浏览器/computer use → opencli → TikHub |
| `AUDIO_TRANSCRIPTION_API_KEY` | 未配置（用本地 faster-whisper 转写） |

- 已读并吸收的框架：`SKILL.md`（交付质量硬规则 H1–H8、三层闭环、数据源优先级、环境自检）、`references\diagnostic-mode.md`（三层诊断：漏斗自检 / 对标扫描 / 六维拆解、1.5 优化矩阵、六维拆解与跨样本公式综合）、`references\scoring-vocab.md`（封面 A–E、标题 1–10、骨架 A/B/C、开头钩子 1–7）、`references\platforms\{douyin,xiaohongshu}.md`（阈值表、T0/T1 速查）。
- 落到 `门禁规则.md` 的部分：封面/标题/开头/骨架四套词典 + 5 分制锚点 + P0/P1/P2 定级 + 4 平台口径表。账号级诊断（需要平台数据抓取）本次不做，留给有数据源时。

## 3. DOVER（画质技术质检）

- 路径：`D:\@kaifa\menjin\DOVER\`
- **commit**：`f1ddc96215bc7fbcf8f315c65d47905f339c3419`（2024-08-12 22:19:34 +0800）
- 安装方式：`requirements.txt` 里 `torch~=1.13` 与 `thop==0.0.31-2005241907` 在 Python 3.12 / Windows 上不可用，改为手动装等价依赖 + `pip install -e . --no-deps --no-build-isolation` → `dover 1.0.0` 可 `import dover`。
  - 已装：torch 2.16.0（CPU）、torchvision 0.29.2、timm 1.0.32、einops 0.8.2、opencv-python 5.1.0.95、decord 0.6.0、scikit-video 1.1.11、PyYAML 6.0.3、matplotlib 3.11.2、tqdm 4.70.1（numpy 2.5.4 / scipy 1.18.1 原有）
  - 未装（推理不需要）：onnx、wandb、thop —— pip 会提示 dover 的这几项依赖缺失，不影响运行
- **权重**：`D:\@kaifa\menjin\DOVER\pretrained_weights\`

| 文件 | 大小 (bytes) | SHA256 |
|---|---|---|
| `DOVER.pth`（v0.1.0，完整模型，正式判定用） | 239,729,097 | `f4a42c0bbc94c94dd7409e7f40887d44c5c30314d1d09e7edf03cc35813b4838` |
| `DOVER-Mobile.pth`（v0.5.0，CPU 快筛） | 42,794,791 | `81b487be2aa4b3dd6920afa2e92294ed8fdd46a306911f75ecc8e6938a670884` |

  - 首次运行会由 timm 拉 aesthetic 分支的 convnext_tiny 预训练权重，现已缓存在 `D:\cache_backup\torch\hub\checkpoints\convnext_tiny_1k_224_ema.pth`（114,414,741 bytes）→ 之后可离线跑。
  - `dover_predictions\val-*.pkl`（5 个参考库的分位分布）随仓库自带，已在位。
- **封装**：`scripts\dover_score.py -v <视频> [--mobile] [--out json]`（复用官方预处理/模型/`fuse_results` 公式；CPU；固定 `seed=0`；stdout 只输出一行 JSON）。官方 `evaluate_one_video.py` 也能跑，但需加 `-d cpu`，且未设随机种子。
- **自检结果（demo 视频 `DOVER\demo\17734.mp4`，CPU）**：

| 跑法 | 结果 | 耗时 |
|---|---|---|
| 官方 `evaluate_one_video.py -v demo\17734.mp4 -f -d cpu` 第 1 次 | fused **0.3962** | 99.9 s（含首次下 backbone 109MB） |
| 同上 第 2 次 | fused **0.4086**（未设种子，抽样有抖动） | 80.2 s |
| 官方不带 `-f`（分位输出） | 正常打印 5 个库的技术/美学分位（如 LSVQ_1080P：技术 59%、美学 10%） | ~80 s |
| 官方 `-o dover-mobile.yml -f -d cpu` | fused **0.6068** | 29.6 s（含首次下载） |
| **`scripts\dover_score.py`（完整模型，seed=0）跑 2 次** | **0.4212 / 0.4212**（完全一致）；LSVQ_Test 技术分位 70.2 / 美学分位 34.2 | 58–59 s |
| `scripts\dover_score.py --mobile` | 0.6042 | **5.6 s** |

  - 结论：完整模型 CPU ≈ 60 秒/条，结果可复现；Mobile ≈ 6 秒/条（只作快筛，**分位表不适用**，因为 Mobile 的 raw 分布与全量模型的 val-*.pkl 不匹配，实测技术分位会虚高到 100%）。

## 4. 本地语音转写（G2/G1 共用）

- 引擎：faster-whisper 1.2.1（Python312 已有）。
- 模型：**faster-whisper large-v3-turbo**，`D:\@kaifa\menjin\models\faster-whisper-large-v3-turbo\`（`model.bin` 1,617,884,929 bytes，来自 `deepdml/faster-whisper-large-v3-turbo-ct2`，经 hf-mirror 下载）。
- 封装：`scripts\asr_transcribe.py <视频|音频> --out transcript.json --srt transcript.srt [--language zh]`（ffmpeg 抽 16k 单声道 wav → wave 读 PCM → float32 喂模型；CPU int8；词级时间戳）。
  - 备注：faster-whisper 内置 `decode_audio` 依赖的 PyAV 接口与已装的 av 19.0.2 不兼容（`TypeError: open() got an unexpected keyword argument 'metadata_errors'`），所以脚本绕开它、直接把 numpy 数组喂给 `transcribe()`。
- **自检结果**：用 Windows TTS（Huihui）合成 9.4 秒中文测试句「你是不是也每天加班到深夜，头发一把一把掉？今天教你三个方法，七天见效。」→ 转写：「你是不是也每天加班到深夜头发一把一把掉今天教你三个方法七天见效」，`first_3s_text`=「你是不是也每天加班到深夜头」；6 秒测试片 `prep_media.py` 全流程 35.5 秒（含模型加载）。✅

## 5. 自检清单

| 项 | 状态 |
|---|---|
| hook-analyzer 稀疏克隆 + sparse-checkout | ✅ commit 15b9d8a |
| hook-analyzer `analyze_hook_segments.py` 跑通（降级 breakdown.json） | ✅ 3 分镜 / 3.0s / 9 张关键帧 |
| social-account-doctor 克隆 + requirements 安装 | ✅ commit fbe7c19 |
| social-account-doctor `.env`（只留可选注释项，`VIDEO_ANALYSIS_*` 不配） | ✅ |
| DOVER 克隆 + `pip install -e .` | ✅ commit f1ddc96（--no-deps） |
| DOVER 权重 `DOVER.pth` / `DOVER-Mobile.pth` | ✅ 239.7MB / 42.8MB，SHA256 已记 |
| DOVER demo 能出分（完整模型 & Mobile） | ✅ 0.4212（58s）/ 0.6042（5.6s） |
| 本地 Whisper 模型 + 转写脚本 | ✅ large-v3-turbo 1.62GB，中文测试句转写正确 |
| ffmpeg 抽帧 / 拼图 / 切点检测 | ✅（合成测试片：front3s 12 张、frames 6 张、sheet 1 张） |
| 门禁规则.md | ✅ v1.0（2026-12-22） |
| 宿主模型看帧能力 | ✅（已实际读拼图 jpg 确认多模态可见） |

## 6. 已知限制 / 注意

1. 没有 CUDA：DOVER 完整模型 ~60 秒/条；批量超过 5 条时先用 `--mobile` 快筛（6 秒），可疑项再用完整模型复核。
2. DOVER-Mobile 的 `datasets` 分位不可用（见 §3），报告里只写它的 fused（并标注「快筛值」）。
3. DOVER 阈值（0.70 / 0.55）是初版，跑完 5 条真实成片后要按分位数校准并写进 `门禁规则.md`（升版本）。
4. Whisper 首次加载约 15–20 秒；语种默认 zh，遇到英文/中英混合可传 `--language auto`。
5. `social-account-doctor\scripts\analyze_video.py / analyze_image.py / ocr_screenshot.py` 需要 `VIDEO_ANALYSIS_*`，本机不配、不跑；看片一律宿主模型。
6. 平台搜索/对标：本机未配 TikHub key；需要对标时先问老板（宿主浏览器 / 给链接 / 付费 key 三选一）。
7. 除 `D:\@kaifa\menjin` 外全部只读；临时文件只进 `tmp\`，报告只进 `out\<YYYYMMDD>_<片名>\`。

## 7. 工作区文件清单（2026-12-22 装完时）

```
D:\@kaifa\menjin\
├─ hook-analyzer\            # bytedance/agentkit-samples 稀疏克隆（15b9d8a）
│  └─ python\02-use-cases\video_breakdown_agent\.skills\...
├─ social-account-doctor\    # JuneYaooo/social-account-doctor（fbe7c19），含 .env（可选 key 全注释）
├─ DOVER\                    # QualityAssessment/DOVER（f1ddc96）+ pretrained_weights\{DOVER,DOVER-Mobile}.pth
├─ models\faster-whisper-large-v3-turbo\   # 本地 ASR 模型（1.62GB）
├─ scripts\
│  ├─ py.cmd                 # Python312 启动器
│  ├─ prep_media.py          # 抽帧 / 拼图 / 切点 / 转写 → manifest.json
│  ├─ asr_transcribe.py      # 本地 faster-whisper 转写（词级时间戳 + SRT）
│  ├─ build_breakdown.py     # 降级 breakdown.json（合并 annotations.json）
│  └─ dover_score.py         # DOVER 打分封装（JSON 输出，seed=0，CPU）
├─ inbox\                    # 待检素材
├─ out\                      # <YYYYMMDD>_<片名>\gate_report.md + gate_report.json
├─ tmp\                      # 抽帧/转写等临时文件
├─ 门禁规则.md                # v1.0（2026-12-22）
└─ SETUP.md
```