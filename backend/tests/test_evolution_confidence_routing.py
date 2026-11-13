import pytest
from app.services.role_evolution.confidence_routing import assess_change


def base():
    ids = [f'ev_{i}' for i in range(5)]
    change = {'skill_id': 'skill_x', 'skill': 'X', 'confidence': .9, 'change_kind': 'enhance', 'company_count': 3, 'evidence_ids': ids, 'evidence_record_ids': {i: f'jd_{i}' for i in ids}}
    summary = {'previous': {'raw_jd_count': 10}, 'current': {'source_count': 2}}
    return change, summary, {'sufficient': True}


def test_qualifying_signal_is_only_a_preview():
    change, summary, sample = base()
    result = assess_change(change, summary, sample)
    assert result['eligible_for_automation'] is True
    assert result['actual_action'] == 'pending_review'


@pytest.mark.parametrize('mutation', ['low', 'nan', 'duplicates', 'remove', 'sample', 'source', 'previous'])
def test_unsafe_signals_require_review(mutation):
    change, summary, sample = base()
    if mutation == 'low': change['confidence'] = .89
    if mutation == 'nan': change['confidence'] = float('nan')
    if mutation == 'duplicates': change['evidence_record_ids'] = {i: 'same' for i in change['evidence_ids']}
    if mutation == 'remove': change['change_kind'] = 'remove'
    if mutation == 'sample': sample['sufficient'] = False
    if mutation == 'source': summary['current']['source_count'] = 1
    if mutation == 'previous': summary['previous']['raw_jd_count'] = 0
    result = assess_change(change, summary, sample)
    assert result['eligible_for_automation'] is False
    assert result['reasons']
