"""Make a versioned 100-CV derivative, preserving IDs and scored field scope.

Content and labels come from canonical facts, never parser/model predictions.
The original 5000 documents are read-only and hash-checked again at the end.
"""
from __future__ import annotations
import copy
import csv
import hashlib
import itertools
import json
from pathlib import Path
import random
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "output/resume_benchmark_5000_v1"
OUT = ROOT / "output/resume_diversified_pilot_100_v2"
FONT = "PilotSimSun"
DESCRIPTIONS = [
    "{name}面向{context}提供支撑，处理{a}与{b}之间的数据衔接，并形成可追踪的处理记录。",
    "该项目将{context}中的重复操作整理为服务接口。实现范围包含{a}接入、{b}处理及异常结果核对。",
    "为解决{context}过程中的交接问题，建设{name}；使用{a}组织输入，以{b}完成核心处理。",
    "系统服务于{context}场景，主要覆盖资料接收、规则执行和结果反馈。关键技术为{a}和{b}。",
    "{name}围绕{context}的数据流展开，强调{a}侧的可追溯性以及{b}侧的异常恢复。",
    "本项目的交付对象是{context}使用人员。通过{a}与{b}连接现有流程，减少手工核对步骤。",
    "在{context}已有流程基础上，项目补充了{a}处理和{b}验证环节，输出供后续工作直接使用的结果。",
    "项目名称为{name}，应用于{context}。系统以{a}处理核心输入，并通过{b}完成结果校验。",
    "项目关注{context}的信息一致性：输入先经过{a}处理，再由{b}完成汇总和异常标记。",
    "{context}的业务人员需要及时检查执行结果。该项目借助{a}和{b}提供查询、定位及记录能力。",
    "{name}用于承接{context}相关请求，技术实现涉及{a}、{b}及其数据边界管理。",
    "建设该项目的目的是支持{context}过程中的协同处理，覆盖{a}接入和{b}结果回传。",
    "项目交付包含{a}处理模块、{b}校验模块和操作说明，部署后用于{context}的日常任务。",
    "本项目以{context}中的实际操作为起点，使用{a}组织执行步骤，通过{b}保存或核对中间结果。",
    "系统将{context}分成接入、执行和检查三个环节，其中{a}和{b}承担核心技术实现。",
    "{name}是一项服务于{context}的工程实践，围绕{a}和{b}完善处理链路与错误反馈。",
]
ORDERS = list(itertools.permutations(("education", "skills", "projects")))
TRAPS = ["Rust", "Scala", "COBOL", "Fortran", "Haskell", "Perl", "Swift", "Elixir", "Erlang", "Objective-C"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lines_for(model, index):
    rng = random.Random(20261112 + index)
    lines = []
    def add(kind, text, facts=()):
        lines.append({"kind": kind, "text": text, "facts": list(facts)})
    def f(module, record, field, value):
        return {"module": module, "record_id": record, "field": field, "value": value}
    basic = "基本信息"
    add("name", model["name"], [f(basic, basic, "姓名", model["name"])])
    target = ["应聘职位", "求职意向", "目标岗位", "意向岗位"][index % 4]
    add("contact", target + "：" + model["title"], [f(basic, basic, "应聘岗位", model["title"])])
    contacts = [("性别", model["gender"]), ("电话", model["phone"]), ("邮箱", model["email"])]
    if index % 2:
        contacts.reverse()
    for label, value in contacts:
        if value:
            add("contact", label + "：" + value, [f(basic, basic, {"电话": "手机号"}.get(label, label), value)])
    sections = {}
    section_lines = lines
    for section in ORDERS[index % len(ORDERS)]:
        lines = []
        if section == "education":
            add("section", ["教育经历", "教育背景", "学习经历"][index % 3])
            for j, e in enumerate(model["education"], 1):
                date = f"{e['start_date']} - {e['end_date']}"
                text = f"{date}  {e['school']}  {e['major']}  {e['degree']}"
                add("body", text, [f("教育经历", "教育"+str(j), field, e[key]) for key, field in
                    (("school","学校"),("major","专业"),("degree","学历"),("start_date","开始时间"),("end_date","结束时间"))])
        elif section == "skills":
            add("section", ["专业技能", "技能特长", "核心技能"][index % 3])
            positive = [s for s in model["skills"] if s["source_section"] == "专业技能"]
            cursor = 0
            while cursor < len(positive):
                batch = positive[cursor:cursor+rng.choice((1,2,3,4))]
                cursor += len(batch)
                prefix = ["熟悉", "掌握", "了解", "熟练使用", "技术技能：", "熟练掌握"][(index+cursor) % 6]
                suffix = ["。", "，能够用于日常开发。", "，能够完成相应实现和验证。", "。"][(index+cursor) % 4]
                add("skill", prefix+"、".join(s["surface"] for s in batch)+suffix,
                    [f("专业技能", "技能", "技能名称", s["surface"]) for s in batch])
        else:
            add("section", ["项目经历", "项目经验", "项目实践"][index % 3])
            for j, p in enumerate(model["projects"], 1):
                record = "项目"+str(j)
                title = f"项目名称：{p['name']}" if (index+j)%3 == 0 else f"{j}. {p['name']}"
                add("project", title, [f("项目经历", record, "项目名称", p["name"])])
                # Vary date notation without changing the facts. A date belongs
                # to this record only; undated records remain undated.
                notation = ("-", ".", "/")[(index+j)%3]
                dates = f"  {p['start_date'].replace('-',notation)} - {p['end_date'].replace('-',notation)}" if p["start_date"] else ""
                role_label = ["项目角色", "担任角色", "角色"][(index+j)%3]
                add("body", role_label+"："+p["role"]+dates, [f("项目经历",record,"项目角色",p["role"])]+[
                    f("项目经历",record,field,p[key].replace('-',notation)) for key,field in (("start_date","开始时间"),("end_date","结束时间")) if p[key]])
                tech_label = ["技术栈", "应用技术", "开发环境"][(index+j)%3]
                add("body", tech_label+"："+"、".join(p["technologies"]), [f("项目经历",record,"技术栈",t) for t in p["technologies"]])
                add("body", ["项目描述", "项目介绍"][(index+j)%2]+"："+p["description"], [f("项目经历",record,"项目描述",p["description"])])
                for k, responsibility in enumerate(p["responsibilities"],1):
                    add("body", f"主要工作 {k}："+responsibility)
                add("body", p["selection_context"])
            for s in model["skills"]:
                if s["source_section"] == "项目经历":
                    add("body", "本人在项目中使用"+s["surface"]+"完成专项验证。", [f("专业技能","技能","技能名称",s["surface"])])
        sections[section] = lines
    lines = section_lines
    for section in ORDERS[index % len(ORDERS)]:
        lines.extend(sections[section])
    add("section", "自我评价")
    for text in model["context_notes"]:
        add("body", text)
    add("section", "校园经历")
    add("body", model.get("practice_text", "参加技术交流并整理实践笔记。"))
    return lines


def render_pdf(path, lines, style):
    c = Canvas(str(path), pagesize=A4, pageCompression=1, invariant=1)
    width, height = A4
    left, right = [(42,42),(58,38),(45,60),(55,55),(38,38),(50,42),(42,65),(62,42)][style]
    base = [10,10.3,10.5,10,10.4,10.2,10.5,10][style]
    y = height-42
    page = 1
    def header():
        if style in (1,6):
            c.setFillColorRGB(.92,.94,.96)
            c.rect(0,0,20,height,fill=1,stroke=0)
        c.setFont(FONT,8)
        c.setFillColorRGB(.4,.4,.4)
        c.drawRightString(width-right,22,str(page))
    header()
    for item in lines:
        kind, text = item["kind"], item["text"]
        size = 20 if kind == "name" else 12 if kind == "section" else 11 if kind == "project" else base
        indent = 10 if kind == "body" and style in (2,5,7) else 0
        maxwidth = width-left-right-indent
        wrapped, part = [], ""
        for ch in text:
            if pdfmetrics.stringWidth(part+ch,FONT,size) > maxwidth:
                wrapped.append(part)
                part = ch
            else:
                part += ch
        wrapped.append(part)
        leading = size*1.45
        required = len(wrapped)*leading + (12 if kind in ("section","project") else 4)
        if y-required < 42:
            c.showPage();page += 1;y=height-42;header()
        if kind in ("section","project"):
            y -= 6
        if kind == "section" and style in (0,3,4):
            c.setStrokeColorRGB(.65,.68,.7)
            c.line(left,y+size+3,width-right,y+size+3)
        c.setFillColorRGB(.08,.08,.08)
        c.setFont(FONT,size)
        for part in wrapped:
            x = left+indent
            if kind == "name" and style in (2,3,6):
                x = (width-pdfmetrics.stringWidth(part,FONT,size))/2
            c.drawString(x,y,part);y-=leading
        y-=4
    c.save()
    return page


def render_docx(path, lines, style):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width,sec.page_height = Cm(21),Cm(29.7)
    sec.top_margin,sec.bottom_margin = Cm(1.5),Cm(1.4)
    sec.left_margin,sec.right_margin = Cm([1.5,2,1.6,1.8][style%4]),Cm([1.6,1.5,2,1.8][style%4])
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        st = doc.styles[name]
        st.font.name = "SimSun";st.font.color.rgb=RGBColor(0,0,0)
        st._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"宋体")
        for border in list(st.element.iter(qn("w:pBdr"))):
            border.getparent().remove(border)
    normal=doc.styles["Normal"]
    normal.font.size=Pt(10.5)
    normal.paragraph_format.line_spacing=1.15
    normal.paragraph_format.space_after=Pt(4)
    for item in lines:
        kind = item["kind"]
        p=doc.add_paragraph(style="Title" if kind=="name" else "Normal")
        r=p.add_run(item["text"])
        r.font.size=Pt(20 if kind=="name" else 12 if kind=="section" else 11 if kind=="project" else 10.5)
        r.bold=kind in ("name","section","project")
        if kind=="name" and style in (2,3,6):p.alignment=1
        p.paragraph_format.keep_with_next=kind in ("name","section","project")
        p.paragraph_format.widow_control=True
        if kind=="section":p.paragraph_format.space_before=Pt(8)
        if kind=="body" and style in (2,5,7):p.paragraph_format.left_indent=Cm(.3)
    doc.core_properties.author="";doc.core_properties.last_modified_by=""
    doc.save(path)


def build():
    if OUT.exists():raise ValueError("Pilot output exists; use a new version")
    for sub in ("resumes","canonical","gold","manifests","quality"):(OUT/sub).mkdir(parents=True,exist_ok=True)
    selected=json.loads((ROOT/"output/resume_fix_regression_100_20261112/sample_manifest.json").read_text(encoding="utf8"))
    originals={m["resume_id"]:m for m in map(json.loads,(SOURCE/"canonical/resumes.jsonl").read_text(encoding="utf8").splitlines())}
    old_gold={m["resume_id"]:m for m in map(json.loads,(SOURCE/"gold/annotations.jsonl").read_text(encoding="utf8").splitlines())}
    frozen={r["file"]:sha((SOURCE/r["file"]).read_bytes()) for r in selected}
    models=[];annotations=[];manifest=[];changes=[];csvrows=[]
    pdfmetrics.registerFont(TTFont(FONT,"C:/Windows/Fonts/simsun.ttc",subfontIndex=0))
    for index,row in enumerate(selected):
        model=copy.deepcopy(originals[row["resume_id"]])
        known={s["name"].lower() for s in model["skills"]}
        traps=[t for t in TRAPS if t.lower() not in known]
        traps=traps[index%len(traps):]+traps[:index%len(traps)]
        model["context_notes"]=[
            f"尚未学习{traps[0]}和{traps[1]}，当前能力清单不包含这两项。",
            f"团队分工补充：{traps[2]}由其他成员维护，本人未参与相关实现。",
            f"后续学习计划：准备了解{traps[3]}，目前尚未开展实践。",
        ]
        model["negative_skills"]=traps[:4]
        for j,p in enumerate(model["projects"]):
            a=p["technologies"][0] if p["technologies"] else "任务调度"
            b=p["technologies"][-1] if p["technologies"] else "日志核验"
            context=["请求受理","数据核验","交付跟踪","服务监控","资源分配","设备接入","业务反馈","资料检索","报表检查","任务协同"][(index+j*3)%10]
            p["description"]=DESCRIPTIONS[(index*3+j)%len(DESCRIPTIONS)].format(name=p["name"],context=context,a=a,b=b)
            p["responsibilities"]=[
                [f"负责{a}相关模块的输入校验，记录异常并补充重现步骤。",f"参与{a}接入测试，检查边界条件并整理测试记录。",f"完成{a}处理流程的接口联调，将失败案例整理为检查清单。",f"基于{a}完善关键路径，补充执行日志和可复核的测试结果。"][(index+j)%4],
                [f"对{b}输出逐项核对，发现差异后回查输入与处理记录。",f"整理{b}验证结果，说明未覆盖的场景并交接后续处理。",f"围绕{b}补充异常恢复流程，记录每一步的验证依据。",f"将{b}相关问题归档到项目记录，协助定位与复现。"][(index*2+j)%4],
            ]
            p["selection_context"]=f"方案比较记录：曾讨论{traps[j%4]}，该项未实施；实际技术以本项目列出的{('技术栈','应用技术','开发环境')[(index+j+1)%3]}为准。"
        lines=lines_for(model,index)
        text="\n".join(l["text"] for l in lines)
        facts=[];offset=0
        for lineno,line in enumerate(lines):
            for item in line["facts"]:
                value=str(item["value"])
                if value not in line["text"]:raise ValueError((row["resume_id"],item))
                start=offset+line["text"].index(value)
                facts.append({"resume_id":row["resume_id"],**item,"line_index":lineno,"char_start":start,"char_end":start+len(value)})
                csvrows.append([row["resume_id"],item["module"],item["record_id"],item["field"],value,"合成改写档案同步答案；非解析器预测"])
            offset+=len(line["text"])+1
        annotation={**old_gold[row["resume_id"]],"facts":facts,"text":text,"negative_skills":model["negative_skills"]}
        path=OUT/row["file"]
        style=index%8
        pages=render_pdf(path,lines,style) if row["format"]=="pdf" else None
        if row["format"]=="docx":render_docx(path,lines,style)
        manifest.append({**row,"sha256":sha(path.read_bytes()),"content_sha256":sha(text.encode()),"bytes":path.stat().st_size,"pages":pages,"layout":f"pilot_style_{style}","section_order":list(ORDERS[index%6]),"gold_fact_count":len(facts),"source_sha256":frozen[row["file"]]})
        model["pilot_style"]=style;models.append(model);annotations.append(annotation)
        changes.append({"resume_id":row["resume_id"],"original_file":str(SOURCE/row["file"]),"modified_file":row["file"],"changes":["section_order","skill_expression","project_description","personal_duties","negative_and_team_context","layout"],"facts_before":len(old_gold[row["resume_id"]]["facts"]),"facts_after":len(facts)})
    for relative,data in (("canonical/resumes.jsonl",models),("gold/annotations.jsonl",annotations),("manifests/resumes.jsonl",manifest)):
        (OUT/relative).write_text("".join(json.dumps(m,ensure_ascii=False)+"\n" for m in data),encoding="utf8")
    with (OUT/"gold/gold_facts.csv").open("w",encoding="utf-8-sig",newline="") as h:
        w=csv.writer(h);w.writerow(["简历编号","模块","记录编号","字段","人工标准答案","标注说明"]);w.writerows(csvrows)
    assert all(sha((SOURCE/p).read_bytes())==digest for p,digest in frozen.items())
    summary={"count":100,"source_dataset":str(SOURCE),"original_files_unchanged":True,"formats":{"pdf":74,"docx":26},"changed_resumes":100,"layouts":8,"section_orders":6,"description_families":16,"gold_fields_unchanged":True,"gold_fact_count":len(csvrows),"seed":20261112,"scope":"Targeted evidence and exact-extraction stress pilot; not a representative real-CV test"}
    (OUT/"change_manifest.json").write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding="utf8")
    (OUT/"dataset_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=="__main__":build()
