<script setup lang="ts">
import { computed, ref } from 'vue'
import { CircleCheck, CircleClose, DocumentChecked, Location } from '@element-plus/icons-vue'
import type {
  EvidenceGrade,
  EvidenceStrengthAnalysis,
  EvidenceVerificationStatus,
  ResumeEvidenceItem,
} from '@/types/domain'

const props = withDefaults(defineProps<{
  skillName: string
  evidenceId: string
  evidenceText?: string
  evidenceItems?: ResumeEvidenceItem[]
  analysis?: EvidenceStrengthAnalysis
  enableLocate?: boolean
}>(), {
  evidenceText: '',
  evidenceItems: () => [],
  analysis: undefined,
  enableLocate: false,
})

const emit = defineEmits<{
  locate: [evidence: ResumeEvidenceItem]
}>()

const popoverVisible = ref(false)
const drawerVisible = ref(false)

const fallbackAnalysis: EvidenceStrengthAnalysis = {
  grade: props.evidenceText ? 'C' : 'D',
  support_level: props.evidenceText ? 'weak' : 'unsupported',
  verification_status: 'unverified',
  summary: props.evidenceText
    ? '存在简历描述，但尚未形成可定位的项目证据'
    : '当前没有可用于支持这项技能的证据',
  agreement: 'rules_only',
  rule_result: { grade: props.evidenceText ? 'C' : 'D', checks: [], version: 'legacy' },
  model_result: { status: 'unavailable' },
}

const primaryAnalysis = computed(
  () => props.analysis ?? props.evidenceItems[0]?.strength_analysis ?? fallbackAnalysis,
)
const evidenceCount = computed(() => props.evidenceItems.length || (props.evidenceText ? 1 : 0))
const locatableEvidence = computed(
  () => props.evidenceItems.find((item) => item.project_id && item.source_location),
)

const gradeTone: Record<EvidenceGrade, string> = {
  S: 'verified',
  A: 'strong',
  B: 'medium',
  C: 'weak',
  D: 'unsupported',
  R: 'review',
}
const supportLabel = {
  strong: '强支持',
  medium: '中支持',
  weak: '弱支持',
  unsupported: '不支持',
  review: '待复核',
}
const verificationLabel: Record<EvidenceVerificationStatus, string> = {
  self_reported: '简历自述',
  user_confirmed: '用户确认',
  expert_confirmed: '专家确认',
  external_verified: '外部验证',
  unverified: '未验证',
}

function showDrawer() {
  popoverVisible.value = false
  drawerVisible.value = true
}

function locateEvidence() {
  if (!locatableEvidence.value) return
  drawerVisible.value = false
  emit('locate', locatableEvidence.value)
}
</script>

<template>
  <el-popover
    v-model:visible="popoverVisible"
    trigger="click"
    placement="bottom-start"
    :width="360"
    popper-class="evidence-popover"
  >
    <template #reference>
      <button
        type="button"
        class="evidence-trigger"
        :class="`is-${gradeTone[primaryAnalysis.grade]}`"
        :data-testid="`evidence-trigger-${evidenceId}`"
        :aria-label="`查看 ${skillName} 的证据分析`"
      >
        <el-icon><DocumentChecked /></el-icon>
        <strong>{{ primaryAnalysis.grade }}级</strong>
        <span>{{ evidenceCount }}条</span>
      </button>
    </template>

    <div class="evidence-preview" :data-testid="`evidence-preview-${evidenceId}`">
      <div class="preview-heading">
        <span class="grade-mark" :class="`is-${gradeTone[primaryAnalysis.grade]}`">
          {{ primaryAnalysis.grade }}
        </span>
        <div>
          <strong>{{ supportLabel[primaryAnalysis.support_level] }}</strong>
          <span>{{ verificationLabel[primaryAnalysis.verification_status] }}</span>
        </div>
      </div>
      <p>{{ primaryAnalysis.summary }}</p>
      <div class="analysis-source">
        <span>规则 {{ primaryAnalysis.rule_result.grade }}级</span>
        <span v-if="primaryAnalysis.model_result.status === 'available'">模型已参与</span>
        <span v-else>规则分析</span>
      </div>
      <el-button
        type="primary"
        text
        :data-testid="`evidence-detail-${evidenceId}`"
        @click="showDrawer"
      >
        查看完整分析
      </el-button>
    </div>
  </el-popover>

  <el-drawer
    v-model="drawerVisible"
    append-to-body
    direction="rtl"
    size="min(520px, 92vw)"
    class="evidence-drawer"
    :title="`${skillName} · 证据分析`"
  >
    <div
      class="drawer-summary"
      :data-testid="`evidence-drawer-${evidenceId}`"
    >
      <span class="grade-mark is-large" :class="`is-${gradeTone[primaryAnalysis.grade]}`">
        {{ primaryAnalysis.grade }}
      </span>
      <div>
        <h3>{{ supportLabel[primaryAnalysis.support_level] }}</h3>
        <p>{{ primaryAnalysis.summary }}</p>
      </div>
    </div>

    <div
      class="evidence-matrix"
      :data-testid="`evidence-matrix-${evidenceId}`"
    >
      <div>
        <span>支持力度</span>
        <strong>{{ supportLabel[primaryAnalysis.support_level] }}</strong>
      </div>
      <div>
        <span>可信状态</span>
        <strong>{{ verificationLabel[primaryAnalysis.verification_status] }}</strong>
      </div>
      <div>
        <span>规则结论</span>
        <strong>{{ primaryAnalysis.rule_result.grade }}级</strong>
      </div>
      <div>
        <span>规则与模型</span>
        <strong>{{ primaryAnalysis.agreement === 'needs_review' ? '存在分歧' : primaryAnalysis.model_result.status === 'available' ? '结论一致' : '模型未启用' }}</strong>
      </div>
    </div>

    <section class="analysis-section">
      <h4>判断依据</h4>
      <div class="rule-list">
        <div v-for="check in primaryAnalysis.rule_result.checks" :key="check.key" class="rule-row">
          <el-icon :class="check.met ? 'check-pass' : 'check-miss'">
            <CircleCheck v-if="check.met" />
            <CircleClose v-else />
          </el-icon>
          <span>{{ check.label }}</span>
        </div>
      </div>
      <p v-if="!primaryAnalysis.rule_result.checks.length" class="empty-note">暂无结构化规则明细</p>
    </section>

    <section v-if="primaryAnalysis.model_result.status === 'available'" class="analysis-section">
      <h4>大模型语义判断</h4>
      <p>{{ primaryAnalysis.model_result.summary || '模型判断与规则结论一致。' }}</p>
      <span class="version-note">{{ primaryAnalysis.model_result.version }}</span>
    </section>

    <section class="analysis-section">
      <h4>项目原文</h4>
      <div v-if="evidenceItems.length" class="evidence-records">
        <article
          v-for="item in evidenceItems"
          :key="item.id"
          class="evidence-record"
          :data-testid="`evidence-record-${item.id}`"
        >
          <div class="record-heading">
            <strong>{{ item.project_name || item.source_section || '简历原文' }}</strong>
            <span v-if="item.source_location?.page">第 {{ item.source_location.page }} 页</span>
            <span v-else-if="item.source_location?.line">第 {{ item.source_location.line }} 行</span>
          </div>
          <blockquote>{{ item.description }}</blockquote>
        </article>
      </div>
      <blockquote v-else-if="evidenceText">{{ evidenceText }}</blockquote>
      <p v-else class="empty-note">尚未找到对应的项目经验。</p>
    </section>

    <template #footer>
      <el-button
        v-if="enableLocate"
        :disabled="!locatableEvidence"
        :data-testid="`evidence-locate-${evidenceId}`"
        @click="locateEvidence"
      >
        <el-icon><Location /></el-icon>
        定位简历原文
      </el-button>
      <el-button type="primary" @click="drawerVisible = false">完成查看</el-button>
    </template>
  </el-drawer>
</template>

<style scoped>
.evidence-trigger {
  min-width: 88px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0 9px;
  border: 1px solid rgba(26, 209, 255, 0.28);
  border-radius: 6px;
  background: rgba(26, 209, 255, 0.08);
  color: #005bd8;
  cursor: pointer;
  font: inherit;
  transition: border-color 180ms ease, background 180ms ease;
}

.evidence-trigger:hover,
.evidence-trigger:focus-visible {
  border-color: var(--color-primary);
  background: rgba(26, 209, 255, 0.14);
  outline: none;
}

.evidence-trigger span { color: var(--color-text-secondary); font-size: 12px; }
.evidence-trigger.is-weak,
.evidence-trigger.is-review { border-color: rgba(255, 159, 67, 0.36); background: rgba(255, 159, 67, 0.08); }
.evidence-trigger.is-unsupported { border-color: rgba(255, 91, 110, 0.34); background: rgba(255, 91, 110, 0.08); }

.evidence-preview { padding: 4px; }
.preview-heading { display: flex; align-items: center; gap: 12px; }
.preview-heading div { display: grid; gap: 3px; }
.preview-heading span { color: var(--color-text-secondary); font-size: 12px; }
.evidence-preview p { margin: 14px 0 10px; color: var(--color-text-secondary); line-height: 1.65; }
.analysis-source { display: flex; gap: 8px; margin-bottom: 4px; }
.analysis-source span { padding: 3px 7px; border-radius: 4px; background: #f2f6fb; color: var(--color-text-secondary); font-size: 12px; }

.grade-mark {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  border: 1px solid currentColor;
  border-radius: 6px;
  color: var(--color-primary);
  font-size: 18px;
  font-weight: 800;
  background: rgba(26, 209, 255, 0.08);
}
.grade-mark.is-large { width: 58px; height: 58px; font-size: 26px; }
.grade-mark.is-verified,
.grade-mark.is-strong { color: var(--color-success); background: rgba(28, 209, 98, 0.08); }
.grade-mark.is-medium,
.grade-mark.is-weak,
.grade-mark.is-review { color: var(--color-warning); background: rgba(255, 159, 67, 0.08); }
.grade-mark.is-unsupported { color: var(--color-danger); background: rgba(255, 91, 110, 0.08); }

.drawer-summary { display: flex; align-items: center; gap: 16px; padding-bottom: 18px; border-bottom: 1px solid var(--color-border); }
.drawer-summary h3 { margin: 0 0 5px; font-size: 18px; }
.drawer-summary p { margin: 0; color: var(--color-text-secondary); line-height: 1.6; }
.evidence-matrix { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 18px 0; border: 1px solid var(--color-border); border-radius: 6px; overflow: hidden; }
.evidence-matrix div { display: grid; gap: 5px; min-height: 72px; padding: 12px; border-right: 1px solid var(--color-border); border-bottom: 1px solid var(--color-border); }
.evidence-matrix div:nth-child(2n) { border-right: 0; }
.evidence-matrix div:nth-last-child(-n + 2) { border-bottom: 0; }
.evidence-matrix span,
.version-note { color: var(--color-text-secondary); font-size: 12px; }
.analysis-section { padding: 18px 0; border-top: 1px solid var(--color-border); }
.analysis-section h4 { margin: 0 0 12px; font-size: 14px; }
.analysis-section p { color: var(--color-text-secondary); line-height: 1.7; }
.rule-list { display: grid; gap: 9px; }
.rule-row { display: flex; align-items: center; gap: 8px; color: var(--color-text-secondary); }
.check-pass { color: var(--color-success); }
.check-miss { color: #687283; }
.evidence-records { display: grid; gap: 12px; }
.evidence-record { padding: 0 0 12px; border-bottom: 1px solid var(--color-border); }
.record-heading { display: flex; justify-content: space-between; gap: 10px; color: var(--color-text-secondary); font-size: 12px; }
.record-heading strong { color: var(--color-text-primary); font-size: 14px; }
blockquote { margin: 10px 0 0; padding: 10px 12px; border-left: 2px solid var(--color-primary); background: #f8fafc; color: #475467; line-height: 1.7; }
.empty-note { color: var(--color-text-secondary); }

@media (max-width: 560px) {
  .evidence-matrix { grid-template-columns: minmax(0, 1fr); }
  .evidence-matrix div { border-right: 0; }
  .evidence-matrix div:nth-last-child(2) { border-bottom: 1px solid var(--color-border); }
}
</style>
