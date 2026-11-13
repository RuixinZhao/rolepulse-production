"""Independently validate documents, frozen labels, source coverage and splits."""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import zipfile

from docx import Document
import pypdfium2 as pdfium

ROOT=Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def norm(text):
    return re.sub(r'\s+','',text).casefold()


def read_jsonl(path):
    with path.open(encoding='utf8') as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--dataset',default='output/resume_benchmark_5000_v1')
    parser.add_argument('--word-render-dir')
    args=parser.parse_args()
    root=(ROOT/args.dataset).resolve()
    manifests=list(read_jsonl(root/'manifests/resumes.jsonl'))
    gold={a['resume_id']:a for a in read_jsonl(root/'gold/annotations.jsonl')}
    canonical={a['resume_id']:a for a in read_jsonl(root/'canonical/resumes.jsonl')}
    summary=json.loads((root/'dataset_summary.json').read_text(encoding='utf8'))
    errors=[]
    warnings=[]
    pages=Counter()
    fingerprints=Counter()
    source_groups=defaultdict(set)
    source_units=defaultdict(set)
    extraction_chars=0
    duplicate_fact_count=0
    rendered_word_count=0
    checked=0
    for m in manifests:
        rid=m['resume_id']
        path=root/m['file']
        if sha(path.read_bytes())!=m['sha256']:
            errors.append({'id':rid,'code':'file_hash_mismatch'})
        fingerprints[m['content_sha256']]+=1
        source_groups[m['source_group']].add(m['split'])
        source_units[m['primary_source_unit']].add(m['split'])
        a=gold[rid]
        if sha(a['text'].encode())!=m['content_sha256']:
            errors.append({'id':rid,'code':'canonical_text_hash_mismatch'})
        if m['format']=='docx':
            with zipfile.ZipFile(path) as z:
                if z.testzip():
                    errors.append({'id':rid,'code':'docx_zip_crc_error'})
            doc=Document(path)
            text='\n'.join(p.text for p in doc.paragraphs)
            # The generated files contain only explicit paragraph content.
            if any(t for t in doc.tables):
                errors.append({'id':rid,'code':'unexpected_unscored_table'})
        else:
            text,pp=read_pdf(path,errors,rid)
            pages['pdf_'+str(pp)]+=1
        if args.word_render_dir and m['format']=='docx':
            rendered=Path(args.word_render_dir)/f'{rid}.pdf'
            if rendered.exists():
                rendered_text,pp=read_pdf(rendered,errors,rid)
                pages['docx_'+str(pp)]+=1
                rendered_word_count+=1
                if norm(rendered_text)!=norm(text):
                    # Word may normalize some OOXML punctuation. Field-by-field
                    # verification below remains authoritative for label loss.
                    missing=sum(norm(str(f['value'])) not in norm(rendered_text) for f in a['facts'])
                    if missing:
                        errors.append({'id':rid,'code':'word_render_lost_gold','facts':missing})
            else:
                errors.append({'id':rid,'code':'word_render_missing'})
        normalized=norm(text)
        extraction_chars+=len(text)
        if not text.strip():
            errors.append({'id':rid,'code':'empty_document'})
        fact_keys=Counter()
        for f in a['facts']:
            if a['text'][f['char_start']:f['char_end']]!=f['value']:
                errors.append({'id':rid,'code':'span_mismatch','field':f['field']})
            if norm(str(f['value'])) not in normalized:
                errors.append({'id':rid,'code':'gold_not_in_file','field':f['field']})
            fact_keys[(f['module'],f['record_id'],f['field'],norm(str(f['value'])))]+=1
        duplicates=sum(n-1 for n in fact_keys.values())
        duplicate_fact_count+=duplicates
        if duplicates:
            warnings.append({'id':rid,'code':'duplicate_normalized_facts','count':duplicates})
        model=canonical[rid]
        for p in model['projects']:
            if bool(p['start_date'])!=bool(p['end_date']) or (p['start_date'] and (p['start_date']>p['end_date'] or p['end_date']>'2026-11')):
                errors.append({'id':rid,'code':'invalid_project_dates'})
        for absent in a['expected_absent']:
            if any(f['module']==absent['module'] and f['record_id']==absent['record_id'] and f['field']==absent['field'] for f in a['facts']):
                errors.append({'id':rid,'code':'absent_positive_conflict'})
        if set(norm(x) for x in a['negative_skills']) & {norm(s['name']) for s in model['skills']}:
            errors.append({'id':rid,'code':'negative_positive_skill_conflict'})
        if any('@' in s['name'] or re.search(r'(?<!\d)1[3-9]\d{9}(?!\d)',s['name']) for s in model['skills']):
            errors.append({'id':rid,'code':'contact_in_skill'})
        checked+=1
        if checked%250==0:
            print(f'Validated {checked}/{len(manifests)}',flush=True)
    for group,splits in source_groups.items():
        if len(splits)>1:
            errors.append({'code':'source_group_cross_split','group':group})
    for unit,splits in source_units.items():
        if len(splits)>1:
            errors.append({'code':'primary_unit_cross_split','unit':unit})
    if len(manifests)!=summary['count'] or len(gold)!=len(manifests) or len(canonical)!=len(manifests):
        errors.append({'code':'count_mismatch'})
    if len(list((root/'resumes').iterdir()))!=len(manifests):
        errors.append({'code':'extra_or_missing_resume_files'})
    if max(fingerprints.values())>1:
        errors.append({'code':'duplicate_resume_text'})
    if sha((root/'gold/gold_facts.csv').read_bytes())!=summary['gold_csv_sha256']:
        errors.append({'code':'gold_csv_hash_mismatch'})
    with (root/'gold/gold_facts.csv').open(encoding='utf-8-sig',newline='') as f:
        csv_count=sum(1 for _ in csv.DictReader(f))
    if csv_count!=sum(len(a['facts']) for a in gold.values()):
        errors.append({'code':'gold_csv_json_count_mismatch'})
    preparation=json.loads((root/'sources/preparation.json').read_text(encoding='utf8'))
    changed=[]
    for item in preparation['inputs']:
        if sha((ROOT/item['path']).read_bytes())!=item['sha256']:
            changed.append(item['path'])
    if changed:
        errors.append({'code':'original_sources_modified','paths':changed})
    report={'status':'passed' if not errors else 'failed','checked_documents':checked,'gold_facts_checked':sum(len(a['facts']) for a in gold.values()),'document_characters':extraction_chars,'file_hashes_checked':checked,'unique_content_hashes':len(fingerprints),'split_source_groups':len(source_groups),'primary_unit_cross_split':sum(len(s)>1 for s in source_units.values()),'source_group_cross_split':sum(len(s)>1 for s in source_groups.values()),'original_inputs_unchanged':not changed,'page_counts':dict(pages),'word_rendered_checked':rendered_word_count,'duplicate_normalized_facts':duplicate_fact_count,'errors':errors,'warnings':warnings,'visual_review':'Automated document and render checks; representative page images manually inspected. Not a manual review of every page.','not_tested':['5000-resume parser accuracy','Real resume external validity','OCR-only scans','Legacy DOC']}
    (root/'quality/validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('warnings','errors')},ensure_ascii=False,indent=2),flush=True)
    print('Error codes:',dict(Counter(e['code'] for e in errors)),flush=True)
    raise SystemExit(1 if errors else 0)


def read_pdf(path,errors,rid):
    doc=pdfium.PdfDocument(path)
    texts=[]
    try:
        for index in range(len(doc)):
            page=doc[index]
            textpage=page.get_textpage()
            text=textpage.get_text_range()
            texts.append(text)
            width,height=page.get_size()
            # Line/word bounding boxes, as interpreted by an independent reader.
            for ri in range(textpage.count_rects()):
                x0,y0,x1,y1=textpage.get_rect(ri)
                if x0 < -1 or y0 < -1 or x1 > width+1 or y1 > height+1:
                    errors.append({'id':rid,'code':'pdf_text_outside_page','page':index})
                    break
            if '\ufffd' in text or '\x00' in text:
                errors.append({'id':rid,'code':'invalid_extracted_glyph','page':index})
            textpage.close()
            page.close()
        return '\n'.join(texts),len(doc)
    finally:
        doc.close()


if __name__=='__main__':
    main()
