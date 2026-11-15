<script setup lang="ts">
import type { Evidence } from '@/types/domain'

defineProps<{
  modelValue: boolean
  evidences: Evidence[]
  statusText?: string
}>()

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
</script>

<template>
  <el-drawer :model-value="modelValue" title="证据审计" size="430px" @update:model-value="emit('update:modelValue', $event)">
    <p v-if="statusText" role="status">{{ statusText }}</p>
    <div class="evidence-list">
      <article v-for="item in evidences" :key="item.id" class="panel evidence-card" :data-testid="`evidence-${item.id}`">
        <div class="panel-header">
          <h3 class="panel-title">{{ item.title }}</h3>
          <el-tag :type="item.stance === 'support' ? 'success' : item.stance === 'conflict' ? 'warning' : 'danger'">
            {{ item.evidence_type_label || (item.stance === 'support' ? '支持证据' : item.stance === 'conflict' ? '冲突证据' : '反对证据') }}
          </el-tag>
        </div>
        <p class="muted">{{ item.excerpt }}</p>
        <div v-if="item.match_dimensions" class="evidence-dimensions">
          <span>名称 {{ Math.round(item.match_dimensions.name * 100) }}%</span>
          <span>职责 {{ Math.round(item.match_dimensions.responsibility * 100) }}%</span>
          <span>能力 {{ Math.round(item.match_dimensions.capability * 100) }}%</span>
        </div>
        <details v-if="item.responsibilities?.length || item.requirements?.length" class="evidence-details">
          <summary>查看对应招聘职责与要求</summary>
          <h4>岗位职责</h4>
          <ol><li v-for="value in item.responsibilities" :key="value">{{ value }}</li></ol>
          <h4>招聘要求</h4>
          <ol><li v-for="value in item.requirements" :key="value">{{ value }}</li></ol>
          <h4 v-if="item.capabilities?.length">岗位能力</h4>
          <div><el-tag v-for="value in item.capabilities" :key="value" size="small" effect="plain">{{ value }}</el-tag></div>
        </details>
        <div class="evidence-meta">
          <span>{{ item.company }}</span>
          <span>{{ item.source }}</span>
          <span>{{ item.date }}</span>
          <span>{{ item.match_dimensions ? '招聘证据匹配度' : '置信度' }} {{ Math.round(item.confidence * 100) }}%</span>
          <a v-if="item.source_url" :href="item.source_url" target="_blank" rel="noreferrer">打开原始招聘页面</a>
        </div>
      </article>
    </div>
  </el-drawer>
</template>

<style scoped>
.evidence-list { display: grid; gap: 12px; }
.evidence-card { padding: 14px; }
.evidence-meta { display: flex; flex-wrap: wrap; gap: 8px; color: var(--color-text-secondary); font-size: 12px; }
.evidence-meta a { color: var(--color-primary); }
.evidence-dimensions { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; margin: 8px 0; }
.evidence-dimensions span { padding: 6px; border-radius: 6px; background: rgba(0, 108, 255, 0.06); color: var(--color-primary); font-size: 11px; text-align: center; }
.evidence-details { margin: 9px 0; color: var(--color-text-secondary); font-size: 12px; }
.evidence-details summary { cursor: pointer; color: var(--color-primary); font-weight: 600; }
.evidence-details h4 { margin: 9px 0 4px; }
.evidence-details ol { margin: 0; padding-left: 18px; line-height: 1.55; }
.evidence-details .el-tag { margin: 0 5px 5px 0; }
</style>
