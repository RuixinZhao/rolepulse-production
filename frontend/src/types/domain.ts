import type { StorageReceipt } from './dataProvenance'

export interface Metric {
  label: string
  value: number | string
  unit?: string
  trend?: string
  tone?: 'primary' | 'success' | 'warning' | 'danger'
}

export interface TrendPoint {
  date: string
  value: number
  series?: string
}

export interface Evidence {
  id: string
  title: string
  source: string
  company: string
  date: string
  excerpt: string
  stance: 'support' | 'against' | 'conflict'
  confidence: number
  role_id?: string
  source_url?: string | null
  date_status?: 'valid' | 'future' | 'missing' | 'invalid'
  evidence_type?: 'same_title_direct' | 'responsibility_related' | 'capability_related' | 'against_or_conflict'
  evidence_type_label?: string
  association_type?: 'direct_title' | 'title_and_capability' | 'capability_related'
  match_dimensions?: { name: number; responsibility: number; capability: number }
  responsibilities?: string[]
  years?: number | null
  requirements?: string[]
  capabilities?: string[]
}

export interface EmergingRole {
  id: string
  name: string
  stage?: 'seed' | 'emerging' | 'scaling' | 'mature'
  emergence_index?: number
  confidence?: number
  first_seen_at?: string
  last_observed_at?: string | null
  company_count: number
  source_count: number
  effective_jd_count: number
  growth_rate?: number
  novelty?: number
  evidence_match_score?: number
  core_skills: string[]
  most_similar_job?: { id: string; name: string; similarity: number }
  audit_status?: 'pending' | 'approved' | 'rejected'
  recruitment_summary?: EmergingRoleRecruitmentSummary
}

export interface EmergingRoleRecruitmentSummary {
  scope: 'direct_evidence' | 'related_evidence' | 'no_evidence'
  scope_label: string
  first_observed_at: string | null
  last_observed_at: string | null
  company_count: number
  undisclosed_company_jd_count: number
  jd_count: number
  source_count: number
  average_match_score: number
  future_date_count: number
  missing_date_count: number
  recent_180d_count: number
  previous_180d_count: number
  growth_rate: number | null
  metric_note: string
  direct_jd_count: number
  related_jd_count: number
  company_names: string[]
  evidence_gap: string | null
}

export interface EmergingRoleRecruitmentPosting {
  id: string
  title: string
  normalized_title: string
  company: string
  source: string
  source_domain: string | null
  source_url: string | null
  published_at: string | null
  date_status: 'valid' | 'future' | 'missing' | 'invalid'
  city: string | null
  salary: string | null
  normalized_salary: string | null
  education: string | null
  normalized_education: string | null
  experience: string | null
  experience_label: string | null
  recruitment_type: string | null
  industry: string | null
  responsibilities: string[]
  requirements: string[]
  capabilities: string[]
  excerpt: string
  raw_text: string
  association_type: 'direct_title' | 'title_and_capability' | 'capability_related'
  match_score: number
  match_dimensions: { name: number; responsibility: number; capability: number }
  quality_score: number | null
  compliance_status: string | null
}

export interface EmergingRoleRecruitmentEvidence {
  schema_version: 'emerging-role-recruitment-evidence.v2'
  role_id: string
  role_name: string
  company_count: number
  undisclosed_company_jd_count: number
  jd_count: number
  direct_jd_count: number
  related_jd_count: number
  evidence_gap: string | null
  statistics: Omit<EmergingRoleRecruitmentSummary, 'undisclosed_company_jd_count' | 'direct_jd_count' | 'related_jd_count' | 'company_names' | 'evidence_gap'>
  companies: Array<{
    name: string
    jd_count: number
    first_published_at: string | null
    latest_published_at: string | null
    source_count: number
    average_match_score: number
    association_types: EmergingRoleRecruitmentPosting['association_type'][]
    posting_ids: string[]
  }>
  job_postings: EmergingRoleRecruitmentPosting[]
  matching_policy: string
}

export interface EmergingRoleAgentFeature {
  id: string
  name: string
  evidence_ids: string[]
  baseline_ref?: string
}

export interface EmergingRoleResponsibilityChange {
  id: string
  name: string
  change_type: 'added' | 'specialized' | 'shared'
  baseline_name: string | null
  similarity: number
  evidence_ids: string[]
  baseline_refs: string[]
}

export interface EmergingRoleAgentAnalysis {
  schema_version: 'emerging-role-agent.v3'
  analysis_id: string
  candidate_id: string
  generated_at: string
  agent: {
    name: string
    provider: 'iflytek_spark' | 'deepseek'
    model: string
    mode: 'spark_similarity' | 'deterministic_fallback'
    prompt_sha256: string
    retrieval: {
      method: string
      namespace: string
      top_k: number
      documents: Array<{
        document_id: string
        role_id: string
        role_name: string
        role_name_text: string
        definition: string
        responsibilities: Array<{ id: string; name: string; description: string; evidence_ids: string[] }>
        capabilities: Array<{
          id: string
          name: string
          aliases: string[]
          category: string
          required_level: number | null
          requirement_type: 'required' | 'optional' | null
          weight: number | null
        }>
        evidence_refs: Array<{ id: string; source_ref: string; company: string | null; observed_at: string }>
        source_ref: string
        candidate_generation_score: number
        candidate_generation_dimensions: { name: number; responsibility: number; capability: number }
      }>
    }
    hallucination_guard: {
      passed: boolean
      rejected_reason: string | null
      policy: string
    }
  }
  comparison: {
    baseline_role: {
      id: string
      name: string
      definition: string
      graph_id: string
      version: number
      status: 'draft' | 'published'
      evidence_refs: string[]
    } | null
    candidate_role: { id: string; name: string; definition: string; profile_source: string; temporal_source: string }
    similarity_analysis: {
      method: string
      overall_formula: string
      minimum_similar_role_score: number
      selected_document_id: string | null
      candidates: Array<{
        document_id: string
        role_name: string
        name_similarity: number
        responsibility_similarity: number
        capability_similarity: number
        overall_similarity: number
        judgement: string
        selected: boolean
      }>
      dimensions: Array<{
        key: 'name' | 'responsibility' | 'capability'
        label: string
        similarity: number
        exact_match: boolean
        status: 'same' | 'similar' | 'different'
        candidate_values: string[]
        baseline_values: string[]
      }>
    }
    classification: {
      status: 'rename_only' | 'single_dimension_change' | 'no_similar_role' | 'similar_existing_role' | 'substantive_change'
      is_new_role: boolean | null
      review_required: boolean
      decision_tags: string[]
      model_judgement: string
      verdict: string
    }
    skills: { added: EmergingRoleAgentFeature[]; shared: EmergingRoleAgentFeature[] }
    responsibilities: EmergingRoleResponsibilityChange[]
    newness: {
      capability: { status: string; score: number; basis: string }
      time: { status: string; first_seen_at: string | null; last_seen_at: string | null; growth_rate: number | null; basis: string }
      primary_signal: 'capability' | 'time' | 'title' | 'hybrid'
      verdict: string
    }
  }
  facts: Array<{
    id: string
    type: string
    text: string
    evidence_ids: string[]
    knowledge_refs: string[]
  }>
  narrative: {
    headline: string
    summary: string
    difference_summary: string
    caveat: string
    fact_ids: string[]
  }
}

export interface RolePrototypeEvidenceQuote {
  source_document_id: string
  quote: string
}

export interface RolePrototypeFeature {
  text: string
  evidence: RolePrototypeEvidenceQuote[]
}

export interface PrototypeDefinition {
  role_name: string
  summary: string
  core_responsibilities: string[]
  required_skills: string[]
  preferred_skills: string[]
  industry_scenarios: string[]
}

export type PrototypeDefinitionField = keyof PrototypeDefinition

export interface PrototypeDefinitionMeta {
  version: number
  manual_fields: PrototypeDefinitionField[]
  updated_at: string | null
  source_changed: boolean
}

export interface PrototypeDefinitionRevision {
  version: number
  action: 'human_edit' | 'source_refresh'
  actor_name: string | null
  created_at: string
  definition: PrototypeDefinition
}

export interface RolePrototype {
  id: string
  suggested_name: string
  name_kind: 'explicit' | 'model_suggested'
  stage: 'prototype_candidate'
  review_status: 'pending' | 'approved' | 'rejected'
  first_observed_at: string | null
  last_observed_at: string | null
  independent_evidence_count: number
  responsibilities: RolePrototypeFeature[]
  capabilities: RolePrototypeFeature[]
  scenarios: RolePrototypeFeature[]
  evidences: Array<{
    source_document_id: string
    source_name: string
    source_domain: string
    source_url: string
    observed_at: string
    title: string
  }>
  rag_analysis: EmergingRoleAgentAnalysis
  why_prototype: string
  definition?: PrototypeDefinition
  definition_meta?: PrototypeDefinitionMeta
  unclassified_skills?: RolePrototypeFeature[]
}

export interface ArchivedPrototypeDefinition {
  id: string
  source_candidate_id: string
  definition: PrototypeDefinition
  version: number
  updated_at: string
}

export interface RolePrototypeReport {
  schema_version: 'role-prototype-radar.v1'
  generated_at: string | null
  evidence_task_id: string | null
  status: 'empty' | 'ready'
  items: RolePrototype[]
  observations?: Array<{
    suggested_name: string
    stage: 'baseline_gap'
    origin_count: number
    responsibilities: RolePrototypeFeature[]
    capabilities: RolePrototypeFeature[]
    scenarios: RolePrototypeFeature[]
    sources: Array<{ title: string; url: string; published_at?: string | null }>
  }>
  audit: {
    collection: { raw: number; accepted: number; duplicates: number; noise: number }
    extracted_candidate_count: number
    accepted_prototype_count: number
    rejected_count: number
    rejected: Array<{ candidate: string; reason: string }>
    prompt_sha256: string | null
    model: string | null
    extraction_mode?: 'spark' | 'spark_with_verified_cross_source_templates' | 'reviewed_issue_and_pr_titles_with_deepseek_rag'
    policy: string
  }
}

export interface RolePrototypeDiscoveryTask {
  task_id: string
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  stage: string
  progress: number
  message: string
  result: RolePrototypeReport | null
  error: string | null
  created_at: string
  updated_at: string
}

export interface RolePrototypeKeywordSuggestions {
  generated_at: string
  window: { recent_start: string; observation_date: string }
  basis: string
  items: Array<{
    keyword: string
    search_query: string
    recent_180d_count: number
    previous_180d_count: number
    growth_rate: number | null
    evidence_ids: string[]
  }>
}

export interface Skill {
  id: string
  name: string
  category: string
  skill_type: 'concept' | 'skill_point' | 'tool' | 'framework' | 'methodology'
  tech_stack: string
  parent_skill?: string
  prerequisites: string[]
  related_tools: string[]
  importance: number
  is_must: boolean
  frequency: number
  growth_rate: number
  confidence: number
  evidence_count: number
}

export interface JobDetail {
  id: string
  name: string
  status: string
  stage: string
  confidence: number
  first_seen_at: string
  updated_at: string
  company_count: number
  jd_count: number
  current_version: string
  audit_status: string
  definition: string
  responsibilities: string[]
  skills: Skill[]
  tech_stacks: Array<{
    name: string
    coverage: number
    required_count: number
    missing_count: number
    status: 'complete' | 'partial' | 'weak'
  }>
  evidences: Evidence[]
  temporal_summary?: EvolutionTemporalSummary
}

export interface JobSummary {
  id: string
  name: string
  status: string
  stage: string
  confidence: number
  current_version: string
  company_count: number
  jd_count: number
  updated_at: string
  audit_status: string
}

export interface JobVersionSummary {
  id: string
  label: string
  period: string
  status: 'draft' | 'active' | 'retired'
  published_at: string
  confidence: number
  evidence_count: number
  active_skill_count: number
  must_skill_count: number
  optional_skill_count: number
}

export type GraphNodeType =
  | 'domain'
  | 'industry'
  | 'job_family'
  | 'job'
  | 'job_version'
  | 'responsibility'
  | 'skill'
  | 'skill_point'
  | 'tool'
  | 'framework'
  | 'course'
  | 'project'
  | 'certificate'
  | 'evidence'
  | 'tech_event'

export interface GraphNode {
  id: string
  name: string
  type: GraphNodeType
  confidence: number
  importance: number
  layer: 'market' | 'role' | 'capability' | 'learning' | 'evidence'
  tech_stack?: string
  level?: 'foundation' | 'intermediate' | 'advanced'
  evidence_count?: number
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  type: string
  confidence: number
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface ResumeProfileQuality {
  status: string
  degraded?: boolean
  unverified_skill_count?: number
  skill_count?: number
  extraction_method?: string
}

export interface ResumeEducation {
  start_date?: string | null
  end_date?: string | null
  school?: string | null
  school_tags?: string[]
  major?: string | null
  degree_level?: string | null
  degree_label?: string | null
  /** Legacy API fields kept while historical parsed profiles are migrated. */
  degree?: string | null
  university?: string | null
  confidence?: number
  evidence?: string
  source_location?: { line?: number | null; page?: number | null }
  /** Evidence anchors: block ids in ``ResumeProfile.blocks``. */
  evidence_refs?: string[]
  evidence_quote?: string
  review_status?: ResumeReviewStatus
}

export interface ResumeWorkExperience {
  id?: string
  company?: string | null
  title?: string | null
  start_date?: string | null
  end_date?: string | null
  description?: string | null
  responsibilities?: string[]
  years?: number | null
  confidence?: number
  source?: string
  evidence?: string
  evidence_refs?: string[]
  evidence_quote?: string
  review_status?: ResumeReviewStatus
}

/** One visual line of the uploaded document, addressable by a stable id. */
export interface ResumeTextBlock {
  block_id: string
  line: number
  text: string
  page_index?: number | null
  bbox?: number[] | null
  confidence?: number | null
  kind?: string
  semantic_category?: string
  semantic_confidence?: number
}

export interface ResumeDiagnostic {
  code: string
  severity: 'error' | 'warning' | 'info'
  message: string
  block_ids?: string[]
}

export type ResumeReviewStatus = 'extracted' | 'confirmed' | 'needs_evidence' | 'rejected'

export interface ResumeReviewSummary {
  blocks: number
  items: number
  anchored: number
  unclassified: number
  skills: {
    total: number
    confirmed: number
    needs_evidence: number
    pending: number
    rejected: number
  }
  projects: { total: number; confirmed: number }
  education: { total: number; confirmed: number }
  experience?: { total: number; confirmed: number }
}

export interface ResumeProfile {
  id: string
  name: string
  title: string
  parse_progress: number
  confirmed: boolean
  revision: number
  basics: Array<{
    key?: string
    label: string
    value: string
    status?: 'extracted' | 'missing'
    confidence: number
    source?: string
    block_id?: string | null
  }>
  basic_info: Record<string, unknown>
  education: ResumeEducation[]
  experience: ResumeWorkExperience[]
  skills: ResumeSkill[]
  projects: ResumeProject[]
  tools: string[]
  certificates: Array<Record<string, unknown>>
  industries: string[]
  extraction_method: string
  /** Evidence blocks and the diagnostics derived from them. */
  blocks?: ResumeTextBlock[]
  diagnostics?: ResumeDiagnostic[]
  unclassified?: string[]
  review_summary?: ResumeReviewSummary
  quality?: ResumeProfileQuality
}

export type EvidenceGrade = 'S' | 'A' | 'B' | 'C' | 'D' | 'R'
export type EvidenceSupportLevel = 'strong' | 'medium' | 'weak' | 'unsupported' | 'review'
export type EvidenceVerificationStatus = 'self_reported' | 'user_confirmed' | 'expert_confirmed' | 'external_verified' | 'unverified'
export type ResumeSkillReviewStatus = 'pending' | 'confirmed' | 'needs_evidence' | 'rejected'
export type ResumeSkillProficiency = 'aware' | 'familiar' | 'expert'

export interface EvidenceRuleCheck {
  key: string
  label: string
  met: boolean
}

export interface EvidenceStrengthAnalysis {
  grade: EvidenceGrade
  support_level: EvidenceSupportLevel
  verification_status: EvidenceVerificationStatus
  summary: string
  agreement: 'consistent' | 'rules_only' | 'needs_review'
  internal_weight?: number
  rule_result: {
    grade: EvidenceGrade
    checks: EvidenceRuleCheck[]
    version: string
  }
  model_result: {
    status: 'available' | 'unavailable'
    support?: 'direct' | 'partial' | 'indirect' | 'unsupported' | null
    contribution?: 'clear' | 'shared' | 'unclear' | null
    outcome?: 'verified' | 'specific' | 'none' | null
    summary?: string | null
    version?: string | null
  }
}

export interface ResumeEvidenceItem {
  id: string
  project_id?: string | null
  project_name?: string | null
  description: string
  source_section?: string
  source_location?: { line?: number | null; page?: number | null }
  /** Source block this sentence was taken from. */
  block_id?: string | null
  verification_status: EvidenceVerificationStatus
  strength_analysis?: EvidenceStrengthAnalysis
}

export interface ResumeProject {
  id?: string
  name: string
  role: string
  evidence: string
  confidence: number
  start_date?: string | null
  end_date?: string | null
  technologies?: string[]
  description?: string | null
  responsibilities?: string[]
  candidate?: boolean
  source?: string
  source_section?: string
  source_location?: { line?: number | null; end_line?: number | null; page?: number | null }
  evidence_refs?: string[]
  evidence_quote?: string
  review_status?: ResumeReviewStatus
}

export interface ResumeSkillEvidenceGroups {
  resume_evidence: ResumeEvidenceItem[]
  project_evidence: ResumeEvidenceItem[]
}

export interface ResumeSkill {
  id?: string
  skill_id?: string
  /** Stable category from the skill catalog. */
  category?: string
  /** Stable first-level directory used by the resume skills view. */
  directory_category?: string
  original_mentions?: string[]
  extraction_source?: 'rules' | 'user'
  review_status?: ResumeSkillReviewStatus
  level_basis?: 'self_reported' | 'evidence_inferred' | 'mention_inferred' | 'unknown'
  name: string
  proficiency?: ResumeSkillProficiency | string | null
  level: string | null
  years: number | null
  last_used: string | null
  confidence: number
  evidence_strength: number
  evidence: string
  status: 'confirmed' | 'pending' | 'low_confidence' | 'needs_evidence' | 'rejected'
  alignment_status?: 'matched' | 'candidate' | 'unmatched'
  evidence_grade?: EvidenceGrade
  support_level?: EvidenceSupportLevel
  verification_status?: EvidenceVerificationStatus
  evidence_analysis?: EvidenceStrengthAnalysis
  evidence_items?: ResumeEvidenceItem[]
  evidence_groups?: ResumeSkillEvidenceGroups
  /** Source blocks that back this skill, newest extraction first. */
  evidence_refs?: string[]
  evidence_quote?: string
}

export interface MatchResult {
  match_id: string
  job_id?: string
  job_version_id?: string
  job_name?: string
  score: number
  dimensions: Record<string, number>
  matched_skills: MatchSkill[]
  partial_skills: MatchSkill[]
  missing_skills: MatchSkill[]
  insufficient_evidence_skills: MatchSkill[]
  critical_gaps: string[]
  transferable_skills: MatchSkill[]
  risks: string[]
  recommendations: string[]
  dataset_context?: MatchDatasetContext
  benchmark_summary?: MatchBenchmarkSummary
}

export interface MatchRankingItem {
  rank: number
  job_id: string
  job_name: string
  job_version_id: string
  score: number
  hard_gate_passed: boolean
  matched_skill_count: number
  critical_gap_count: number
  top_strength: string
}

export interface MatchRanking {
  resume_id: string
  algorithm_version: string
  evaluated_job_count: number
  items: MatchRankingItem[]
}

export interface MatchDatasetContext {
  scope: {
    industries: string[]
    regions: string[]
    include_emerging_roles: boolean
    include_knowledge_graph: boolean
    include_historical_benchmarks: boolean
  }
  source_summary: Array<{ dataset: string; label: string; count: number }>
  selected_knowledge_graphs: Array<{
    graph_id: string
    role_name: string
    skill_count: number
    evidence_count: number
  }>
  job_dataset_count: number
}

export interface MatchBenchmarkSummary {
  same_job_match_count: number
  all_match_count: number
  same_job_average_score: number | null
  score_percentile_in_same_job: number | null
}

export interface MatchSkill {
  skill_id?: string
  name: string
  requirement: 'required' | 'optional'
  level_required: string
  user_level?: string
  evidence: string
  priority: 'high' | 'medium' | 'low'
  graph_node_id: string
  evidence_grade?: EvidenceGrade
  verification_status?: EvidenceVerificationStatus
  evidence_analysis?: EvidenceStrengthAnalysis
  evidence_items?: ResumeEvidenceItem[]
  dataset_sources?: string[]
  graph_evidence_count?: number
}

export type EvolutionChangeKind = 'add' | 'enhance' | 'decrease' | 'remove' | 'rename' | 'migrate'
export type EvolutionEvidenceStatus = 'verified' | 'inferred' | 'expert'
export type EvolutionImpactLevel = 'low' | 'medium' | 'high'

export interface EvolutionVersion {
  id: string
  label: string
  period: string
  published_at: string
  status: 'draft' | 'active' | 'retired'
  confidence: number
  evidence_count: number
  active_skill_count: number
  must_skill_count: number
  optional_skill_count: number
}

export interface EvolutionWindowSummary {
  label?: string
  start: string | null
  end: string | null
  raw_jd_count: number
  effective_jd_count: number
  company_count: number
  source_count: number
  skills: Record<string, {
    skill_id: string
    name: string
    weight: number
    frequency: number
    company_count: number
    source_count: number
    evidence_count: number
    evidence_ids: string[]
  }>
}

export interface EvolutionTemporalSummary {
  available: boolean
  current_window_available: boolean
  algorithm_version: string
  source: string
  role_name: string
  window_days: number
  anchor_date: string | null
  matched_record_count: number
  quarantined_missing_date_count: number
  observation_date_fallback_count: number
  previous: EvolutionWindowSummary
  current: EvolutionWindowSummary
  adaptive_granularity: 'week' | 'month' | 'year'
  adaptive: EvolutionWindowSummary[]
  weekly: EvolutionWindowSummary[]
  monthly: EvolutionWindowSummary[]
  quarterly: EvolutionWindowSummary[]
  yearly: EvolutionWindowSummary[]
  growth_rate: number | null
  changes: Array<Record<string, unknown>>
  metric_note: string
}

export interface EvolutionTimelinePoint {
  version_id: string
  label: string
  period: string
  total_score: number | null
  evidence_count: number | null
  structure_change_index: number | null
  sample_confidence: number | null
  confidence_level: 'high' | 'medium' | 'low' | 'none'
  jd_count: number
  effective_jd_count: number
  company_count: number
  source_count: number
  skill_coverage_rate: number
  change_count: number
  must_skill_count: number
  optional_skill_count: number
  status_migration_count: number
}

export interface EvolutionDiffItem {
  id: string
  skill: string
  skill_id: string
  change_kind: EvolutionChangeKind
  change_label: string
  description: string
  weight_before: number
  weight_after: number
  importance_before: number
  importance_after: number
  evidence_count: number
  confidence: number
  evidence_status: EvolutionEvidenceStatus
  related_event_id?: string
  impact: EvolutionImpactLevel
}

export interface EvolutionEvent {
  id: string
  title: string
  summary: string
  category: string
  change_kind: EvolutionChangeKind
  confidence: number
  evidence_count: number
  created_at: string
  impact_score: number
  status_migration: string
  is_inferred: boolean
}

export interface EvolutionEventCause {
  id: string
  kind: 'fact' | 'inference' | 'expert'
  title: string
  description: string
  evidence_count: number
  confidence: number
  evidence_ids: string[]
}

export interface EvolutionQuarter {
  id: string
  label: string
  start: string
  end: string
  jd_count: number
  observable_jd_count: number
  company_count: number
  source_count: number
}

export interface QuarterSkillObservation {
  skill_id: string
  skill: string
  previous_rate: number | null
  current_rate: number | null
  delta: number | null
  previous_mentions: number | null
  current_mentions: number | null
  change_kind: EvolutionChangeKind | null
}

export interface EvolutionQuarterWorkspace {
  recommended_comparison?: boolean
  shared_evidence?: boolean
  annual_trend: EvolutionSkillTrend
  skill_options: { skill_id: string; skill: string }[]
  calendar_period: string
  year_only_jd_count: number
  periods: EvolutionQuarter[]
  previous_period: string | null
  current_period: string | null
  comparison: VersionComparisonResult
  skills: QuarterSkillObservation[]
  diffs: EvolutionDiffItem[]
  events: EvolutionEvent[]
  trend: EvolutionSkillTrend
  segments: EvolutionSegmentComparison[]
}

export interface EvolutionSkillTrendPoint {
  period: string
  range?: string
  jd_count?: number
  weight: number | null
  evidence_count: number
  note?: string | null
}

export interface EvolutionSkillTrendSeries {
  skill_id: string
  skill: string
  points: EvolutionSkillTrendPoint[]
}

export interface EvolutionSkillTrend {
  skill_id: string
  skill: string
  unit: string
  previous_weight: number | null
  current_weight: number | null
  delta: number | null
  points: EvolutionSkillTrendPoint[]
  granularity?: 'auto' | 'week' | 'month' | 'quarter' | 'year'
  series?: EvolutionSkillTrendSeries[]
}

export interface EvolutionLineageNode {
  id: string
  label: string
  type: 'role' | 'version' | 'window' | 'change' | 'evidence'
  period: string
  description?: string
}

export interface EvolutionLineageEdge {
  id: string
  source: string
  target: string
  type: 'EVOLVED_FROM' | 'SPLIT_FROM' | 'MERGED_FROM' | 'SUPPORTED_BY'
  label?: string
  confidence: number
}

export interface EvolutionLineage {
  nodes: EvolutionLineageNode[]
  edges: EvolutionLineageEdge[]
}

export interface EvolutionSegmentComparison {
  segment: string
  region: string
  industry: string
  previous_period: string
  current_period: string
  growth_rate: number | null
  company_count: number
  evidence_count: number
  highlight: string
}

export interface EvolutionReportSection {
  id: string
  title: string
  content: string
  bullets: string[]
}

export interface EvolutionReport {
  id: string
  title: string
  status: 'draft' | 'ready' | 'failed'
  generated_at: string
  summary: string
  highlights: string[]
  sections: EvolutionReportSection[]
  key_findings: string[]
  evidence_notes: string[]
  action_items: string[]
  evidence_count: number
  export_status: 'queued' | 'ready' | 'downloaded'
}

export interface EvolutionAiInsight {
  id: string
  title: string
  content: string
  severity: 'info' | 'warning' | 'critical'
  evidence_ids: string[]
}

export interface EvolutionAiRecommendation {
  id: string
  title: string
  owner: 'expert' | 'backend' | 'frontend' | 'hr' | 'candidate'
  priority: 'P0' | 'P1' | 'P2'
  action: string
}

export interface EvolutionAiAnalysis {
  id: string
  provider: 'spark' | 'deepseek' | 'mock'
  model: string
  status: 'ready' | 'failed'
  generated_at: string
  scope_summary: string
  confidence: number
  evidence_count: number
  executive_opinion: string
  insights: EvolutionAiInsight[]
  risks: string[]
  recommendations: EvolutionAiRecommendation[]
  review_required: boolean
  disclaimer: string
}

export interface VersionComparisonResult {
  comparison_id: string
  role_id: string
  previous_version: string
  current_version: string
  previous_score: number
  current_score: number
  delta: number
  impacted_skills: string[]
  critical_changes: string[]
  suggestions: string[]
  evidence_count: number
  sample_assessment?: {
    sufficient: boolean
    level: 'low' | 'medium' | 'high'
    message: string
    current_to_previous_ratio: number | null
  }
  previous_sample?: VersionComparisonSample
  current_sample?: VersionComparisonSample
  change_counts?: Record<'add' | 'enhance' | 'decrease' | 'remove', number>
  summary?: string
}

export interface VersionComparisonSample {
  observation_only_count?: number
  year_only_excluded_count?: number
  observable_jd_count?: number
  jd_count: number
  effective_jd_count: number
  company_count: number
  source_count: number
  period: string
}

export interface PathPlanStep {
  week: string
  goal: string
  skills: string[]
  project: string
  impact: number
  dependencies: string[]
  estimated_hours?: number
  difficulty?: number
  resource_title?: string
  resource_provider?: string
  resource_type?: string
}

export type LearningGuideTarget = Pick<SkillSimulation, 'skill' | 'skill_id' | 'estimated_hours'>

export interface SkillSimulation {
  skill_id?: string
  skill: string
  before_score: number
  after_score: number
  delta: number
  covered_roles: number
  time_cost: string
  difficulty: '低' | '中' | '高'
  estimated_hours?: number
}

export interface LearningGuideStage {
  title: string
  duration: string
  hours: number
  learning_content: string[]
  resources: LearningGuideResource[]
  practice_task: string
  stage_deliverables: string[]
  acceptance_criteria: string[]
}

export interface LearningGuideResource {
  title: string
  provider: string
  type: string
  url?: string
}

export interface LearningGuide {
  skill: string
  skill_id: string
  provider: 'catalog' | 'mock'
  model: string
  total_hours: number
  learning_goal: string
  stages: LearningGuideStage[]
  recommended_courses?: LearningGuideCourse[]
  final_deliverables: string[]
  disclaimer: string
  review_status?: 'curated' | 'parameterized' | 'needs_review'
  applicable_role?: string
  capability_family?: string
  generation_duration_ms?: number
}

export interface LearningGuideCourse {
  course_id: string
  title: string
  provider: string
  type: string
  reason: string
}

export interface AdjacentRole {
  id: string
  name: string
  distance: number
  match_score: number
  missing_core_skills: string[]
  migration_reason: string
}

export interface CareerPathPlan {
  role_responsibilities?: string[]
  skill_assessments?: Array<{ name: string; skill_id?: string; category: 'missing' | 'partial' | 'matched' | 'insufficient_evidence' }>
  plan_id: string
  resume_id: string
  job_id: string
  job_name: string
  plan_weeks: number
  hours_per_week: number
  budget_hours: number
  current_score: number
  projected_score: number
  predictions: Record<'4' | '8' | '12', number>
  steps: PathPlanStep[]
  simulations: SkillSimulation[]
  adjacent_jobs: AdjacentRole[]
  risks: string[]
  algorithm_version: string
  plan_goal?: 'close_gap' | 'interview' | 'career_transition'
  start_date?: string
}

export interface TaskItem {
  id: string
  name: string
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  progress: number
  created_at: string
  task_id?: string
  stage?: string
  message?: string
  updated_at?: string
  result?: {
    report_id?: string
    dataset_id?: string
    task_dir?: string
    raw_records_output_path?: string
    raw_output_path?: string
    normalized_output_path?: string
    cleaned_output_path?: string
    deduplicated_output_path?: string
    freshness_output_path?: string
    internal_governed_output_path?: string
    final_output_path?: string
    governed_output_path?: string
    knowledge_graph_output_path?: string
    knowledge_graph_output_paths?: string[]
    storage_receipt?: StorageReceipt
    report_output_path?: string
  }
}

export interface TaskEvent {
  id: string
  task_id: string
  stage: string
  progress: number
  message: string
  created_at: string
}

export interface TaskLogEntry {
  id: string
  task_id: string
  level: 'info' | 'warning' | 'error'
  message: string
  created_at: string
}

export interface CleaningReport {
  report_id?: string
  raw_count: number
  invalid_format_count: number
  exact_duplicate_count: number
  near_duplicate_count: number
  template_count: number
  expired_count: number
  soft_noise_count: number
  valid_count: number
  independent_evidence_cluster_count: number
  source_stats?: Array<{ source: string; valid_rate: number; total: number }>
}

export interface DatasetUploadResult {
  dataset_id: string
  filename: string
  file_type: string
  size: number
  created_at: string
  record_count?: number
  status?: string
}

export interface IngestionTaskResult {
  task_id: string
  status: TaskItem['status']
  total_records: number
  created_at: string
  report_id?: string
  dataset_id?: string
  result?: TaskItem['result']
}

export interface FileUploadState {
  progress: number
  uploading: boolean
  cancelling: boolean
  errorText: string
}

export type RoleApplicationStatus = 'draft' | 'submitted' | 'needs_evidence' | 'approved' | 'rejected'

export interface RoleApplicationSourceSnapshot {
  schema_version: 'role-application-radar-source.v1'
  captured_at: string
  candidate_id: string
  candidate: { id: string; name: string }
  recruitment_evidence: EmergingRoleRecruitmentEvidence
  analysis: EmergingRoleAgentAnalysis | null
  analysis_status: 'cached' | 'unavailable'
  note: string
}

export interface RoleApplication {
  id: string
  role_name: string
  applicant_company: string
  applicant_name: string
  industry: string
  scenario: string
  reason: string
  responsibilities: string[]
  tech_stacks: string[]
  skill_points: string[]
  evidence_summary: string
  evidence_count: number
  source_candidate_id?: string | null
  source_snapshot?: RoleApplicationSourceSnapshot | null
  status: RoleApplicationStatus
  submitted_at: string
  reviewer?: string
  review_note?: string
  graph_id?: string | null
}

export type ReviewStatus = 'pending' | 'deferred' | 'approved' | 'rejected'
export type ReviewType = 'emerging_role' | 'skill_change' | 'evidence_request' | 'new_role_application'

export interface ReviewItem {
  id: string
  title: string
  status: ReviewStatus
  priority: '高' | '中' | '低'
  evidence: number
  type: ReviewType
  source: string
  submitted_by: string
  submitted_at: string
  reviewer?: string
  graph_id?: string | null
}

export interface SystemService {
  name: string
  status: string
  latency: string
}

export interface DataSourceConfig {
  id: string
  name: string
  type: '招聘平台' | '企业官网' | '行业报告' | '技术社区' | '内部上传'
  status: '启用' | '暂停' | '异常'
  update_interval: string
  last_sync: string
  compliance: '已授权' | '待确认' | '受限'
}

export interface DuplicateGroup {
  id: string
  title: string
  duplicate_type: '完全重复' | '近重复' | '跨平台转载' | '模板复用'
  similarity: number
  records: number
  independent_weight: number
}

export interface ModelPromptConfig {
  id: string
  name: string
  type: '模型' | '提示词'
  version: string
  owner: string
  status: '生产中' | '灰度' | '待审核'
}

export interface GraphUpdateLog {
  id: string
  version: string
  summary: string
  operator: string
  created_at: string
  affected_relations: number
}

export interface AlgorithmVersion {
  id: string
  module: string
  version: string
  metric: string
  status: '当前' | '候选' | '回滚保留'
}

export interface AuditLog {
  id: string
  actor: string
  action: string
  target: string
  created_at: string
  risk: '低' | '中' | '高'
}

export interface PermissionUser {
  id: string
  name: string
  role: string
  scope: string
  status: '启用' | '停用'
}

export interface EnterpriseJdAnalysis {
  id: string
  role_name: string
  normalized_title: string
  industry: string
  required_skills: string[]
  optional_skills: string[]
  responsibilities: string[]
  standardization_score: number
  duplicate_risk: number
  evidence_gate_status: '通过' | '需补证' | '待确认'
}

export interface CandidateRanking {
  id: string
  name: string
  current_title: string
  match_score: number
  required_coverage: number
  evidence_strength: number
  critical_gaps: string[]
  transferable_skills: string[]
  privacy_status: '已脱敏' | '企业内部' | '本人已授权人才库'
}

export interface EnterpriseCapabilityModel {
  id: string
  role_name: string
  version: string
  industry: string
  required_skills: Array<{ name: string; weight: number; evidence: number }>
  optional_skills: Array<{ name: string; weight: number; evidence: number }>
  status: '草稿' | '待专家审核' | '已发布'
}

export interface TalentReport {
  id: string
  title: string
  generated_at: string
  sections: string[]
  export_status: '可导出' | '生成中'
}
