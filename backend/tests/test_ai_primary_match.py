from copy import deepcopy
from types import SimpleNamespace as NS
import pytest
from app.services.matching_diagnosis.ai_primary_match import evaluate_response
class Engine:
    def evaluate(self,*a):return {'score':30,'raw_score':30,'hard_gate_passed':False,'dimensions':{'proficiency':10},'score_penalties':[],'risks':[],'critical_gaps':['旧门槛'],'assessments':[]}
def case():
    p={'jobs':[{'job_id':'j','label':'high','score':88,'reason':'有本人应用经历','evidence_block_ids':['b1'],'requirements':[{'skill_id':'s','state':'met','reason':'项目说明本人负责','evidence_block_ids':['b1']}],'qualification_conflicts':[],'uncertainties':[]}]}
    return p

def run(raw):return evaluate_response(Engine(),{},[{'block_id':'b1','text':'本人负责Python系统开发'}],NS(id='j'),NS(requirements=[{'skill_id':'s','name':'Python','requirement':'required','hard_gate':True}]),raw)
def test_ai_can_overrule_inferred_legacy_gate_without_modifying_input():
    p=case();before=deepcopy(p);r=run(p)
    assert r['score']==88 and r['system_label']=='high' and 'hard_gate_passed' not in r
    assert r['algorithm_baseline']['score']==30 and p==before
    assert 'dimensions' not in r and r['human_verification'] is False

def test_unknown_is_not_automatic_failure():
    p=case();p['jobs'][0]['requirements'][0].update(state='unknown',evidence_block_ids=[])
    assert run(p)['score']==88

def test_explicit_core_contradiction_is_guarded():
    p=case();p['jobs'][0]['requirements'][0]['state']='unmet';r=run(p)
    assert r['score']==74 and r['system_label']=='medium' and r['explicit_conflict_present']

def test_material_qualification_guard():
    p=case();p['jobs'][0]['qualification_conflicts']=[{'kind':'education','severity':'material','reason':'学历不符合','evidence_block_ids':['b1']}]
    assert run(p)['score']==74

@pytest.mark.parametrize('value',[float('nan'),float('inf'),-1,101,True,'88'])
def test_invalid_scores_fallback(value):
    p=case();p['jobs'][0]['score']=value;assert run(p)['decision_source']=='algorithm_fallback'

def test_invalid_evidence_fallback():
    p=case();p['jobs'][0]['evidence_block_ids']=['invented'];assert run(p)['score']==30

def test_missing_or_duplicate_requirements_fallback():
    p=case();p['jobs'][0]['requirements']=[];assert run(p)['score']==30
    p=case();p['jobs'][0]['requirements']*=2;assert run(p)['score']==30

def test_mismatched_label_fallback():
    p=case();p['jobs'][0]['label']='low';assert run(p)['score']==30

def test_empty_response_fallback():assert run(None)['score']==30


def test_medium_is_not_forced_low_by_requirement_gap():
    p=case();p['jobs'][0].update(label='medium',score=66)
    p['jobs'][0]['requirements'][0]['state']='unmet'
    r=run(p);assert r['score']==66 and r['system_label']=='medium'
    assert not r['ai_review']['guard_applied'] and r['explicit_conflict_present']


def test_interval_hints_do_not_sum_parallel_or_invent_partial_dates():
    from app.services.matching_diagnosis.ai_primary_match import explicit_interval_hints
    blocks=[{'block_id':'b1','text':'Python 2024.07—2026.10；RAG 2024.07—2026.10'},
            {'block_id':'b2','text':'2020—2026；2024.15-2026.10；2026.10-2024.07'}]
    out=explicit_interval_hints(blocks)
    assert len(out)==2 and all(x['inclusive_months']==28 for x in out)
