"""Freeze metadata and create the directly usable benchmark archive."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]
root=ROOT/'output/resume_benchmark_5000_v1'
tools=root/'tools'
tools.mkdir(exist_ok=True)
scorer=(ROOT/'scripts/score_resume_benchmark.py').read_text(encoding='utf8')
scorer=scorer.replace('from app.services.evaluation_ops.resume_extraction_evaluator import','from resume_extraction_evaluator import')
scorer=scorer.replace("default='output/resume_benchmark_5000_v1'","default='.'")
(tools/'score_saved_predictions.py').write_text(scorer,encoding='utf8')
shutil.copyfile(ROOT/'backend/app/services/evaluation_ops/resume_extraction_evaluator.py',tools/'resume_extraction_evaluator.py')
summary=json.loads((root/'dataset_summary.json').read_text(encoding='utf8'))
validation=json.loads((root/'quality/validation.json').read_text(encoding='utf8'))
if validation['status']!='passed' or validation['word_rendered_checked']!=1500:
    raise ValueError('All document and Word render checks must pass before packaging')
font=json.loads((root/'quality/font_coverage.json').read_text(encoding='utf8'))
if font['status']!='passed':
    raise ValueError('Font glyph coverage must pass')
sources=[json.loads(l) for l in (root/'sources/source_units.jsonl').open(encoding='utf8')]
models=[json.loads(l) for l in (root/'canonical/resumes.jsonl').open(encoding='utf8')]
normalize=lambda s:''.join(s.split()).casefold()
available_skills={normalize(s) for u in sources for s in u['skills']}
used_skills={normalize(s['name']) for m in models for s in m['skills']}
coverage={'usable_source_units':len(sources),'referenced_source_units':sum(u['usage_count']>0 for u in sources),'source_categories':dict(Counter(u['source_kind'] for u in sources)),'distinct_source_skill_names':len(available_skills),'distinct_source_skill_names_present_in_cv':len(available_skills&used_skills),'distinct_generated_skill_names':len(used_skills),'meaning':'Source-unit coverage means a source contributes or is referenced; it does not mean every raw field, requirement or duplicate record is copied. Learning blueprints/relations and redundant snapshots are background/reference data, not candidate facts.'}
(root/'sources/coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf8')
checks=[]
for path in sorted(root.rglob('*')):
    if path.is_file() and path.name!='checksums.sha256' and '__pycache__' not in path.parts:
        checks.append(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(root).as_posix())
(root/'checksums.sha256').write_text('\n'.join(checks)+'\n',encoding='utf8')
archive=ROOT/'output/resume_benchmark_5000_v1.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
    for path in sorted(root.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts:
            z.write(path,root.name+'/'+path.relative_to(root).as_posix())
with zipfile.ZipFile(archive) as z:
    bad=z.testzip()
    if bad:
        raise ValueError('Archive CRC failure: '+bad)
    resume_entries=[n for n in z.namelist() if '/resumes/' in n and n.endswith(('.pdf','.docx'))]
    if len(resume_entries)!=5000:
        raise ValueError('Wrong number of resumes in archive')
archive_sha=hashlib.sha256(archive.read_bytes()).hexdigest()
archive.with_suffix('.zip.sha256').write_text(archive_sha+'  '+archive.name+'\n',encoding='utf8')
print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'sha256':archive_sha,'resumes':5000,'gold_facts':summary['gold_facts'],'coverage':coverage},ensure_ascii=False,indent=2))
