import type { EmergingRoleAgentAnalysis } from '@/types/domain'

const evidenceIds = ['ev_001', 'ev_002', 'ev_003']

export const emergingRoleAgentAnalysis: EmergingRoleAgentAnalysis = {
  schema_version: 'emerging-role-agent.v3',
  analysis_id: 'role_agent_demo_002',
  candidate_id: 'role_001',
  generated_at: '2026-08-09T00:00:00+00:00',
  agent: {
    name: 'emerging-role-radar-agent', provider: 'iflytek_spark', model: '4.0Ultra', mode: 'spark_similarity', prompt_sha256: 'demo-v2',
    retrieval: {
      method: 'name-responsibility-capability-shortlist', namespace: 'role-kg-v2-name-responsibility-capability', top_k: 1,
      documents: [{
        document_id: 'intelligent_data_engineer_v1', role_id: 'role_intelligent_data_engineer', role_name: '智能数据工程师', role_name_text: '智能数据工程师', definition: '建设通用 AI 数据采集、处理、质量治理和数据集评测流程。',
        responsibilities: [{ id: 'resp_data', name: '通用数据采集与处理', description: '建设数据采集与清洗流程。', evidence_ids: ['ev_1'] }],
        capabilities: [{ id: 'skill_python', name: 'Python', aliases: ['python'], category: 'programming_language', required_level: 3, requirement_type: 'required', weight: 0.9 }],
        evidence_refs: [{ id: 'ev_1', source_ref: 'seed://intelligent-data-engineer', company: null, observed_at: '2025-12-31' }],
        source_ref: 'kg://intelligent_data_engineer_v1', candidate_generation_score: 0.51,
        candidate_generation_dimensions: { name: 0.72, responsibility: 0.31, capability: 0.48 },
      }],
    },
    hallucination_guard: { passed: true, rejected_reason: null, policy: '模型只能给已召回 document_id 打分；未知或越界结果触发规则兜底。' },
  },
  comparison: {
    baseline_role: { id: 'role_intelligent_data_engineer', name: '智能数据工程师', definition: '建设通用 AI 数据采集、处理、质量治理和数据集评测流程。', graph_id: 'intelligent_data_engineer_v1', version: 1, status: 'published', evidence_refs: ['intelligent_data_engineer_v1:ev_1'] },
    candidate_role: { id: 'role_001', name: '具身智能数据工程师', definition: '面向智能制造场景的具身智能数据工程师。', profile_source: 'radar_role_record', temporal_source: 'governed_recruitment_evidence' },
    similarity_analysis: {
      method: 'iflytek_three_dimension_similarity', overall_formula: '岗位名称 20% + 岗位职责 40% + 岗位能力 40%', minimum_similar_role_score: 0.45, selected_document_id: 'intelligent_data_engineer_v1',
      candidates: [{ document_id: 'intelligent_data_engineer_v1', role_name: '智能数据工程师', name_similarity: 0.84, responsibility_similarity: 0.58, capability_similarity: 0.49, overall_similarity: 0.596, judgement: 'candidate_new_combination', selected: true }],
      dimensions: [
        { key: 'name', label: '岗位名称', similarity: 0.84, exact_match: false, status: 'similar', candidate_values: ['具身智能数据工程师'], baseline_values: ['智能数据工程师'] },
        { key: 'responsibility', label: '岗位职责', similarity: 0.58, exact_match: false, status: 'different', candidate_values: ['建设机器人真机数据采集流程', '维护 VLA 训练、评测与反馈闭环'], baseline_values: ['通用数据采集与处理'] },
        { key: 'capability', label: '岗位能力', similarity: 0.49, exact_match: false, status: 'different', candidate_values: ['Python', 'ROS2 通信机制', 'VLA 数据闭环'], baseline_values: ['Python', 'Pandas', 'SQL'] },
      ],
    },
    classification: {
      status: 'substantive_change', is_new_role: true, review_required: true,
      decision_tags: ['responsibility_or_capability_change', 'new_role_candidate', 'human_review'],
      model_judgement: '职责与能力均出现机器人数据链路和 VLA 闭环差异。',
      verdict: '职责或能力形成实质差异，可作为新岗位候选进入人工审核。',
    },
    skills: {
      added: [
        { id: 'skill_076', name: 'ROS2 通信机制', evidence_ids: evidenceIds },
        { id: 'skill_166', name: 'VLA 数据闭环', evidence_ids: evidenceIds },
      ],
      shared: [{ id: 'skill_001', name: 'Python', evidence_ids: evidenceIds, baseline_ref: 'intelligent_data_engineer_v1#skill:skill_python' }],
    },
    responsibilities: [
      { id: 'resp_1', name: '建设机器人真机数据采集流程', change_type: 'specialized', baseline_name: '通用数据采集与处理', similarity: 0.3, evidence_ids: evidenceIds, baseline_refs: ['intelligent_data_engineer_v1#responsibility:resp_data'] },
      { id: 'resp_2', name: '维护 VLA 训练、评测与反馈闭环', change_type: 'added', baseline_name: null, similarity: 0, evidence_ids: evidenceIds, baseline_refs: [] },
    ],
    newness: {
      capability: { status: 'new_combination_detected', score: 46.5, basis: '1 -（职责相似度 50% + 能力相似度 50%）' },
      time: { status: 'insufficient_temporal_evidence', first_seen_at: '2025-12-12', last_seen_at: '2026-04-07', growth_rate: null, basis: '前一 180 天窗口没有可比治理 JD，时间新颖性证据不足' },
      primary_signal: 'hybrid', verdict: '职责或能力形成实质差异，可作为新岗位候选进入人工审核。',
    },
  },
  facts: [
    { id: 'fact_similarity_selection', type: 'similarity_selection', text: '最高相似旧岗位为智能数据工程师，综合相似度为60%。', evidence_ids: evidenceIds, knowledge_refs: ['intelligent_data_engineer_v1'] },
    { id: 'fact_added_skill_skill_076', type: 'added_skill', text: '相对智能数据工程师新增能力：ROS2 通信机制', evidence_ids: evidenceIds, knowledge_refs: ['intelligent_data_engineer_v1'] },
  ],
  narrative: {
    headline: '具身智能数据工程师：职责或能力形成实质差异，可作为新岗位候选进入人工审核。',
    summary: '星火大模型按岗位名称、岗位职责、岗位能力三个维度计算候选相似度。',
    difference_summary: '数据治理基础相近，但机器人数据链路和 VLA 闭环不同。',
    caveat: '模型相似度只辅助召回与解释，最终结论需要人工审核。',
    fact_ids: ['fact_similarity_selection', 'fact_added_skill_skill_076'],
  },
}
