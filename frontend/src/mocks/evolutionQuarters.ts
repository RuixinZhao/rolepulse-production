import type { EvolutionScopeQuery } from '@/api/evolution'
import type { EvolutionQuarterWorkspace, EvolutionQuarter } from '@/types/domain'
import { evolutionDiffs, evolutionEvents, evolutionSegmentComparisons, versionComparisonResult } from './mockData'

const periods: EvolutionQuarter[] = [
  { id: '2026-Q1', start: '2026-01-01', end: '2026-03-31', jd_count: 5, company_count: 2, source_count: 1 },
  { id: '2026-Q2', start: '2026-04-01', end: '2026-06-30', jd_count: 24, company_count: 8, source_count: 4 },
  { id: '2026-Q3', start: '2026-07-01', end: '2026-09-30', jd_count: 30, company_count: 10, source_count: 5 },
  { id: '2026-Q4', start: '2026-10-01', end: '2026-11-14', jd_count: 0, company_count: 0, source_count: 0 },
].map(item => ({ ...item, label: item.id.replace('-', ' '), observable_jd_count: item.jd_count }))

export function mockQuarterWorkspace(query: EvolutionScopeQuery & { skill_id?: string }): EvolutionQuarterWorkspace {
  const current = periods.find(item => item.id === query.current_period) ?? periods[2]
  const previous = periods.find(item => item.id === query.previous_period) ?? periods.filter(item => item.id < current.id && item.jd_count > 0).at(-1)
  const sufficient = previous === periods[1] && current === periods[2]
  const series = evolutionDiffs.map(diff => ({
    skill_id: diff.skill_id, skill: diff.skill, points: periods.map((q, index) => {
      const weight = [0.2, diff.weight_before, diff.weight_after, null][index]
      return { period: q.label, weight, jd_count: q.jd_count, evidence_count: Math.round((weight ?? 0) * q.jd_count) }
    }),
  }))
  const skills = series.map((s, index) => {
    const old = s.points.find(p => p.period === previous?.label)
    const now = s.points.find(p => p.period === current.label)
    return { skill_id: s.skill_id, skill: s.skill, previous_rate: old?.weight ?? null, current_rate: now?.weight ?? null,
      delta: old?.weight != null && now?.weight != null ? now.weight - old.weight : null,
      previous_mentions: old?.evidence_count ?? 0, current_mentions: now?.evidence_count ?? 0,
      change_kind: sufficient ? evolutionDiffs[index].change_kind : null }
  })
  const sample = (q: EvolutionQuarter | undefined) => ({ jd_count: q?.jd_count ?? 0, effective_jd_count: q?.jd_count ?? 0,
    company_count: q?.company_count ?? 0, source_count: q?.source_count ?? 0, period: q ? q.start + ' ~ ' + q.end : '—' })
  const prevSample = sample(previous)
  const curSample = sample(current)
  const summary = sufficient ? '两个季度的样本覆盖达到技能变化判断门槛。' : '样本覆盖有限，可查看已观测技能的提及率。'
  const selected = series.filter(s => !query.skill_id || query.skill_id === 'all' || s.skill_id === query.skill_id)
  const annualSeries = selected.map(s => ({
    ...s, points: [{ period: '2026', jd_count: 59, evidence_count: s.points.reduce((n, p) => n + p.evidence_count, 0),
      weight: s.points.reduce((sum, p) => sum + (p.weight ?? 0) * p.jd_count, 0) / 59 }],
  }))
  return { periods, skill_options: skills, annual_trend: { skill_id: query.skill_id ?? 'all', skill: selected[0]?.skill ?? '', granularity: 'year', unit: '提及率',
    previous_weight: null, current_weight: null, delta: null, series: annualSeries, points: annualSeries[0]?.points ?? [] }, calendar_period: '2026-Q4', year_only_jd_count: 0,
    previous_period: previous?.id ?? null, current_period: current.id, skills,
    comparison: { ...versionComparisonResult, role_id: query.job_id, previous_version: previous?.label ?? '—', current_version: current.label,
      previous_sample: prevSample, current_sample: curSample, summary,
      sample_assessment: { sufficient, level: sufficient ? 'high' : 'low', message: summary, current_to_previous_ratio: prevSample.jd_count ? curSample.jd_count / prevSample.jd_count : null } },
    diffs: sufficient ? evolutionDiffs : [], events: sufficient ? evolutionEvents : [],
    trend: { skill_id: query.skill_id ?? 'all', skill: selected[0]?.skill ?? '', granularity: 'quarter', unit: '提及率',
      previous_weight: null, current_weight: null, delta: null, series: selected, points: selected[0]?.points ?? [] },
    segments: [{ ...evolutionSegmentComparisons[0], previous_period: prevSample.period, current_period: curSample.period,
      evidence_count: curSample.jd_count, company_count: curSample.company_count, growth_rate: prevSample.jd_count ? curSample.jd_count / prevSample.jd_count - 1 : null }] }
}
