"""Build a reproducible, source-aware Chinese resume extraction benchmark.

Run using the Codex bundled Python. Reads business data offline and never calls
the parser under evaluation. No original CV, account, or session is consumed.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import copy
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import random
import re
import sqlite3
import sys
import unicodedata
import zipfile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend/scripts'))
import generate_diverse_resume_dataset as reference

AS_OF = '2026-11-11'
VERSION = 'rolepulse-resume-5000-v1'
FONT = 'BenchmarkSimSun'
SEED = 20261111
FIELDS = ['简历编号', '模块', '记录编号', '字段', '人工标准答案', '标注说明']
CONTACT = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<!\d)[1-9]\d{16}[\dXx](?!\d)')
GLYPH_REPLACEMENTS={code:unicodedata.normalize('NFKC',chr(code)) for code in (0x2f08,0x2f12,0x2f64,0x2f45,0x2f6c,0x2f3c)}
GLYPH_REPLACEMENTS.update({0x2ecb:'车',0x2ed4:'门',0x30fb:'·',0x2011:'-'})
NAMES_A = '子宇浩雨思嘉俊雅泽晨瑞明文清佳亦若安知景一承予星书可乐云诗念'
NAMES_B = '涵轩然桐远宁杰琪宇曦雪哲昊言悦辰彤澄恒川舟南初夏禾铭睿溪瑶霖'
SCENARIOS = ['园区服务', '设备管理', '知识协作', '客户服务', '业务运营', '数据治理', '质量保障', '流程协同', '资源调度', '业务分析', '内容管理', '生产监控', '信息检索', '风险预警', '任务管理', '指标管理', '交付管理', '资产管理', '反馈闭环', '版本管理']
PHASES = ['一期建设', '能力升级', '专项优化', '联合验证', '功能迭代', '性能改进', '场景试点', '质量提升']
PROJECT_SUFFIXES = ['实践项目', '协同平台', '验证系统', '管理工具', '服务平台', '支撑系统']


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normal(text: str) -> str:
    return re.sub(r'\s+', '', text).casefold()


def unique_names(names: list[str]) -> list[str]:
    seen=set()
    result=[]
    for name in names:
        if normal(name) not in seen:
            seen.add(normal(name))
            result.append(name)
    return result


def cleaned(value: object, maximum: int = 180) -> str:
    text = re.sub(r'<[^>]+>', '', str(value or '').translate(GLYPH_REPLACEMENTS))
    text = CONTACT.sub('[联系信息已移除]', text)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'[\x00-\x1f\ufffd]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip(' ;；，,。')[:maximum]


def strings(value: object, field: str = 'name') -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [cleaned(v.get(field, v.get('skill', v.get('skill_name', ''))) if isinstance(v, dict) else v) for v in value if v]
    return []


def skill_clean(value: object) -> str:
    text = cleaned(value, 50)
    text = re.sub(r'^(熟练掌握|熟悉|了解|精通|掌握|具备|使用)', '', text).strip()
    if not text or len(text) > 32 or any(v in text for v in ('[联系', '任职', '岗位职责', '我们', '薪资', '负责', '招聘')):
        return ''
    return text


def stable_group(kind: str, name: str) -> str:
    return kind + '_' + sha(normal(name).encode())[:16]


def load_sources() -> tuple[list[dict], dict, list[dict]]:
    """All source families get a disposition; redundant snapshots are references."""
    units = []
    logs = []
    inputs = []
    skill_registry = {}
    aliases = defaultdict(set)
    counters = Counter()

    def add_file(path: Path) -> bytes:
        data = path.read_bytes()
        inputs.append({'path': path.relative_to(ROOT).as_posix(), 'sha256': sha(data), 'bytes': len(data)})
        return data

    for path in sorted((ROOT / 'backend/data/seed').glob('*.json')):
        value = json.loads(add_file(path))
        if path.name == 'skills.json':
            for s in value:
                skill_registry[s['id']] = s['name']
        if path.name == 'skill_aliases.json':
            for s in value:
                aliases[normal(s['canonical_name'])].add(s['alias'])
        counters['seed_' + path.stem] = len(value)
    con = sqlite3.connect((ROOT / 'backend/storage/demo.db').as_uri() + '?mode=ro', uri=True)
    con.execute('PRAGMA query_only=ON')
    inputs.append({'path': 'backend/storage/demo.db', 'sha256': sha((ROOT / 'backend/storage/demo.db').read_bytes())})
    for sid, name, alias_json in con.execute('SELECT id,name,aliases FROM skill_catalog'):
        skill_registry[sid] = name
        try:
            aliases[normal(name)].update(json.loads(alias_json) if isinstance(alias_json, str) else [])
        except (ValueError, TypeError):
            pass
    sqlite_jobs = [dict(zip(('id','name','description','source_type'), row)) for row in con.execute('SELECT id,name,description,source_type FROM talent_jobs')]
    sqlite_requirements = defaultdict(list)
    for job_id, requirements in con.execute('SELECT job_id,requirements FROM talent_job_versions'):
        try:
            sqlite_requirements[job_id].extend(json.loads(requirements))
        except (ValueError, TypeError):
            pass
    con.close()

    def unit(kind: str, sid: str, title: str, skills: list, duties: list, provenance: dict, synthetic: bool = False) -> None:
        title = cleaned(title, 70)
        # Synthetic benchmark titles contain levels/company/city; use job title.
        title = re.split(r'[｜|•·]', title)[0].strip()
        title = re.sub(r'^(实习|初级|中级|高级|资深|专家级)', '', title).strip()
        if not title or '?' in title:
            logs.append({'source_kind': kind, 'source_id': sid, 'disposition': 'excluded_unusable_title'})
            return
        cleaned_skills = unique_names([s for s in (skill_clean(v) for v in skills) if s])
        clean_duties = list(dict.fromkeys(cleaned(d, 110) for d in duties if cleaned(d)))
        units.append({'unit_id': stable_group(kind, sid), 'source_kind': kind, 'source_id': sid, 'title': title, 'skills': cleaned_skills, 'duties': clean_duties, 'provenance': provenance, 'synthetic_source': synthetic})
        counters[kind] += 1

    for path in sorted((ROOT / 'backend/data/knowledge-graphs').glob('*.json')):
        g = json.loads(add_file(path))
        suspicious_dates = sum(str(e.get('observed_at', '')) > AS_OF for e in g['evidences'])
        exp_bad = any(isinstance(g['role'].get(k), (int,float)) and g['role'][k] > 50 for k in ('experience_years_min','experience_years_max'))
        unit('current_graph', g['graph_id'], g['role']['name'], [s['name'] for s in g['skills']], [r['description'] for r in g['responsibilities']], {'file': path.relative_to(ROOT).as_posix(), 'role_id': g['role']['id'], 'version': g['version_meta']['content_version'], 'excluded_future_dates': suspicious_dates, 'ignored_experience_bounds': exp_bad, 'role_status': g['version_meta']['status']})
    jd_seen = set()
    with zipfile.ZipFile(ROOT / 'Storage/snapshot/Data.zip') as z:
        add_file(ROOT / 'Storage/snapshot/Data.zip')
        for name in sorted(z.namelist()):
            if name.endswith('/governed_jd_records.json'):
                value = json.loads(z.read(name))
                for r in value['records']:
                    fingerprint = sha(normal(r.get('raw_text', '')).encode())
                    if fingerprint in jd_seen:
                        logs.append({'source_kind': 'governed_jd', 'source_id': r['record_id'], 'disposition': 'duplicate_raw_text_reference_only'})
                        continue
                    jd_seen.add(fingerprint)
                    original_bad = r.get('cleaning_status') != 'valid'
                    if not r.get('job_title'):
                        logs.append({'source_kind': 'governed_jd', 'source_id': r['record_id'], 'disposition': 'excluded_missing_title'})
                        continue
                    unit('governed_jd', r['record_id'], r['job_title'], strings(r.get('skills')), strings(r.get('responsibilities')), {'archive': 'Storage/snapshot/Data.zip', 'member': name.replace('\\','/'), 'record_id': r['record_id'], 'cleaning_status': r.get('cleaning_status'), 'use': 'synthetic_material_only' if original_bad else 'cleaned_synthetic_material', 'future_date_ignored': str(r.get('published_at') or '')[:10] > AS_OF, 'removed_contact_candidates': len(CONTACT.findall(r.get('raw_text', '')))})
            elif '/graph/' in name.replace('\\','/') and name.endswith('.json'):
                g = json.loads(z.read(name))
                if 'role' not in g:
                    continue
                # Historical relation IDs are not copied into the source projection.
                # No graph is emitted/rewritten: role/skill/duty fields only.
                unit('archive_graph', g['graph_id'] + ':' + name, g['role']['name'], [s['name'] for s in g.get('skills',[])], [r.get('description',r.get('name','')) for r in g.get('responsibilities',[])], {'archive_member': name.replace('\\','/'), 'role_id': g['role']['id'], 'graph_id': g['graph_id'], 'relations': 'not_imported_requires_canonical_id_repair_for_graph_use'})
            elif name.endswith('/processed/source_documents.jsonl'):
                for i, line in enumerate(z.read(name).decode('utf-8-sig').splitlines()):
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    text = cleaned(r.get('job_title') or r.get('title') or r.get('raw_text') or r.get('content') or r.get('text') or '技术社区协作实践', 70)
                    unit('external_evidence', str(r.get('id',i)) + ':' + name, '技术社区实践', [], [text], {'archive_member': name.replace('\\','/'), 'source_document_id':r.get('source_document_id'), 'usage': 'optional_practice_context_only_not_job_or_person_fact'})
    for path in sorted((ROOT / 'Data').rglob('source_documents.jsonl')):
        data = add_file(path)
        for i, line in enumerate(data.decode('utf-8-sig').splitlines()):
            if line.strip():
                r = json.loads(line)
                unit('external_local', str(r.get('id',i)), '技术社区实践', [], [cleaned(r.get('job_title') or r.get('title') or r.get('raw_text') or r.get('content') or r.get('text') or '技术交流与协作实践')], {'file': path.relative_to(ROOT).as_posix(), 'source_document_id':r.get('source_document_id'), 'usage': 'optional_practice_context_only_not_job_or_person_fact'})
    for job in sqlite_jobs:
        reqs = sqlite_requirements[job['id']]
        skills = []
        for r in reqs:
            if isinstance(r,dict):
                skills.append(r.get('name') or r.get('skill_name') or skill_registry.get(r.get('skill_id'),''))
        unit('sqlite_job', job['id'], job['name'], skills, [job['description']], {'table': 'talent_jobs', 'source_type': job['source_type']}, synthetic=True)
    # Use seed projects and learning resources as optional practice motifs.
    for filename, kind in [('learning_projects.json','learning_project'), ('learning_resources.json','learning_resource')]:
        value = json.loads((ROOT / 'backend/data/seed' / filename).read_text(encoding='utf8'))
        for r in value:
            unit(kind, r['id'], '工程学习实践', [skill_registry.get(r.get('skill_id'),'')], [r.get('title','')], {'file': 'backend/data/seed/' + filename, 'usage': 'optional_practice_motif'}, synthetic=True)
    registry_values = list(dict.fromkeys(skill_registry.values()))
    for i, name in enumerate(registry_values):
        unit('skill_catalog', str(i), '专项技能实践', [name], [], {'usage': 'supplementary_skill_only'}, synthetic=True)
    meta = {'counts': dict(counters), 'inputs': inputs, 'aliases': {k: sorted(v) for k,v in aliases.items()}, 'non_imported_data': ['auth_user/auth_session/login_audit', 'resumes/resume_profiles/profile_revisions', 'database_snapshot_redundant_518_jds', 'historical_graph_relations_not_used_as_graphs'], 'excluded_fields': ['future_source_dates', 'source_experience_bounds', 'personal_contacts', 'source_company_identity', 'source_salary'], 'dispositions': logs}
    return units, meta, []


def pick_reference(title: str, skills: list[str]):
    value = normal(title + ' '.join(skills))
    mapping = [('前端',6), ('测试',7), ('嵌入',8), ('android',10), ('运维',9), ('sre',9), ('devops',9), ('云原生',9), ('数据分析',11), ('数据开发',5), ('大数据',5), ('java',1), ('c++',0), ('golang',2), ('go后端',2), ('python',3), ('算法',4), ('模型',4), ('人工智能',4), ('机器学习',4)]
    index = next((idx for word,idx in mapping if word in value), 3)
    return reference.ROLES[index]


def project_specs(title: str, fallback) -> tuple:
    """Keep adjacent business/engineering jobs coherent instead of adding code."""
    families = [
        (r'产品经理|产品运营|产品策划', ('用户需求调研','产品需求验证','产品迭代管理'), ('需求分析','原型设计','数据分析','用户研究','项目管理','竞品分析')),
        (r'销售|商务|市场|营销|客户经理', ('客户需求分析','市场活动评估','客户服务流程'), ('客户沟通','市场调研','数据分析','方案编写','需求分析','项目管理')),
        (r'设计师|视觉|美术|动画|原画|UI|UX', ('交互方案设计','视觉组件规范','设计交付协同'), ('用户研究','交互设计','视觉设计','原型设计','设计规范','协同沟通')),
        (r'人事|人力|财务|会计|行政|采购|法务', ('业务流程梳理','资料审核管理','运营指标分析'), ('流程管理','数据分析','资料审核','文档管理','沟通协作','风险识别')),
        (r'硬件|电气|电机|机械|结构|工艺|制造|电路|射频', ('设备性能验证','工程方案评审','生产质量改进'), ('测试验证','问题定位','工程制图','数据分析','质量控制','技术文档')),
    ]
    for pattern,names,skills in families:
        if re.search(pattern,title,re.I):
            return tuple((name,'项目执行者',skills[:3]) for name in names),skills
    return fallback.projects,fallback.skills


def build_model(index: int, source: dict, all_units: list[dict], aliases: dict, split: str) -> dict:
    rng = random.Random(SEED + index)
    benchmark_id = f'cv5k_{index:05d}'
    fallback = pick_reference(source['title'], source['skills'])
    specs,fallback_skills = project_specs(source['title'],fallback)
    explicit = list(source['skills'])
    rng.shuffle(explicit)
    selected = explicit[:rng.randint(5,8)]
    if len(selected) < 5:
        selected.extend(s for s in fallback_skills if s not in selected)
        selected = selected[:6]
    name = reference.SURNAMES[(index-1) % len(reference.SURNAMES)] + NAMES_A[((index-1)//len(reference.SURNAMES)) % len(NAMES_A)] + NAMES_B[((index-1)//(len(reference.SURNAMES)*len(NAMES_A))) % len(NAMES_B)]
    # Fictional generated mobile-shaped strings; not verified unassigned.
    # They must never be used for calling or messaging.
    phone = f'199000{index:05d}'
    email = f'candidate{index:05d}@example.test'
    scenario = index % 10
    perturbation = ['none','distractor_section','self_evaluation_negation','missing_phone','extra_project','heading_alias','undated_project','prose_only_skill','missing_email','multiple_education'][scenario]
    if scenario == 3:
        phone = ''
    if scenario == 8:
        email = ''
    seniority = rng.choice(['graduate','junior','mid','senior'])
    graduation = {'graduate':2026,'junior':2024,'mid':2021,'senior':2017}[seniority]
    school, major = reference.SCHOOLS[rng.randrange(len(reference.SCHOOLS))]
    education = [{'school':school, 'major':major, 'degree':'本科', 'start_date':f'{graduation-4}-09','end_date':f'{graduation}-06'}]
    if scenario == 9:
        education = [{'school': school, 'major':'计算机技术', 'degree':'硕士', 'start_date':f'{graduation-3}-09','end_date':f'{graduation}-06'}, {'school':reference.SCHOOLS[(index+2)%len(reference.SCHOOLS)][0], 'major':major, 'degree':'本科','start_date':f'{graduation-7}-09','end_date':f'{graduation-3}-06'}]
    projects = []
    for slot in range(4 if scenario == 4 else 3):
        base = specs[slot % 3]
        context = SCENARIOS[(index * 3 + slot * 7) % len(SCENARIOS)]
        phase = PHASES[(index // len(SCENARIOS) + slot) % len(PHASES)]
        project_name = f'{base[0]} {context}{phase}'
        techs = unique_names(selected[slot:slot+2] + list(base[2])[:2])[:4]
        start_year = 2025 - slot
        start_month = 1 + rng.randrange(4)
        end_month = 7 + rng.randrange(3)
        # Source duties inform the project content but are never claimed as
        # factual achievements by a real person. All candidate facts synthetic.
        duty = source['duties'][slot % len(source['duties'])] if source['duties'] and not source['synthetic_source'] else reference.ROLE_CONTEXTS[fallback.title][slot%3][2]
        duty = re.split(r'[；;。\n]', duty)[0]
        duty = re.sub(r'^(负责|参与|协助|完成|具备|熟悉|掌握|能够|要求|工作职责[:：]?)', '', duty).strip(' ，,：:')
        if len(duty) > 45:
            duty = duty[:45].rstrip('、，,') + '等相关工作'
        volume = rng.randint(20,160)
        gain = rng.randint(10,35)
        description = f'围绕{context}推进{base[0]}，完成资料梳理、方案设计与阶段验收，沉淀可复用的工作流程和交付清单。'
        duties = [f'结合{techs[0]}和{techs[-1]}完成关键任务，梳理输入输出及异常场景。', f'围绕{duty}开展专项实践，整理{volume}条验收记录，使问题处理耗时降低约{gain}%。']
        projects.append({'name':project_name,'role':base[1], 'start_date':'' if scenario == 6 and slot == 1 else f'{start_year}-{start_month:02d}', 'end_date':'' if scenario == 6 and slot == 1 else f'{start_year}-{end_month:02d}', 'technologies':techs,'description':description,'responsibilities':duties})
    # Only explicit positive assertions become skills; negatives are exclusions.
    selected = unique_names(selected + [s for p in projects for s in p['technologies']])
    skills = [{'name':s, 'surface':s, 'source_section':'专业技能'} for s in selected]
    if scenario == 7:
        skills[-1]['source_section'] = '项目经历'
        prose_skill=skills[-1]['name']
        for p in projects:
            p['technologies']=[s for s in p['technologies'] if s!=prose_skill]
    if scenario == 5:
        for s in skills:
            variants = [a for a in aliases.get(normal(s['name']),[]) if skill_clean(a)]
            if variants and rng.random() < .5:
                s['surface'] = rng.choice(variants)
    # Gold reflects displayed names for extraction, with canonical IDs separate.
    layout = ['classic','gray_red','sidebar','compact'][(index//10 + scenario) % 4]
    return {'resume_id':benchmark_id,'name':name,'gender':'女' if index%3 == 0 else '男','title':source['title'],'phone':phone,'email':email,'education':education,'skills':skills,'projects':projects,'layout':layout,'seniority':seniority,'perturbation':perturbation,'split':split,'primary_source_unit':source['unit_id'],'primary_source_kind':source['source_kind'],'auxiliary_sources':[]}


def content_lines(model: dict) -> list[dict]:
    lines = []
    def add(kind, text, module=None, record=None, field=None, value=None):
        item = {'kind':kind,'text':text}
        if module:
            item['fact'] = {'module':module,'record_id':record,'field':field,'value':text if value is None else value}
        lines.append(item)
    add('name',model['name'],'基本信息','基本信息','姓名')
    add('contact','应聘职位：'+model['title'],'基本信息','基本信息','应聘岗位',model['title'])
    contact='性别：'+model['gender']+('  电话：'+model['phone'] if model['phone'] else '')+('  邮箱：'+model['email'] if model['email'] else '')
    add('contact',contact)
    lines[-1]['facts']=[{'module':'基本信息','record_id':'基本信息','field':label,'value':model[key]} for key,label in [('gender','性别'),('phone','手机号'),('email','邮箱')] if model[key]]
    add('section','教育经历' if model['perturbation'] != 'heading_alias' else '教育背景')
    for i,e in enumerate(model['education'],1):
        record = '教育'+str(i)
        add('body',f"{e['start_date']} - {e['end_date']}  {e['school']}  {e['major']}  {e['degree']}")
        for key,label in [('school','学校'),('major','专业'),('degree','学历'),('start_date','开始时间'),('end_date','结束时间')]:
            lines[-1].setdefault('facts',[]).append({'module':'教育经历','record_id':record,'field':label,'value':e[key]})
    add('section','专业技能' if model['perturbation'] != 'heading_alias' else '技术能力')
    positive_skills=[s for s in model['skills'] if s['source_section']=='专业技能']
    for i in range(0,len(positive_skills),3):
        batch=positive_skills[i:i+3]
        verb=['熟悉','掌握','了解'][(i//3)%3]
        add('skill',verb+'、'.join(s['surface'] for s in batch)+'，能够结合具体任务开展实践。')
        lines[-1]['facts']=[{'module':'专业技能','record_id':'技能','field':'技能名称','value':s['surface']} for s in batch]
    add('section','项目经历' if model['perturbation'] != 'heading_alias' else '项目实践')
    for i,p in enumerate(model['projects'],1):
        record = '项目'+str(i)
        add('project',f"{i}. {p['name']}",'项目经历',record,'项目名称',p['name'])
        add('body','项目角色：'+p['role']+(f"  {p['start_date']} - {p['end_date']}" if p['start_date'] else ''),'项目经历',record,'项目角色',p['role'])
        if p['start_date']:
            for key,label in [('start_date','开始时间'),('end_date','结束时间')]:
                lines[-1].setdefault('facts',[]).append({'module':'项目经历','record_id':record,'field':label,'value':p[key]})
        add('body','技术栈：'+'、'.join(p['technologies']))
        for s in p['technologies']:
            lines[-1].setdefault('facts',[]).append({'module':'项目经历','record_id':record,'field':'技术栈','value':s})
        add('body','项目描述：'+p['description'],'项目经历',record,'项目描述',p['description'])
        for duty in p['responsibilities']:
            add('bullet',duty)
    for s in model['skills']:
        if s['source_section'] == '项目经历':
            add('body','在上述项目中使用'+s['surface']+'完成专项验证。','专业技能','技能','技能名称',s['surface'])
    add('section','校园与开源实践')
    if model['perturbation'] == 'distractor_section':
        add('body','2021-03 - 2021-09 校园技术社团 活动组织者')
        add('body','组织技术分享与资料归档，协助完成活动报名与现场记录。')
    else:
        add('body',model.get('practice_text','参与技术交流与成果分享，整理实践笔记和问题复盘。'))
    if model['perturbation'] == 'self_evaluation_negation':
        add('section','自我评价')
        add('body','尚未学习 '+' 和 '.join(model['negative_skills'])+'，当前简历不声明掌握这两项能力。')
    return lines


def wrap_text(text: str, max_width: float, size: float) -> list[str]:
    parts, current = [], ''
    for char in text:
        if pdfmetrics.stringWidth(current+char,FONT,size) > max_width:
            parts.append(current)
            current = char
        else:
            current += char
    return parts + ([current] if current else [])


def render_pdf(path: Path, lines: list[dict], layout: str) -> dict:
    canvas = Canvas(str(path), pagesize=A4, pageCompression=1, invariant=1)
    canvas.setAuthor('')
    canvas.setTitle('个人简历')
    width,height = A4
    left,right = (43, width-38) if layout == 'sidebar' else (38,width-38)
    y, page = height-38, 1
    positions = []
    for idx,line in enumerate(lines):
        kind,text = line['kind'], line['text']
        size = 20 if kind == 'name' else 11 if kind == 'section' else 10 if kind == 'project' else 9.3
        leading = size*1.38
        parts = wrap_text(text,right-left-12,size)
        required = len(parts)*leading + (10 if kind == 'section' else 3)
        if y-required < 35:
            canvas.showPage()
            page += 1
            y=height-38
        if layout == 'sidebar':
            canvas.setFillColor(colors.HexColor('#353535'))
            canvas.rect(0,0,20,height,fill=1,stroke=0)
        if kind == 'section':
            y-=6
            canvas.setFillColor(colors.HexColor('#e7e7e7'))
            canvas.rect(left,y-4,right-left,leading+2,fill=1,stroke=0)
            canvas.setStrokeColor(colors.HexColor('#a92e35'))
            canvas.line(left,y-4,right,y-4)
        canvas.setFillColor(colors.HexColor('#222222'))
        canvas.setFont(FONT,size)
        for part in parts:
            canvas.drawString(left+4,y,part)
            positions.append({'line_index':idx,'page_index':page-1,'bbox':[left+4,height-y-size,right,height-y+3]})
            y-=leading
        y-=3
    canvas.save()
    return {'pages':page,'line_positions':positions}


def render_docx(path: Path, lines: list[dict], layout: str) -> None:
    doc = Document()
    # The runtime's default Title style contains a blue paragraph border.
    # Remove inherited decoration so Word matches the reference CV style.
    title_style=doc.styles['Title']
    for border in list(title_style.element.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
    title_style.font.color.rgb=RGBColor(0,0,0)
    section=doc.sections[0]
    section.page_width=Cm(21)
    section.page_height=Cm(29.7)
    section.top_margin=section.bottom_margin=Cm(1.35)
    section.left_margin=section.right_margin=Cm(1.4)
    style=doc.styles['Normal']
    style.font.name='SimSun'
    style._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
    style.font.size=Pt(9.3)
    style.paragraph_format.space_after=Pt(3)
    style.paragraph_format.line_spacing=1.15
    for line in lines:
        kind=line['kind']
        p=doc.add_paragraph(style='Title' if kind=='name' else 'Normal')
        run=p.add_run(line['text'])
        run.font.name='SimSun'
        run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
        run.font.color.rgb=RGBColor(34,34,34)
        run.font.size=Pt(20 if kind=='name' else 11 if kind=='section' else 10 if kind=='project' else 9.3)
        run.bold=kind in ('name','section','project')
        p.paragraph_format.keep_with_next=kind in ('section','project')
        if kind=='section':
            p.paragraph_format.space_before=Pt(6)
            shading=OxmlElement('w:shd')
            shading.set(qn('w:fill'),'E7E7E7')
            p._p.get_or_add_pPr().append(shading)
        if kind=='bullet':
            p.paragraph_format.left_indent=Cm(.2)
    doc.core_properties.author=''
    doc.core_properties.last_modified_by=''
    doc.core_properties.title='个人简历'
    doc.core_properties.subject=''
    doc.core_properties.created=doc.core_properties.modified=__import__('datetime').datetime(2026,11,11)
    doc.save(path)


def build(output: Path, count: int, pilot: bool) -> None:
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output already exists and is not empty; use a new version directory')
    for sub in ('resumes','gold','canonical','manifests','sources','quality'):
        (output/sub).mkdir(parents=True,exist_ok=True)
    units,source_meta,_=load_sources()
    primary=[u for u in units if u['source_kind'] not in ('external_evidence','external_local','learning_project','learning_resource','skill_catalog')]
    aux=[u for u in units if u not in primary]
    # Group by normalized job family name before assigning a split. Versions,
    # multiple sources, and level/company variants stay in the same group.
    parents={u['unit_id']:u['unit_id'] for u in primary}
    def find(k):
        while parents[k]!=k:
            parents[k]=parents[parents[k]]
            k=parents[k]
        return k
    buckets={}
    for u in primary:
        keys=['title:'+normal(u['title'])]
        if u['provenance'].get('role_id'):
            keys.append('role:'+u['provenance']['role_id'])
        for key in keys:
            if key in buckets:
                parents[find(u['unit_id'])]=find(buckets[key])
            else:
                buckets[key]=u['unit_id']
    groups=defaultdict(list)
    for u in primary:
        groups[find(u['unit_id'])].append(u)
    group_names=sorted(groups)
    random.Random(SEED).shuffle(group_names)
    split_of={g:('dev' if i%5==0 else 'validation' if i%5==1 else 'blind_test') for i,g in enumerate(group_names)}
    scheduled=[]
    # First cycle covers every usable source unit; remaining cycles expand it.
    ordered=[u for g in group_names for u in groups[g]]
    random.Random(SEED+1).shuffle(ordered)
    for i in range(count):
        scheduled.append(ordered[i%len(ordered)])
    facts=[]
    manifest=[]
    coverage=Counter()
    content_hashes=set()
    pdfmetrics.registerFont(TTFont(FONT,'C:/Windows/Fonts/simsun.ttc',subfontIndex=0))
    with (output/'canonical/resumes.jsonl').open('w',encoding='utf8') as canonical, (output/'gold/annotations.jsonl').open('w',encoding='utf8') as annotations:
        for index,source in enumerate(scheduled,1):
            source_group=find(source['unit_id'])
            split=split_of[source_group]
            model=build_model(index,source,units,source_meta['aliases'],split)
            # Auxiliary items contribute only to optional practice context.
            a=aux[(index-1)%len(aux)]
            model['auxiliary_sources']=[a['unit_id']]
            if a['source_kind']=='skill_catalog' and a['skills']:
                s=a['skills'][0]
                if normal(s) not in {normal(v['name']) for v in model['skills']}:
                    model['skills'].append({'name':s,'surface':s,'source_section':'专业技能'})
            if a['source_kind'] in ('learning_project','learning_resource'):
                model['practice_text']='围绕'+(a['duties'][0] if a['duties'] else '工程实践')+'开展自主学习，整理实验步骤与复盘笔记。'
            if a['source_kind'] in ('external_evidence','external_local'):
                # Forum text is context, not a skill/person claim or job proof.
                topic=cleaned(a['duties'][0],55) if a['duties'] else '工程实践'
                model['practice_text']='阅读“'+topic+'”相关资料，整理学习笔记与后续验证计划。'
                model['external_context_topic']=a['duties'][0] if a['duties'] else ''
            present={normal(s['name']) for s in model['skills']}
            model['negative_skills']=[s for s in ('COBOL','Fortran','Smalltalk','Delphi','Pascal') if normal(s) not in present][:2] if model['perturbation']=='self_evaluation_negation' else []
            lines=content_lines(model)
            text='\n'.join(line['text'] for line in lines)
            content_hash=sha(text.encode())
            if content_hash in content_hashes:
                raise ValueError('Duplicate resume content')
            content_hashes.add(content_hash)
            # 70% PDF + 30% DOCX, independent of role/split/noise assignment.
            suffix='pdf' if random.Random(SEED*3+index).random()<.7 else 'docx'
            if not pilot:
                # Exact 3500/1500 quota, pseudo-random permutation by index.
                suffix='pdf' if ((index*2017)%count)<int(count*.7) else 'docx'
            path=output/'resumes'/f"{model['resume_id']}.{suffix}"
            layout_info=render_pdf(path,lines,model['layout']) if suffix=='pdf' else None
            if suffix=='docx':
                render_docx(path,lines,model['layout'])
            own_facts=[]
            offset=0
            for lineno,line in enumerate(lines):
                line_facts=([line['fact']] if 'fact' in line else [])+line.get('facts',[])
                for f in line_facts:
                    value=str(f['value'])
                    assert value in line['text'],(model['resume_id'],f)
                    span_start=offset+line['text'].index(value)
                    item={'resume_id':model['resume_id'],**f,'line_index':lineno,'char_start':span_start,'char_end':span_start+len(value)}
                    own_facts.append(item)
                    facts.append([model['resume_id'],f['module'],f['record_id'],f['field'],value,'合成档案同源标准答案；缺失字段不推断'])
                offset+=len(line['text'])+1
            absent=[]
            for key,label in [('phone','手机号'),('email','邮箱')]:
                if not model[key]:
                    absent.append({'module':'基本信息','record_id':'基本信息','field':label,'expected':None})
            for i,p in enumerate(model['projects'],1):
                if not p['start_date']:
                    absent.extend({'module':'项目经历','record_id':'项目'+str(i),'field':f,'expected':None} for f in ('开始时间','结束时间'))
            annotation={'resume_id':model['resume_id'],'split':split,'facts':own_facts,'expected_absent':absent,'negative_skills':model['negative_skills'],'text':text,'skill_normalization':[{'surface':s['surface'],'canonical_name':s['name']} for s in model['skills']]}
            annotations.write(json.dumps(annotation,ensure_ascii=False)+'\n')
            canonical.write(json.dumps(model,ensure_ascii=False)+'\n')
            relative=path.relative_to(output).as_posix()
            manifest.append({'resume_id':model['resume_id'],'file':relative,'format':suffix,'sha256':sha(path.read_bytes()),'content_sha256':content_hash,'bytes':path.stat().st_size,'split':split,'source_group':stable_group('role',source_group),'primary_source_unit':source['unit_id'],'auxiliary_sources':model['auxiliary_sources'],'title':model['title'],'layout':model['layout'],'perturbation':model['perturbation'],'seniority':model['seniority'],'gold_fact_count':len(own_facts),'pages':layout_info['pages'] if layout_info else None})
            coverage[source['unit_id']]+=1
            coverage.update(model['auxiliary_sources'])
            if index%100==0 or index==count:
                print(f'{index}/{count} generated',flush=True)
    with (output/'gold/gold_facts.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(facts)
    with (output/'manifests/resumes.jsonl').open('w',encoding='utf8') as f:
        for row in manifest:
            f.write(json.dumps(row,ensure_ascii=False)+'\n')
    with (output/'sources/source_units.jsonl').open('w',encoding='utf8') as f:
        for u in units:
            f.write(json.dumps({**u,'usage_count':coverage[u['unit_id']]},ensure_ascii=False)+'\n')
    (output/'sources/preparation.json').write_text(json.dumps(source_meta,ensure_ascii=False,indent=2),encoding='utf8')
    summary={'dataset_id':VERSION,'as_of':AS_OF,'seed':SEED,'count':count,'formats':dict(Counter(m['format'] for m in manifest)),'splits':dict(Counter(m['split'] for m in manifest)),'layouts':dict(Counter(m['layout'] for m in manifest)),'perturbations':dict(Counter(m['perturbation'] for m in manifest)),'gold_facts':len(facts),'unique_content_hashes':len(content_hashes),'source_units':len(units),'used_source_units':len(coverage),'unused_source_units':len(units)-len(coverage),'source_families':dict(Counter(u['source_kind'] for u in units)),'used_source_families':dict(Counter(u['source_kind'] for u in units if coverage[u['unit_id']])),'synthetic':True,'contact_policy':'Fictional contact strings; example.test emails; never dial phone strings. Numeric mobile-shaped fixtures are not guaranteed unassigned.','label_policy':'Source-derived synthetic biographies, not parser-generated predictions and not human gold.','scope_limitations':['No real-resume distribution guarantee','No OCR-only scans or legacy DOC in v1; matches prior PDF/DOCX set','Split groups normalized role title; semantic near-family overlap still needs review','Layout templates and grammatical patterns shared across splits; not a fully template-held-out benchmark']}
    # Inventory hash freezes file-to-label association; PDFs and DOCX excluded
    # from git by the parent output folder, not silently written into source data.
    summary['manifest_sha256']=sha((output/'manifests/resumes.jsonl').read_bytes())
    summary['gold_csv_sha256']=sha((output/'gold/gold_facts.csv').read_bytes())
    (output/'dataset_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--output',default='output/resume_benchmark_5000_v1')
    parser.add_argument('--count',type=int,default=5000)
    parser.add_argument('--pilot',action='store_true')
    args=parser.parse_args()
    if not 1<=args.count<=5000:
        raise ValueError('count must be 1..5000')
    output=(ROOT/args.output).resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError('Output must stay in workspace')
    build(output,args.count,args.pilot)
