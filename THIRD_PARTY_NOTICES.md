# Third-Party Notices

`menjin` 自身的代码以 MIT 许可发布（见 `LICENSE`）。仓库内以下目录为第三方开源项目/组件的副本或引用，版权归原作者所有，按其各自许可证使用；本仓库未修改其核心逻辑，仅为随仓可用做了最小裁剪（见下）。

| 目录 | 上游 | 许可证 | 说明 |
|---|---|---|---|
| `DOVER/` | [QualityAssessment/DOVER](https://github.com/QualityAssessment/DOVER) | S-Lab License 1.0（见 `DOVER/LICENSE`、`DOVER/S-Lab-LICENSE`） | G3 画质打分源码。权重文件（`DOVER/pretrained_weights/*.pth`）不入库，通过 GitHub Release / 共享盘分发；参考库 `dover_predictions/val-*.pkl` 随仓提供以便离线算分位。**仓库快照未包含**：`dover_predictions/.ipynb_checkpoints/` 等编辑器残留，以及仅在其上游 README 中作为外链的两个伪标签 CSV（`kinetics_400_1.csv`、`yfcc_100m_1.csv`，约 37 MB），需要时请到上游仓库下载。 |
| `hook-analyzer/` | [bytedance/agentkit-samples](https://github.com/bytedance/agentkit-samples) 的稀疏克隆（`python/02-use-cases/video_breakdown_agent`） | Apache-2.0（见 `hook-analyzer/LICENSE`） | 仅使用其 `analyze_hook_segments.py` 做前 3 秒数据提取（只提数据不评分）；缺少脚本时 `menjin` 内置等价实现兜底。 |
| `social-account-doctor/` | social-account-doctor（commit `fbe7c19`） | MIT © 2026 JuneYaooo（见 `social-account-doctor/LICENSE`） | 仅作为 G2 体检框架与红线词词典参考；外部视觉脚本不运行，不需要配置 `.env` / `VIDEO_ANALYSIS_*`。 |

## 运行时依赖（不随仓分发）

- [FFmpeg](https://ffmpeg.org/)（`ffmpeg` / `ffprobe`）：LGPL/GPL，按发行版许可证使用。
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 与 Whisper large-v3-turbo 模型权重：本地转写用，模型权重放 `models/`，不入库。
- [PyYAML](https://pyyaml.org/)（MIT）、[NumPy](https://numpy.org/)（BSD-3-Clause）、[Pillow](https://python-pillow.org/)（HPND）。
- DOVER 运行时依赖：PyTorch、timm、einops、decord、torchvision 等，按其各自许可证使用。

## 规则来源

`门禁规则.md` 与 `config/rules.yaml` 为本项目自有内容（MIT）。