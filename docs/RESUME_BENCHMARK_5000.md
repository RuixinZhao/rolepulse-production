# 5000 份简历提取测试集

数据入口：`output/resume_benchmark_5000_v1/`。该目录被现有 `.gitignore` 排除，避免将约数百 MB 的生成文件混入代码提交；交付压缩包保存在同级目录。

数据含 3500 PDF、1500 DOCX，逐字段标准答案、结构化档案、来源索引和质量报告。风格与原 140 份中文测试简历保持一致。详见数据目录的 `README.md`。

## 生成与检查

使用 Codex 工作区依赖加载器返回的 Python 运行：

```powershell
python scripts/generate_resume_benchmark_5000.py --output output/resume_benchmark_5000_v1 --count 5000
python scripts/validate_resume_benchmark.py --dataset output/resume_benchmark_5000_v1
python -m unittest discover -s scripts -p test_resume_benchmark.py
```

生成器依赖 `reportlab`、`python-docx`，并复用既有 `backend/scripts/generate_diverse_resume_dataset.py` 中的岗位项目主题。验证器额外依赖 `pypdfium2`。当前字体为 Windows `simsun.ttc`。目标目录非空时拒绝覆盖。

Windows 后台渲染全部 DOCX：

```powershell
./scripts/render_resume_docx.ps1 -InputDirectory output/resume_benchmark_5000_v1/resumes -OutputDirectory tmp/resume_5000_word_render
python scripts/validate_resume_benchmark.py --dataset output/resume_benchmark_5000_v1 --word-render-dir tmp/resume_5000_word_render
```

渲染脚本使用本机 Word，隐藏窗口、只读打开、不加入最近文件，不保存或修改源 DOCX；已存在的派生 PDF 会跳过。需要 Windows Word COM 可用。

生成器已移除默认 Title 样式的蓝色边框，并将采集材料中的特殊偏旁字符规范化为普通汉字。首次批量生成期间的修正由 `finalize_resume_benchmark.py`、`repair_benchmark_glyphs.py` 和 `refresh_benchmark_external_contexts.py` 记录；这些脚本仅处理此次独立生成目录，不修改原始采集数据。

## 评价边界

新评分器 `scripts/score_resume_benchmark.py` 接收保存的 API 画像 JSONL，不上传数据、不调用模型。它在固定字段范围内计算多提取，因此缺失联系方式和无日期项目的猜测会被扣分；同时支持附带的技能别名映射。

合成答案不是人工审核的真实简历金标准；素材数量不是独立招聘数量。分组隔离岗位名称与稳定岗位 ID，但共享模板和辅助素材，不能据此声明完全无泄漏或真实世界准确率。不得使用已有真实用户简历、认证信息或会话数据来扩充此数据集。

## 当前方案与 DeepSeek 的全量对照

### 100 份修复回归（不调用模型）

```powershell
backend/.venv/Scripts/python.exe scripts/run_resume_fix_regression.py --count 100 --output output/resume_fix_regression_100_20261112
```

固定种子从开发集抽样，保留原始样本清单，与上一轮相同 ID 的预测配对。
修复后只运行规则，DeepSeek 复用历史结果；分别报告包含历史 API 失败的全样本指标
和历史成功样本的配对指标。由于样本来自开发集，且没有重新测试 LLM 版式整理，
结果只能解释为规则修复回归，不能视为新的独立泛化实验。

本次 100 份回归：总体 F1 48.09% → 98.56%，项目 F1 0% → 98.47%，
技能 F1 65.11% → 97.29%。同批 81 份历史成功样本上，修复后总体/技能 F1
为 98.36%/97.31%，DeepSeek 为 98.23%/99.43%。详细结果、预测与剩余错误
保存在 `output/resume_fix_regression_100_20261112/`。

### 全量对照命令

后端本地 `.env` 配置独立简历模型与开启版式整理后，可执行：

```powershell
backend/.venv/Scripts/python.exe scripts/run_resume_comparison_5000.py --output output/resume_comparison_5000_20261112 --workers 24
backend/.venv/Scripts/python.exe scripts/report_resume_comparison_5000.py --experiment output/resume_comparison_5000_20261112
```

推理阶段不读取标准答案，逐份检查输入哈希；两组共用同一份原生提取文本。
当前方案调用生产版式触发器、行号守卫、字段规则、证据分析与锚定函数；
直接提取组使用固定 JSON 提示词，包含项目描述，禁止推测缺失字段。
技能目录在推理前从 `backend/storage/demo.db` 只读冻结为快照，报告披露其数量与来源，
不写入应用数据库。实验目录保存配置、提示词、目录快照、逐份预测与 API 使用量；
同参数重跑会跳过已留存结果，不覆盖失败样本或选择性重试。

评分保留全部失败文件，使用固定字段范围与现有 v1 顺序对齐口径，分别报告
全量及 dev/validation/blind_test、格式、版式和干扰条件的结果。新增逐简历
macro-F1、按整份简历 bootstrap 1000 次的 95% CI 及配对差值 CI。
证据关联 F1 因缺少冻结的关联金标准继续标为未测。
详细错提与漏提写入两组 CSV，可按字段和原文复核。

评分验证：

```powershell
backend/.venv/Scripts/python.exe -m unittest discover -s scripts -p test_resume_comparison.py
backend/.venv/Scripts/python.exe -m unittest discover -s scripts -p test_resume_benchmark.py
```

## 100 份多样化试验版（2026-11-12）

`scripts/diversify_resume_pilot_100.py` 沿用修复回归同一批 100 个开发集 ID，
在 `output/resume_diversified_pilot_100_v2/` 生成独立派生版本（74 PDF、26 DOCX）。
原 5000 份文件不覆盖，剩余 4900 份未修改。增加 6 种章节顺序、8 组排版参数、
16 类项目描述句式，以及明确否定、团队归属和未来学习干扰；仍为单栏合成简历。
既有计分字段及 4726 项答案数量不变，改写项目描述的答案同步更新。

两组重新提取全部 100 份成功。当前方案总体/技能 micro-F1 为 98.09%/98.69%，
DeepSeek 为 99.75%/99.64%；当前方案项目 F1 97.14%，DeepSeek 99.98%。
当前方案本轮版式 LLM 条件触发 0 次，实际执行规则；不存在当前方案质量领先的结果。
这是定向合成开发集试验，不能作为独立盲测或真实简历准确率。

评分指标保持原有口径；报告脚本支持输入清单的实际数量和实际数据划分。
完整结果、错误示例、质量检查和局限见派生目录的 `report.md`。
