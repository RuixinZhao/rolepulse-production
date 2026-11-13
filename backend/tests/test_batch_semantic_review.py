from copy import deepcopy
from types import SimpleNamespace as NS
from app.services.matching_diagnosis.batch_semantic_review import apply_review,score_reviewed

def case():
    blocks=[{'block_id':'b1','line':1,'text':'本人使用Python独立开发清洗脚本，测试准确率提升至95%。'},
            {'block_id':'b2','line':2,'text':'Python：2022.07-2026.10，持续项目实践'}]
    p={'skills':[],'projects':[{'id':'p1','name':'清洗','evidence_refs':['b1'],'candidate':False}]}
    cat=[{'id':'s1','name':'Python','aliases':[],'category':'编程'}]
    jobs=[{'job':{'id':'j1'},'version':{'requirements':[{'skill_id':'s1'}]}}]
    raw={'skills':[{'skill_id':'s1','proficiency':'advanced','reason':'独立开发','evidence':[{'block_id':'b1','quote':blocks[0]['text'],'project_id':'p1'}],
                   'support':'direct','contribution':'clear','outcome':'specific',
                   'timeline':{'start':'2022-07','end':'2026-10','block_id':'b2','quote':blocks[1]['text']}}],
         'jobs':[{'job_id':'j1','label':'high','reason':'相关','evidence':[{'block_id':'b1','quote':blocks[0]['text']}]}]}
    return p,blocks,jobs,raw,cat

def test_add_missing_skill_with_original_anchors_and_timeline():
    args=case();before=deepcopy(args[0]);p,a=apply_review(*args,as_of='2026-11')
    s=p['skills'][0];assert s['proficiency']=='advanced' and s['years']==4.3333
    assert s['last_used']=='2026-10' and s['evidence_grade']=='A'
    assert s['verification_status']=='self_reported' and args[0]==before
    assert a['job_reviews']['j1']['label']=='high'

def test_false_project_link_rejected():
    args=case();args[3]['skills'][0]['evidence'][0]['project_id']='invented'
    assert not apply_review(*args,as_of='2026-11')[0]['skills']

def test_fabricated_timeline_not_used():
    args=case();args[3]['skills'][0]['timeline']['start']='2010-01'
    p,a=apply_review(*args,as_of='2026-11');assert p['skills'][0].get('years') is None
    assert a['rejected'][0]['reason']=='invalid_timeline'

def test_future_date_rejected():
    args=case();args[1][1]['text']=args[1][1]['text'].replace('2026.10','2027.10')
    t=args[3]['skills'][0]['timeline'];t['end']='2027-10';t['quote']=args[1][1]['text']
    assert apply_review(*args,as_of='2026-11')[0]['skills'][0].get('years') is None

def test_self_reported_only_cannot_upgrade():
    args=case();args[3]['skills'][0]['evidence'][0]['project_id']=None
    assert not apply_review(*args,as_of='2026-11')[0]['skills']

def test_protected_human_decision():
    args=case();args[0]['skills']=[{'skill_id':'s1','review_status':'rejected','proficiency':'aware'}]
    p,a=apply_review(*args,as_of='2026-11');assert p['skills']==args[0]['skills'] and a['rejected']

def test_unknown_skill_and_duplicate_response():
    args=case();args[3]['skills'][0]['skill_id']='evil';assert not apply_review(*args,as_of='2026-11')[0]['skills']
    args=case();args[3]['skills']*=2;assert apply_review(*args,as_of='2026-11')[1]['status']=='failed'

class Engine:
    def evaluate(self,*args):return {'score':90,'score_penalties':[],'risks':[],'hard_gate_passed':True}

def test_explicit_year_gap_caps_score_and_semantic_label_cannot_override():
    v=NS(requirements=[{'skill_id':'s1','name':'Python','requirement':'required','years_required':5}]);job=NS(id='j1')
    p={'skills':[{'skill_id':'s1','years':1}]}
    r=score_reviewed(Engine(),p,p,job,v,{'job_reviews':{'j1':{'label':'high'}}})
    assert r['score']==54 and r['algorithm_baseline']['score']==90
    p['skills'][0]['years']=4;assert score_reviewed(Engine(),p,p,job,v,{})['score']==74
    p['skills'][0]['years']=None;assert score_reviewed(Engine(),p,p,job,v,{})['score']==74
