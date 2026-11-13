"""Checks that the experiment does not inflate scores by dropping errors."""
import unittest

from report_resume_comparison_5000 import facts_for, metrics_sum, bootstrap, percentile
from app.services.evaluation_ops.resume_extraction_evaluator import score_facts


class ComparisonScoringTests(unittest.TestCase):
    def annotation(self):
        return {"resume_id": "synthetic_test", "skill_normalization": [
            {"surface": "torch", "canonical_name": "PyTorch"}], "facts": [
            {"module": "基本信息", "record_id": "基本信息", "field": "姓名", "value": "测试人物"},
            {"module": "专业技能", "record_id": "技能", "field": "技能名称", "value": "torch"}]}

    def test_guessed_absent_field_and_negative_skill_are_penalized(self):
        expected, actual = facts_for(self.annotation(), {
            "basic_info": {"name": "测试人物", "phone": "19900000001"},
            "skills": [{"name": "PyTorch"}, {"name": "Fortran"}]})
        m, _ = score_facts(expected, actual)
        self.assertEqual((m.correct, m.extra, m.missing), (2, 2, 0))

    def test_failed_empty_prediction_counts_every_gold_field_as_missing(self):
        expected, actual = facts_for(self.annotation(), {})
        m, _ = score_facts(expected, actual)
        self.assertEqual((m.correct, m.extra, m.missing), (0, 0, 2))

    def test_aggregate_is_micro_not_average_per_resume(self):
        m = metrics_sum([(1, 1, 0), (0, 9, 0)])
        self.assertEqual(m["recall"], .1)
        self.assertAlmostEqual(m["f1"], 2 / 11, places=6)

    def test_bootstrap_is_reproducible_and_resamples_whole_rows(self):
        ci, values = bootstrap([(1, 2, 1)] * 3)
        self.assertEqual(ci["lower"], .5)
        self.assertEqual(ci["upper"], .5)
        self.assertEqual(values, bootstrap([(1, 2, 1)] * 3)[1])

    def test_percentile_interpolates(self):
        self.assertEqual(percentile([1, 0], .25), .25)


if __name__ == "__main__":
    unittest.main()
