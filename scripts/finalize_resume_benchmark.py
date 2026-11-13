"""Remove inherited Title decoration and freeze generated DOCX hashes."""
from pathlib import Path
import hashlib
import json
import sys
import zipfile
from lxml import etree

ROOT=Path(__file__).resolve().parents[1]
root=(ROOT/(sys.argv[1] if len(sys.argv)>1 else 'output/resume_benchmark_5000_v1')).resolve()
if not root.is_relative_to(ROOT/'output'):
    raise ValueError('Only generated output may be finalized')
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
changed=0
for path in (root/'resumes').glob('*.docx'):
    with zipfile.ZipFile(path) as z:
        entries=[(info,z.read(info.filename)) for info in z.infolist()]
    revised=[]
    dirty=False
    for info,data in entries:
        if info.filename=='word/styles.xml':
            tree=etree.fromstring(data)
            for title in tree.xpath('//w:style[@w:styleId="Title"]',namespaces=ns):
                for border in title.findall('.//w:pBdr',ns):
                    border.getparent().remove(border)
                    dirty=True
            data=etree.tostring(tree,xml_declaration=True,encoding='UTF-8',standalone=True)
        revised.append((info,data))
    if dirty:
        temporary=path.with_suffix('.docx.finalizing')
        with zipfile.ZipFile(temporary,'w') as z:
            for info,data in revised:
                z.writestr(info,data)
        temporary.replace(path)
        changed+=1
manifest_path=root/'manifests/resumes.jsonl'
manifest=[json.loads(line) for line in manifest_path.read_text(encoding='utf8').splitlines()]
for row in manifest:
    path=root/row['file']
    row['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    row['bytes']=path.stat().st_size
manifest_path.write_text(''.join(json.dumps(m,ensure_ascii=False)+'\n' for m in manifest),encoding='utf8')
summary_path=root/'dataset_summary.json'
summary=json.loads(summary_path.read_text(encoding='utf8'))
summary['manifest_sha256']=hashlib.sha256(manifest_path.read_bytes()).hexdigest()
summary['scope_limitations'][2]='Split groups join normalized role title and stable role ID; semantic near-family and shared JD-source overlap still need review'
summary_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print('Finalized DOCX title styles:',changed)
