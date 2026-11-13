"""Bind optional reading topics to actual source-document titles, not fallbacks."""
from pathlib import Path
import json
from generate_resume_benchmark_5000 import load_sources,cleaned,content_lines,render_pdf,render_docx,FONT,sha
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parents[1]
root=ROOT/'output/resume_benchmark_5000_v1'
pdfmetrics.registerFont(TTFont(FONT,'C:/Windows/Fonts/simsun.ttc',subfontIndex=0))
fresh,_,_=load_sources()
external={u['unit_id']:u for u in fresh if u['source_kind'].startswith('external')}
models=[json.loads(l) for l in (root/'canonical/resumes.jsonl').open(encoding='utf8')]
annotations={a['resume_id']:a for a in [json.loads(l) for l in (root/'gold/annotations.jsonl').open(encoding='utf8')]}
manifest=[json.loads(l) for l in (root/'manifests/resumes.jsonl').open(encoding='utf8')]
by_id={m['resume_id']:m for m in manifest}
changed=[]
for model in models:
    matching=[external[k] for k in model['auxiliary_sources'] if k in external]
    if not matching:
        continue
    source=matching[0]
    topic=cleaned(source['duties'][0],55) if source['duties'] else '工程实践'
    model['practice_text']='阅读“'+topic+'”相关资料，整理学习笔记与后续验证计划。'
    model['external_context_topic']=source['duties'][0] if source['duties'] else ''
    lines=content_lines(model)
    text='\n'.join(l['text'] for l in lines)
    a=annotations[model['resume_id']]
    if a['text']==text:
        continue
    # Optional reading appears after every scored field. Guard this assumption.
    for fact in a['facts']:
        assert text[fact['char_start']:fact['char_end']]==fact['value']
    a['text']=text
    m=by_id[model['resume_id']]
    path=root/m['file']
    if m['format']=='pdf':
        m['pages']=render_pdf(path,lines,model['layout'])['pages']
    else:
        render_docx(path,lines,model['layout'])
    m.update(sha256=sha(path.read_bytes()),bytes=path.stat().st_size,content_sha256=sha(text.encode()))
    cached=ROOT/'tmp/resume_5000_word_render'/f"{model['resume_id']}.pdf"
    if cached.exists():
        assert cached.resolve().parent==(ROOT/'tmp/resume_5000_word_render').resolve()
        cached.unlink()
    changed.append(model['resume_id'])
for relative,values in [('canonical/resumes.jsonl',models),('gold/annotations.jsonl',list(annotations.values())),('manifests/resumes.jsonl',manifest)]:
    (root/relative).write_text(''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in values),encoding='utf8')
source_path=root/'sources/source_units.jsonl'
sources=[json.loads(l) for l in source_path.open(encoding='utf8')]
for i,s in enumerate(sources):
    if s['unit_id'] in external:
        sources[i]={**external[s['unit_id']],'usage_count':s['usage_count']}
source_path.write_text(''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in sources),encoding='utf8')
summary_path=root/'dataset_summary.json'
summary=json.loads(summary_path.read_text(encoding='utf8'))
summary['manifest_sha256']=sha((root/'manifests/resumes.jsonl').read_bytes())
summary_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
(root/'quality/external_context_refresh.json').write_text(json.dumps({'changed_resumes':len(changed),'external_source_units':len(external),'distinct_topics':len({str(u['duties']) for u in external.values()}),'policy':'Uses actual source job_title or raw text after cleaning; no personal or job claim inferred from forum content'},ensure_ascii=False,indent=2),encoding='utf8')
print('Refreshed contexts:',len(changed))
