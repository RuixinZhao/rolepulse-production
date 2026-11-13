<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheck, ArrowRight, WarningFilled } from '@element-plus/icons-vue'
import type { ResumeReviewSummary } from '@/types/domain'

const props = defineProps<{
  summary: ResumeReviewSummary
  confirmed: boolean
  canConfirm: boolean
}>()

const emit = defineEmits<{
  (event: 'confirm'): void
  (event: 'matching'): void
  (event: 'another'): void
}>()

const coverage = computed(() =>
  props.summary.items === 0
    ? 100
    : Math.round((props.summary.anchored / props.summary.items) * 100),
)
const confirmedCount = computed(
  () =>
    props.summary.skills.confirmed +
    props.summary.projects.confirmed +
    props.summary.education.confirmed +
    (props.summary.experience?.confirmed ?? 0),
)
const total = computed(() => props.summary.items)
const needsEvidence = computed(
  () => props.summary.skills.needs_evidence + props.summary.skills.pending,
)
</script>

<template>
  <div class="audit-bar" data-testid="resume-audit-bar">
    <div class="audit-metrics">
      <span class="audit-stat">
        <strong>{{ confirmedCount }}/{{ total }}</strong> 已确认
      </span>
      <span class="audit-stat" :class="{ warn: needsEvidence > 0 }">
        <el-icon v-if="needsEvidence"><WarningFilled /></el-icon>
        {{ needsEvidence }} 项证据不足
      </span>
      <span class="audit-stat">未归类 {{ summary.unclassified }}</span>
      <span class="audit-stat" :class="{ warn: coverage < 80 }">锚点覆盖 {{ coverage }}%</span>
      <span v-if="needsEvidence" class="audit-note">证据不足的技能将在人岗匹配中自动降权</span>
    </div>
    <div class="audit-actions">
      <el-button v-if="!confirmed" type="primary" :disabled="!canConfirm" data-testid="confirm-resume-profile" @click="emit('confirm')">
        <el-icon><CircleCheck /></el-icon>
        确认画像
      </el-button>
      <template v-else>
        <el-button type="success" data-testid="go-to-matching" @click="emit('matching')">
          进入人岗匹配
          <el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
        <el-button plain data-testid="upload-another-resume" @click="emit('another')">上传另一份</el-button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.audit-bar {
  position: sticky;
  bottom: 0;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  padding: 10px 14px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(6px);
  box-shadow: 0 -6px 18px rgba(23, 43, 77, 0.06);
}
.audit-metrics {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  color: var(--color-text-secondary);
  font-size: 12px;
}
.audit-stat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.audit-stat strong {
  color: var(--color-text-primary);
  font-size: 13px;
}
.audit-stat.warn {
  color: #b54708;
}
.audit-note {
  color: var(--color-text-secondary);
  font-size: 11px;
  opacity: 0.85;
}
.audit-actions {
  display: flex;
  gap: 8px;
}
</style>
