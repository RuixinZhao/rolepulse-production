"""Generate privacy-safe PDF/DOCX fixtures and gold profile annotations."""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
RESUME_DIR = ROOT / "tests" / "fixtures" / "resumes"
ANNOTATION_DIR = ROOT / "tests" / "fixtures" / "annotations"
ROLE_SKILLS = [
    ("AI Agent 工程师", ["Python", "RAG", "LangGraph", "Tool Calling"]),
    ("具身智能数据工程师", ["Python", "ROS2", "Pandas", "VLA"]),
    ("模型评测工程师", ["Python", "大模型评测", "Prompt 测试", "指标体系"]),
    ("云原生平台工程师", ["Go", "Docker", "Kubernetes", "CI/CD"]),
    ("数据治理工程师", ["SQL", "ETL", "数据质量评估", "元数据管理"]),
    ("多模态算法工程师", ["Python", "PyTorch", "OpenCV", "VLM"]),
]


def docx(path: Path, lines: list[str]) -> None:
    content = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{content}</w:body></w:document>'
    types = '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)


def pdf(path: Path, lines: list[str]) -> None:
    ascii_lines = [line.encode("ascii", errors="ignore").decode() or "Synthetic resume" for line in lines]
    stream = "BT /F1 11 Tf 50 780 Td " + " ".join(
        f"({line.replace('(', '[').replace(')', ']')}) Tj 0 -18 Td" for line in ascii_lines
    ) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(stream.encode())} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n{obj}\nendobj\n".encode())
    xref = len(content)
    content.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode())
    content.extend(f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(content)


def main() -> None:
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    ANNOTATION_DIR.mkdir(parents=True, exist_ok=True)
    for index in range(30):
        role, skills = ROLE_SKILLS[index % len(ROLE_SKILLS)]
        name = f"合成候选人{index + 1:02d}"
        lines = [name, role, "项目经历", f"负责使用 {' / '.join(skills)} 完成系统开发与测试。", "所有信息均为竞赛合成数据。"]
        path = RESUME_DIR / f"synthetic_{index + 1:02d}.{'docx' if index % 2 == 0 else 'pdf'}"
        (docx if index % 2 == 0 else pdf)(path, lines)
        if index < 12:
            annotation = {
                "fixture": path.name, "basic_info": {"name": name, "title": role},
                "skills": skills, "projects": [lines[3]], "privacy": "synthetic",
            }
            (ANNOTATION_DIR / f"synthetic_{index + 1:02d}.json").write_text(
                json.dumps(annotation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    print("Generated 30 synthetic resumes and 12 gold annotations.")


if __name__ == "__main__":
    main()
