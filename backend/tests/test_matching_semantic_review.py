from copy import deepcopy
from types import SimpleNamespace as NS
from app.services.matching_diagnosis.semantic_review import evaluate_with_review

class Engine:
    def evaluate(self, profile, *args):
        return {'score': 70 if profile['skills'][0]['proficiency']=='advanced' else 40,
                'assessments': [], 'hard_gate_passed': False}

def fixture():
    text='我使用Python独立实现复杂数据清洗管道并优化性能。'
    profile={'skills':[{'skill_id':'s1','name':'Python','proficiency':'aware','verification_status':'self_reported'}],
             'source_blocks':[{'block_id':'b1','text':text}]}
    proposal={'skill_id':'s1','proficiency':'advanced','block_id':'b1','quote':text,'reason':'本人复杂项目实施'}
    return profile,proposal

def call(p, complete):
    return evaluate_with_review(Engine(),p,NS(name='工程师',description='数据开发'),NS(requirements=[]),complete=complete)

def test_supported_review_rescores_without_mutating_or_bypassing_gate():
    p,q=fixture();before=deepcopy(p);r=call(p,lambda _: {'skills':[q]})
    assert r['score']==70 and r['algorithm_baseline']['score']==40
    assert not r['hard_gate_passed'] and p==before

def test_fabricated_quote_rejected():
    p,q=fixture();q['quote']='我主导公司所有Python系统架构设计。'
    r=call(p,lambda _: {'skills':[q]});assert r['score']==40 and r['ai_review']['rejected']

def test_unavailable_model_preserves_baseline():
    def fail(_):raise TimeoutError()
    r=call(fixture()[0],fail);assert r['score']==40 and r['ai_review']['status']=='failed'

def test_missing_sources_never_calls_model():
    p,_=fixture();p['source_blocks']=[]
    def fail(_):raise AssertionError('must not send')
    assert call(p,fail)['ai_review']['status']=='missing_source_blocks'

def test_duplicate_and_unknown_skills_rejected():
    p,q=fixture();assert call(p,lambda _: {'skills':[q,q]})['ai_review']['status']=='failed'
    q['skill_id']='invented';assert call(p,lambda _: {'skills':[q]})['score']==40
