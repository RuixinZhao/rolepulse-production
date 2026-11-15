<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  analyzeEnterpriseJd,
  generateTalentReport,
  getCandidateRankings,
  getEnterpriseCapabilityModel,
  saveEnterpriseCapabilityModel,
} from '@/api/enterprise'
import type { CandidateRanking, EnterpriseCapabilityModel, EnterpriseJdAnalysis, TalentReport } from '@/types/domain'

const rawJd = ref('负责机器人数据采集、ROS2 数据链路、VLA 评测集维护和仿真数据质量分析。')
const analyzing = ref(false)
const reportLoading = ref(false)
const analysis = ref<EnterpriseJdAnalysis>()
const candidates = ref<CandidateRanking[]>([])
const model = ref<EnterpriseCapabilityModel>()
const report = ref<TalentReport>()

const modelSkills = computed(() => [
  ...(model.value?.required_skills ?? []).map((item) => ({ ...item, type: '必备' })),
  ...(model.value?.optional_skills ?? []).map((item) => ({ ...item, type: '加分' })),
])

async function runJdAnalysis() {
  analyzing.value = true
  try {
    analysis.value = await analyzeEnterpriseJd(rawJd.value)
    ElMessage.success('企业 JD 已完成标准化分析')
  } finally {
    analyzing.value = false
  }
}

async function submitModelForReview() {
  if (!model.value) return
  model.value = await saveEnterpriseCapabilityModel(model.value)
  ElMessage.success('企业岗位能力模型已提交专家审核')
}

async function exportReport() {
  reportLoading.value = true
  try {
    report.value = await generateTalentReport()
    ElMessage.success('人才分析报告已生成，可进入后端导出接口')
  } finally {
    reportLoading.value = false
  }
}

onMounted(async () => {
  candidates.value = await getCandidateRankings()
  model.value = await getEnterpriseCapabilityModel()
})
</script>

<template>
  <div class="page-grid">
    <section class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">企业 HR / 人才管理工作台</h2>
          <p class="page-lead">
            覆盖岗位画像、新兴岗位趋势、岗位技能变化、企业 JD 上传与标准化分析、候选人匹配、能力差距、企业岗位能力模型和人才报告导出。
          </p>
        </div>
        <el-button type="primary" :loading="reportLoading" data-testid="export-talent-report" @click="exportReport">
          导出人才分析报告
        </el-button>
      </div>
      <div class="quick-actions">
        <RouterLink to="/talent-pool" class="action-card"><strong>人才库</strong><span>选择或上传简历，按岗位分析差距</span></RouterLink>
        <RouterLink :to="{ name: 'jobDetail', params: { jobId: 'role_001' } }" class="action-card" data-testid="enterprise-job-profile">
          <el-icon><DocumentChecked /></el-icon>
          <strong>查看岗位能力画像</strong>
          <span>岗位定义、职责、技能点和证据</span>
        </RouterLink>
        <RouterLink to="/emerging-roles" class="action-card">
          <el-icon><TrendCharts /></el-icon>
          <strong>查询新兴岗位趋势</strong>
          <span>涌现指数、增长率和来源独立性</span>
        </RouterLink>
        <RouterLink to="/evolution" class="action-card">
          <el-icon><Histogram /></el-icon>
          <strong>查看岗位技能变化</strong>
          <span>版本差分、权重变化和变化证据</span>
        </RouterLink>
        <RouterLink to="/data/ingestion" class="action-card">
          <el-icon><UploadFilled /></el-icon>
          <strong>上传企业 JD</strong>
          <span>文件接入、清洗去重和任务进度</span>
        </RouterLink>
      </div>
    </section>

    <div class="page-grid enterprise-grid">
      <section class="panel">
        <div class="panel-header">
          <h2 class="panel-title">企业 JD 标准化分析</h2>
          <el-button type="primary" :loading="analyzing" data-testid="analyze-enterprise-jd" @click="runJdAnalysis">
            分析 JD
          </el-button>
        </div>
        <el-input v-model="rawJd" type="textarea" :rows="7" placeholder="粘贴企业 JD 文本，或从数据接入中心上传后自动带入" />
        <article v-if="analysis" class="analysis-result" data-testid="enterprise-jd-analysis">
          <div class="panel-header">
            <div>
              <strong>{{ analysis.normalized_title }}</strong>
              <p class="muted">{{ analysis.industry }} · 标准化得分 {{ analysis.standardization_score }}%</p>
            </div>
            <el-tag :type="analysis.evidence_gate_status === '通过' ? 'success' : 'warning'">
              {{ analysis.evidence_gate_status }}
            </el-tag>
          </div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="核心职责">{{ analysis.responsibilities.join('、') }}</el-descriptions-item>
            <el-descriptions-item label="必备技能">{{ analysis.required_skills.join('、') }}</el-descriptions-item>
            <el-descriptions-item label="加分技能">{{ analysis.optional_skills.join('、') }}</el-descriptions-item>
            <el-descriptions-item label="重复风险">{{ analysis.duplicate_risk }}%</el-descriptions-item>
          </el-descriptions>
        </article>
      </section>

      <section class="panel">
        <h2 class="panel-title">候选人与岗位匹配</h2>
        <el-table :data="candidates" data-testid="enterprise-candidate-ranking">
          <el-table-column prop="name" label="候选人" width="110" />
          <el-table-column prop="current_title" label="当前定位" min-width="150" />
          <el-table-column label="匹配度" width="150">
            <template #default="{ row }: { row: CandidateRanking }">
              <el-progress :percentage="row.match_score" />
            </template>
          </el-table-column>
          <el-table-column label="关键差距" min-width="180">
            <template #default="{ row }: { row: CandidateRanking }">
              {{ row.critical_gaps.join('、') }}
            </template>
          </el-table-column>
          <el-table-column prop="privacy_status" label="隐私" width="90" />
        </el-table>
      </section>
    </div>

    <div class="page-grid enterprise-grid">
      <section class="panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">企业岗位能力模型</h2>
            <p class="muted">{{ model?.role_name }} · {{ model?.version }} · {{ model?.status }}</p>
          </div>
          <el-button type="primary" data-testid="submit-model-review" @click="submitModelForReview">
            提交专家审核
          </el-button>
        </div>
        <el-table :data="modelSkills">
          <el-table-column prop="name" label="能力项" />
          <el-table-column prop="type" label="类型" width="90" />
          <el-table-column label="权重" min-width="180">
            <template #default="{ row }">
              <el-slider v-model="row.weight" :min="0" :max="40" />
            </template>
          </el-table-column>
          <el-table-column prop="evidence" label="证据数" width="90" />
        </el-table>
      </section>

      <section class="panel">
        <h2 class="panel-title">报告导出预览</h2>
        <el-empty v-if="!report" description="点击右上角生成企业人才分析报告" />
        <template v-else>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="报告名称">{{ report.title }}</el-descriptions-item>
            <el-descriptions-item label="生成时间">{{ report.generated_at }}</el-descriptions-item>
            <el-descriptions-item label="状态">{{ report.export_status }}</el-descriptions-item>
          </el-descriptions>
          <div class="report-sections">
            <el-tag v-for="section in report.sections" :key="section" type="success">
              {{ section }}
            </el-tag>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.quick-actions {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.action-card {
  display: grid;
  gap: 8px;
  min-height: 132px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.action-card .el-icon {
  color: var(--color-primary);
  font-size: 22px;
}

.action-card span {
  color: var(--color-text-secondary);
  font-size: 13px;
}

.enterprise-grid {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
}

.analysis-result {
  margin-top: 14px;
}

.report-sections {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}
</style>
