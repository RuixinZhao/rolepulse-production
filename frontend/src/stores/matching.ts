import { defineStore } from 'pinia'
import {
  createMatch,
  getMatchExplanation,
  getMatchGraphOverlay,
  listMatchingJobs,
  rankMatches,
  type CreateMatchPayload,
  type MatchExplanation,
  type RankMatchesPayload,
} from '@/api/matching'
import type { JobSearchParams } from '@/api/jobs'
import { useMock } from '@/api/client'
import type { JobSummary, MatchRanking, MatchResult } from '@/types/domain'

export const useMatchingStore = defineStore('matching', {
  state: () => ({
    resumeId: useMock ? 'resume_001' : '',
    jobId: 'role_001',
    result: null as MatchResult | null,
    explanation: null as MatchExplanation | null,
    graphOverlay: null as { nodes: unknown[]; edges: unknown[] } | null,
    ranking: null as MatchRanking | null,
    jobs: [] as JobSummary[],
    selectedJob: null as JobSummary | null,
    jobsLoading: false,
    customMatchLoading: false,
    datasetScope: {
      industries: ['智能制造', '人工智能'],
      regions: [],
      include_emerging_roles: true,
      include_knowledge_graph: true,
      include_historical_benchmarks: true,
    },
    loading: false,
  }),
  actions: {
    setResumeId(resumeId: string) {
      this.resumeId = resumeId
    },
    setJobId(jobId: string) {
      this.jobId = jobId
    },
    selectJob(job: JobSummary) {
      this.selectedJob = job
      this.jobId = job.id
      this.result = null
      this.explanation = null
      this.graphOverlay = null
    },
    clearResumeContext() {
      this.resumeId = ''
      this.result = null
      this.explanation = null
      this.graphOverlay = null
      this.ranking = null
      this.selectedJob = null
      this.loading = false
      this.customMatchLoading = false
    },
    async searchJobs(filters: JobSearchParams = {}) {
      this.jobsLoading = true
      try {
        const jobs = await listMatchingJobs()
        const keyword = filters.keyword?.trim().toLocaleLowerCase()
        this.jobs = jobs.filter((job) => {
          const matchesKeyword = !keyword || job.name.toLocaleLowerCase().includes(keyword)
          const matchesStage = !filters.stage || job.stage === filters.stage
          return matchesKeyword && matchesStage && job.status === 'active'
        })
        return this.jobs
      } finally {
        this.jobsLoading = false
      }
    },
    async runRanking(payload?: Partial<RankMatchesPayload>) {
      this.loading = true
      this.result = null
      this.explanation = null
      this.graphOverlay = null
      try {
        this.ranking = await rankMatches({
          resume_id: payload?.resume_id ?? this.resumeId,
          target_level: payload?.target_level,
          industry: payload?.industry,
          region: payload?.region,
          dataset_scope: payload?.dataset_scope ?? this.datasetScope,
          limit: payload?.limit ?? 6,
        })
        return this.ranking
      } finally {
        this.loading = false
      }
    },
    async run(payload?: Partial<CreateMatchPayload>) {
      this.customMatchLoading = true
      try {
        this.result = await createMatch({
          resume_id: payload?.resume_id ?? this.resumeId,
          job_id: payload?.job_id ?? this.jobId,
          job_version_id: payload?.job_version_id,
          target_level: payload?.target_level,
          industry: payload?.industry,
          region: payload?.region,
          dataset_scope: payload?.dataset_scope ?? this.datasetScope,
        })
        const [explanation, graphOverlay] = await Promise.all([
          getMatchExplanation(this.result.match_id),
          getMatchGraphOverlay(this.result.match_id),
        ])
        this.explanation = explanation
        this.graphOverlay = graphOverlay
        return this.result
      } finally {
        this.customMatchLoading = false
      }
    },
  },
})
