# Contributing

感谢改进 `menjin`。它是「让每条短视频在发布前过一遍可复现的质检」的小工具，改动请尽量遵循下面几条。

## 开发环境

```bash
git clone https://github.com/DaBaoAgent/menjin.git
cd menjin
python -m pip install pyyaml numpy pillow     # 跑测试只需这三个
python -m unittest discover -s tests -v       # 64 个用例，约 1 秒
python -m menjin rules --verify               # 规则镜像与门禁规则.md 一致
```

重依赖（torch / DOVER / faster-whisper / ffmpeg）只有真正跑 `probe` / `dover` / 转写时才需要，见 README「部署」。`menjin doctor --json` 会列出缺什么、怎么装。

## 改规则（阈值 / 口径）

`门禁规则.md` 是唯一来源，`config/rules.yaml` 是它的机器可读镜像，代码里不写死阈值。

1. 先改 `门禁规则.md`：版本号 +1、写生效日期与原因、文末「变更记录」追加一行。
2. 同步 `config/rules.yaml`（以及需要时的 `projects.yaml`）。
3. 跑 `python -m menjin rules --verify` 与 `python -m unittest discover -s tests`，必须全绿。
4. `CHANGELOG.md` 记一笔。

## 新增项目送检

只改 `projects.yaml`，不改代码：

```yaml
  xiangge:
    name: 翔哥系列
    aliases: [xiangge, 翔哥]
    category: dover              # 或 motion_graphics（§3.4 排版动效硬指标）
    language: zh                 # en / zh / es / auto
    platforms: [douyin, tiktok]  # 键名见 config/rules.yaml
    naming: "{date}_xiangge_{slug}"
    script:
      words_per_sec: 4.2
```

然后 `menjin projects` 能看到、`menjin run <视频> --project xiangge --slug <片名>` 能跑通即可。

## 代码约定

- Python ≥ 3.9；`menjin/` 包只允许对 PyYAML 的硬依赖，torch / Pillow / numpy / faster-whisper 一律延迟导入（在函数体内 import），保证轻量命令和 CI 不装重依赖也能跑。
- 路径一律通过 `menjin/paths.py` 解析，禁止写死盘符；缓存写 `tmp/.cache/`，临时文件写 `tmp/`，报告写 `out/`。
- CLI 约定：stdout 只输出一行 JSON（`ensure_ascii=False`），stderr 留给日志；退出码 `0`=通过/告警、`2`=BLOCK、`3`=未测/INCOMPLETE、`1`=运行错误；判定类子命令支持 `--no-fail`。
- 旧脚本 `scripts/*.py` 只做兼容薄封装，新能力加到 `menjin/` 包并由 `menjin.cli` 暴露。
- `.cmd` 批处理只写 ASCII + CRLF；换行统一 LF（`.gitattributes` 已约束）。
- 改动判定逻辑必须带 `tests/` 用例；新增规则阈值必须进 `verify_doc()` 校验。

## 提交

- 一个 PR 只做一件事；提交信息用中文或英文皆可，建议 `feat:` / `fix:` / `docs:` / `refactor:` / `test:` 前缀。
- 不提交任何密钥、`.env`、模型权重（`*.pth`）、`.pkl` 参考库之外的二进制大文件与 `tmp/`、`inbox/`、`models/`。
- 不直接 force-push `main`。