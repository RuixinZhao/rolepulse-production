# Resume Extraction Accuracy Evaluation Pack

本目录用于评估简历解析系统的信息提取效果，并支持重复运行和结果复核。

## 当前数据集

- 100 份隐私安全、无真实个人信息的简历；
- 12 类岗位：C++ / Java / Go / Python 后端、算法、数据开发、前端、测试开发、嵌入式、DevOps/SRE、Android、数据分析；
- 文件格式：45 份可搜索 PDF、10 份扫描式 PDF、30 份 DOCX、15 份旧版 DOC；
- 每份包含 1-2 条教育经历、6-9 项专业技能、3 个项目经历，以及开源/校园经历和荣誉信息；
- `gold/简历人工标准答案.xlsx` 由与简历同源的结构化数据生成；`manifests/resume_manifest.jsonl` 记录岗位、格式、版式和难度标签。

重新生成数据集：

```powershell
python .\backend\scripts\generate_diverse_resume_dataset.py
```

旧版 DOC 由 LibreOffice 转换生成；运行后端解析 DOC 时也需要保留 LibreOffice。

## 目录

- `resumes/`：待评测的 PDF、DOCX 简历。
- `gold/`：人工标准答案。
- `templates/简历人工标准答案模板.xlsx`：人工标注模板。
- `results/`：评测输出。
- `run_resume_evaluation.py`：自动上传、解析、比对和统计。

## 标注模板怎么填

模板包含两个工作表：

- `填写说明`：填写规则和注意事项；
- `标准答案`：逐行填写人工确认的正确结果。

`标准答案`必须保留以下 6 列：

| 列名 | 填写要求 |
|---|---|
| 简历编号 | 与文件名一致，例如 `resume_001` |
| 模块 | 基本信息、教育经历、项目经历、专业技能等 |
| 记录编号 | 同一段经历使用同一编号，如 `教育1`、`项目1`；评分会校验字段是否归属同一记录 |
| 字段 | 使用模板已有字段名称 |
| 人工标准答案 | 根据简历原文填写；没有内容就留空 |
| 标注说明 | 可选，记录歧义或特殊情况 |

每行只填写一个字段值。不要把多项内容混在一个单元格中；技能和项目技术栈应分别占行。项目描述仅填写“项目描述/项目介绍”原文，不混入主要工作或项目成果。空白答案不参与评分。

## 指标定义

设 `TP` 为正确提取数，`FP` 为错误或多提数，`FN` 为漏提数。

```text
Precision = TP / (TP + FP)
Recall    = TP / (TP + FN)
F1        = 2 × Precision × Recall / (Precision + Recall)
综合提取准确率 = TP / (人工标注总数 + FP)
```

正式汇报时应同时查看 Precision、Recall 和 F1。

## 运行评测

先启动后端服务，再在本目录执行：

```powershell
python .\run_resume_evaluation.py `
  --resume-dir .\resumes `
  --gold .\gold\简历人工标准答案.xlsx `
  --account your-test-account@example.com `
  --password your-password `
  --repeat 3
```

`--repeat` 用于重复运行验证稳定性；排查问题时可增加 `--keep-resumes`。

## 结果

结果生成在 `results/时间戳/`，包括准确率明细 CSV、汇总 JSON 和测试报告 Markdown。重点关注总体指标、漏提数、误提数和多轮一致性。

## 当前范围与注意事项

当前主要评测基本信息、教育经历、项目经历和专业技能；未接入自动提取的字段标记为“未评测”。测试账号、密码和真实简历不得提交到 Git。脚本默认在评测后删除后端中的测试简历和画像。
