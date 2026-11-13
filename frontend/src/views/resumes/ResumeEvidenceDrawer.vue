<script setup lang="ts">
import { computed } from 'vue'
import ResumeEvidencePane from './ResumeEvidencePane.vue'
import type { ResumeDiagnostic, ResumeTextBlock } from '@/types/domain'

const props = defineProps<{
  modelValue: boolean
  blocks: ResumeTextBlock[]
  diagnostics: ResumeDiagnostic[]
  unclassified: string[]
  activeBlockId: string | null
  highlightedBlockIds: string[]
  anchored: number
  items: number
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  select: [blockId: string | null]
  classify: [blockId: string, section: string]
  dismiss: [blockId: string]
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const size = computed(() =>
  typeof window === 'undefined' ? '92vw' : window.innerWidth >= 1200 ? '560px' : '92vw',
)

function handleSelect(blockId: string | null) {
  emit('select', blockId)
}

function handleClassify(blockId: string, section: string) {
  emit('classify', blockId, section)
}

function handleDismiss(blockId: string) {
  emit('dismiss', blockId)
}
</script>

<template>
  <el-drawer
    v-model="visible"
    title="原文证据"
    :size="size"
    destroy-on-close
    class="resume-evidence-drawer"
    data-testid="resume-evidence-drawer"
  >
    <ResumeEvidencePane
      embedded
      :blocks="blocks"
      :diagnostics="diagnostics"
      :unclassified="unclassified"
      :active-block-id="activeBlockId"
      :highlighted-block-ids="highlightedBlockIds"
      :anchored="anchored"
      :items="items"
      @select="handleSelect"
      @classify="handleClassify"
      @dismiss="handleDismiss"
    />
  </el-drawer>
</template>

<style scoped>
:deep(.el-drawer__body) {
  padding: 0 16px 16px;
  overflow: hidden;
}
</style>
