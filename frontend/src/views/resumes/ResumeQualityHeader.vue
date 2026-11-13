<script setup lang="ts">
import { computed } from 'vue'
import { RefreshRight, Upload } from '@element-plus/icons-vue'
import { qualityScore, ratio } from '@/features/resume/quality'
import type { ResumeReviewSummary } from '@/types/domain'

const props = defineProps<{
  filename: string
  summary: ResumeReviewSummary
  basicsPending: number
  skillsNeedingEvidence: number
  lowConfidence: number
  confirmed: boolean
}>()

const emit = defineEmits<{
  reparse: []
  another: []
}>()

const coverage = computed(() => ratio(props.summary.anchored, props.summary.items))
const confirmedCount = computed(
  () => props.summary.skills.confirmed + props.summary.projects.confirmed + props.summary.education.confirmed,
)
const reviewProgress = computed(() => ratio(confirmedCount.value, props.summary.items))
const score = computed(() =>
  qualityScore({
    anchorCoverage: coverage.value,
    reviewProgress: reviewProgress.value,
    unclassified: props.summary.unclassified,
    blocks: props.summary.blocks,
  }),
)
const pendingText = computed(() => {
  const parts: string[] = []
  if (props.basicsPending) parts.push(`${props.basicsPending} 项基本信息待确认`)
  if (props.skillsNeedingEvidence) parts.push(`${props.skillsNeedingEvidence} 项技能缺项目佐证`)
  if (props.summary.unclassified) parts.push(`${props.summary.unclassified} 段未归类`)
  if (props.lowConfidence) parts.push(`${props.lowConfidence} 行低置信识别`)
  return parts.join(' · ')
})
</script>

<template>
  <section class="panel quality-header" data-testid="resume-quality-header">
    <div class="quality-main">
      <div class="quality-title">
        <span class="section-kicker">RESUME REVIEW</span>
        <h2>{{ confirmed ? '简历画像已确认' : '简历解析完成' }}</h2>
        <p>{{ filename || '当前简历' }}<span v-if="pendingText"> · {{ pendingText }}</span><span v-else> · 全部处理完成</span></p>
      </div>
      <div class="quality-score">
        <strong>{{ score }}</strong>
        <span>质量分</span>
      </div>
    </div>

    <div class="quality-bars">
      <div class="bar-block">
        <div class="bar-label"><span>证据锚点覆盖</span><strong>{{ coverage }}%</strong></div>
        <div class="bar"><span class="anchor" :style="{ width: `${coverage}%` }" /></div>
      </div>
      <div class="bar-block">
        <div class="bar-label"><span>逐项确认</span><strong>{{ confirmedCount }}/{{ summary.items }}</strong></div>
        <div class="bar"><span class="confirm" :style="{ width: `${reviewProgress}%` }" /></div>
      </div>
      <div class="header-actions">
        <el-button size="small" plain data-testid="reparse-resume" @click="emit('reparse')">
          <el-icon><RefreshRight /></el-icon>
          重新解析
        </el-button>
        <el-button size="small" plain data-testid="upload-another-resume" @click="emit('another')">
          <el-icon><Upload /></el-icon>
          换一份
        </el-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.quality-header {
  display: grid;
  gap: 12px;
  padding: 16px 20px;
}
.quality-main {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.section-kicker { color: var(--color-primary); font-size: 11px; font-weight: 700; }
.quality-title h2 { margin: 4px 0 0; font-size: 20px; }
.quality-title p {
  margin: 4px 0 0;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.quality-score {
  display: grid;
  justify-items: center;
  min-width: 84px;
  padding: 6px 12px;
  border: 1px solid rgba(0, 108, 255, 0.2);
  border-radius: 10px;
  background: rgba(0, 108, 255, 0.05);
}
.quality-score strong {
  color: var(--color-primary);
  font-size: 28px;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.quality-score span { color: var(--color-text-secondary); font-size: 11px; }
.quality-bars {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) minmax(180px, 1fr) auto;
  gap: 18px;
  align-items: end;
}
.bar-label {
  display: flex;
  justify-content: space-between;
  color: var(--color-text-secondary);
  font-size: 12px;
  margin-bottom: 6px;
}
.bar-label strong { color: var(--color-text-primary); }
.bar {
  height: 6px;
  border-radius: 999px;
  background: rgba(230, 234, 242, 0.9);
  overflow: hidden;
}
.bar span { display: block; height: 100%; border-radius: inherit; }
.bar .anchor { background: linear-gradient(90deg, #006cff, #00b9ef); }
.bar .confirm { background: linear-gradient(90deg, #16b364, #5fd39b); }
.header-actions { display: flex; gap: 8px; }
@media (max-width: 900px) {
  .quality-bars { grid-template-columns: 1fr; }
  .header-actions { justify-content: flex-start; }
}
</style>
