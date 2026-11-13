"""Regression checks for absent-field and skill-alias scoring semantics."""
import json
from pathlib import Path
import tempfile
import unittest

from score_resume_benchmark import score


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        (self.root/'gold').mkdir()
        a={'resume_id':'cv_test','split':'dev','facts':[{'module':'基本信息','record_id':'基本信息','field':'姓名','value':'测试人物'}, {'module':'专业技能','record_id':'技能','field':'技能名称','value':'torch'}], 'skill_normalization':[{'surface':'torch','canonical_name':'PyTorch'}]}
        (self.root/'gold/annotations.jsonl').write_text(json.dumps(a)+'\n',encoding='utf8')
        self.pred=self.root/'predictions.jsonl'

    def tearDown(self):
        self.temp.cleanup()

    def run_profile(self,profile):
        self.pred.write_text(json.dumps({'resume_id':'cv_test','profile':profile})+'\n',encoding='utf8')
        return score(self.root,self.pred,'dev',False)

    def test_alias_is_accepted(self):
        result=self.run_profile({'basic_info':{'name':'测试人物'},'skills':[{'name':'PyTorch'}]})
        self.assertEqual(result['metrics']['correct'],2)
        self.assertEqual(result['metrics']['extra'],0)

    def test_guessed_absent_phone_is_false_positive(self):
        result=self.run_profile({'basic_info':{'name':'测试人物','phone':'19900000001'},'skills':[{'name':'torch'}]})
        self.assertEqual(result['metrics']['extra'],1)

    def test_negative_skill_is_false_positive(self):
        result=self.run_profile({'basic_info':{'name':'测试人物'},'skills':[{'name':'PyTorch'},{'name':'Fortran'}]})
        self.assertEqual(result['metrics']['extra'],1)

    def test_incomplete_run_requires_disclosure(self):
        self.pred.write_text('',encoding='utf8')
        with self.assertRaises(ValueError):
            score(self.root,self.pred,'dev',False)


if __name__=='__main__':
    unittest.main()
