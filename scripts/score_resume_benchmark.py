"""Score saved profile predictions, including extras on deliberately empty fields.

Input JSONL rows: {"resume_id":"cv5k_00001","profile":{...API profile...}}.
No network calls, uploads, or parser execution are performed here.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.services.evaluation_ops.resume_extraction_evaluator import Fact,profile_to_facts,score_facts,score_by_module


def score(dataset: Path,predictions: Path,split: str,partial: bool):
    annotations={}
    with (dataset/'gold/annotations.jsonl').open(encoding='utf8') as f:
        for line in f:
            a=json.loads(line)
            if split=='all' or a['split']==split:
                annotations[a['resume_id']]=a
    profiles={}
    with predictions.open(encoding='utf8') as f:
        for line in f:
            p=json.loads(line)
            rid=p['resume_id']
            if rid not in annotations or rid in profiles:
                raise ValueError('Prediction ID outside selected split or duplicate: '+rid)
            profiles[rid]=p['profile']
    missing=set(annotations)-set(profiles)
    if missing and not partial:
        raise ValueError(f'{len(missing)} predictions missing; use --allow-partial only for a disclosed partial run')
    selected=profiles if partial else annotations
    expected=[]
    actual=[]
    scored_fields={('基本信息',f) for f in ('姓名','应聘岗位','手机号','邮箱','性别')}
    scored_fields|={('教育经历',f) for f in ('学校','专业','学历','开始时间','结束时间')}
    scored_fields|={('项目经历',f) for f in ('项目名称','项目角色','开始时间','结束时间','技术栈','项目描述')}
    scored_fields.add(('专业技能','技能名称'))
    for rid in selected:
        a=annotations[rid]
        canonical={s['surface']:s['canonical_name'] for s in a['skill_normalization']}
        seen=set()
        for f in a['facts']:
            value=canonical.get(f['value'],f['value']) if f['module']=='专业技能' else f['value']
            fact=Fact(rid,f['module'],f['record_id'],f['field'],value)
            if fact.key not in seen:
                seen.add(fact.key)
                expected.append(fact)
        for fact in profile_to_facts(rid,profiles[rid]):
            if (fact.module,fact.field) in scored_fields:
                # Surface strings and canonical skill names are both accepted.
                if fact.module=='专业技能':
                    fact=Fact(rid,fact.module,fact.record_id,fact.field,canonical.get(fact.value,fact.value))
                actual.append(fact)
    metrics,details=score_facts(expected,actual)
    return {'split':split,'evaluated_resumes':len(selected),'split_resumes':len(annotations),'partial':bool(missing),'missing_prediction_count':len(missing),'metrics':metrics.as_dict(),'modules':{k:v.as_dict() for k,v in score_by_module(expected,actual).items()},'detail_counts':dict(Counter(d['result'] for d in details)),'policy':'Fixed supported field scope, not per-resume gold-field filtering; extras on absent phone/email/project dates count as false positives. Skill surfaces map to the supplied canonical normalization. Work experience and degrees beyond 学历 are outside this v1 scorer.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--dataset',default='output/resume_benchmark_5000_v1')
    parser.add_argument('--predictions',required=True)
    parser.add_argument('--split',choices=['dev','validation','blind_test','all'],default='blind_test')
    parser.add_argument('--allow-partial',action='store_true')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    result=score((ROOT/args.dataset).resolve(),Path(args.predictions),args.split,args.allow_partial)
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
