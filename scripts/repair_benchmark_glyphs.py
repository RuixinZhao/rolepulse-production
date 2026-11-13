"""Repair unsupported OCR radical variants in generated outputs and labels only."""
from pathlib import Path
import csv
import json
import sys
from generate_resume_benchmark_5000 import GLYPH_REPLACEMENTS,content_lines,render_pdf,render_docx,FONT,sha
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parents[1]
root=ROOT/'output/resume_benchmark_5000_v1'
pdfmetrics.registerFont(TTFont(FONT,'C:/Windows/Fonts/simsun.ttc',subfontIndex=0))

def transform(v):
    if isinstance(v,str):
        return v.translate(GLYPH_REPLACEMENTS)
    if isinstance(v,list):
        return [transform(x) for x in v]
    if isinstance(v,dict):
        return {k:transform(x) for k,x in v.items()}
    return v

models=[json.loads(l) for l in (root/'canonical/resumes.jsonl').open(encoding='utf8')]
annotations={a['resume_id']:a for a in [json.loads(l) for l in (root/'gold/annotations.jsonl').open(encoding='utf8')]}
manifest=[json.loads(l) for l in (root/'manifests/resumes.jsonl').open(encoding='utf8')]
by_id={m['resume_id']:m for m in manifest}
repaired=[]
for index,old in enumerate(models):
    new=transform(old)
    if new==old:
        continue
    rid=new['resume_id']
    models[index]=new
    lines=content_lines(new)
    text='\n'.join(l['text'] for l in lines)
    own=[]
    offset=0
    for lineno,line in enumerate(lines):
        facts=([line['fact']] if 'fact' in line else [])+line.get('facts',[])
        for fact in facts:
            start=offset+line['text'].index(fact['value'])
            own.append({'resume_id':rid,**fact,'line_index':lineno,'char_start':start,'char_end':start+len(fact['value'])})
        offset+=len(line['text'])+1
    annotations[rid]=transform(annotations[rid])
    annotations[rid].update(text=text,facts=own)
    m=by_id[rid]
    path=root/m['file']
    if path.suffix=='.pdf':
        m['pages']=render_pdf(path,lines,new['layout'])['pages']
    else:
        render_docx(path,lines,new['layout'])
    m.update(sha256=sha(path.read_bytes()),bytes=path.stat().st_size,content_sha256=sha(text.encode()),gold_fact_count=len(own))
    # Invalidate only this generated file's derived render, if it exists.
    cached=ROOT/'tmp/resume_5000_word_render'/f'{rid}.pdf'
    if cached.exists():
        assert cached.resolve().parent==(ROOT/'tmp/resume_5000_word_render').resolve()
        cached.unlink()
    repaired.append(rid)
for relative,values in [('canonical/resumes.jsonl',models),('gold/annotations.jsonl',list(annotations.values())),('manifests/resumes.jsonl',manifest)]:
    (root/relative).write_text(''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in values),encoding='utf8')
with (root/'gold/gold_facts.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f)
    writer.writerow(['简历编号','模块','记录编号','字段','人工标准答案','标注说明'])
    for a in annotations.values():
        for fact in a['facts']:
            writer.writerow([a['resume_id'],fact['module'],fact['record_id'],fact['field'],fact['value'],'合成档案同源标准答案；缺失字段不推断'])
summary_path=root/'dataset_summary.json'
summary=json.loads(summary_path.read_text(encoding='utf8'))
summary.update(manifest_sha256=sha((root/'manifests/resumes.jsonl').read_bytes()),gold_csv_sha256=sha((root/'gold/gold_facts.csv').read_bytes()))
summary_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
(root/'quality/glyph_repairs.json').write_text(json.dumps({'repaired_resumes':repaired,'count':len(repaired),'policy':'OCR radicals normalized in generated content and same-source gold; original inputs unchanged'},ensure_ascii=False,indent=2),encoding='utf8')
print('Repaired',len(repaired),'resumes')
