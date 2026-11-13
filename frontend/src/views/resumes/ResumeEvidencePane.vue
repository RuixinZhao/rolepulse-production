<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { DocumentChecked, Location, WarningFilled } from '@element-plus/icons-vue'
import { groupBlocks, pageBreakBefore } from '@/features/resume/blockGroups'
import type { ResumeDiagnostic, ResumeTextBlock } from '@/types/domain'

const props = defineProps<{
  blocks: ResumeTextBlock[]
  diagnostics: ResumeDiagnostic[]
  unclassified: string[]
  activeBlockId: string | null
  highlightedBlockIds: string[]
  anchored: number
  items: number
  /** Rendered inside a drawer: drop the sticky panel chrome. */
  embedded?: boolean
}>()

const emit = defineEmits<{
  (event: 'select', blockId: string | null): void
  (event: 'classify', blockId: string, section: string): void
  (event: 'dismiss', blockId: string): void
}>()

const containerRef = ref<HTMLElement | null>(null)
const dismissed = ref<string[]>([])

const blockById = computed(() => new Map(props.blocks.map((block) => [block.block_id, block])))
const groups = computed(() => groupBlocks(props.blocks))
const highlighted = computed(() => new Set(props.highlightedBlockIds))
const unclassifiedBlocks = computed(() =>
  props.unclassified
    .filter((blockId) => !dismissed.value.includes(blockId))
    .map((blockId) => blockById.value.get(blockId))
    .filter((block): block is ResumeTextBlock => Boolean(block)),
)
const coverage = computed(() =>
  props.items === 0 ? 100 : Math.round((props.anchored / props.items) * 100),
)
const warningCount = computed(() => props.diagnostics.filter((item) => item.severity !== 'info').length)
const lowConfidence = (block: ResumeTextBlock) =>
  typeof block.confidence === 'number' && block.confidence < 0.7

watch(
  () => props.activeBlockId,
  async (blockId) => {
    if (!blockId) return
    await nextTick()
    const target = containerRef.value?.querySelector<HTMLElement>(`[data-block-id="${blockId}"]`)
    target?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  },
)

function dismiss(blockId: string) {
  dismissed.value = [...new Set([...dismissed.value, blockId])]
  emit('dismiss', blockId)
}
</script>

<template>
  <section class="panel source-panel" :class="{ embedded: props.embedded }" data-testid="resume-source-pane">
    <div class="panel-header">
      <div>
        <span class="section-kicker">SOURCE EVIDENCE</span>
        <h2 class="panel-title">原文证据</h2>
      </div>
      <div class="source-metrics">
        <span class="metric-pill">{{ blocks.length }} 块</span>
        <span class="metric-pill" :class="{ warning: coverage < 80 }">锚点 {{ coverage }}%</span>
        <span v-if="warningCount" class="metric-pill warning">{{ warningCount }} 条提示</span>
      </div>
    </div>

    <div v-if="diagnostics.length" class="diagnostic-list" data-testid="resume-diagnostics">
      <div
        v-for="diagnostic in diagnostics"
        :key="diagnostic.code + diagnostic.message"
        class="diagnostic-row"
        :class="diagnostic.severity"
      >
        <el-icon><WarningFilled /></el-icon>
        <span>{{ diagnostic.message }}</span>
      </div>
    </div>

    <div ref="containerRef" class="block-list" data-testid="resume-block-list">
      <section v-for="group in groups" :key="group.key" class="block-group">
        <header class="group-title">
          <span>{{ group.title }}</span>
          <small>{{ group.blocks.length }}</small>
        </header>
        <template v-for="(block, index) in group.blocks" :key="block.block_id">
          <div v-if="pageBreakBefore(group.blocks, index) !== null" class="page-sep">
            第 {{ (pageBreakBefore(group.blocks, index) ?? 0) + 1 }} 页
          </div>
          <button
            type="button"
            class="block-row"
            :class="{
              active: activeBlockId === block.block_id,
              highlight: highlighted.has(block.block_id),
              low: lowConfidence(block),
            }"
            :data-block-id="block.block_id"
            :data-testid="`resume-block-${block.block_id}`"
            @click="emit('select', activeBlockId === block.block_id ? null : block.block_id)"
          >
            <span class="block-line">{{ block.line }}</span>
            <span class="block-text">{{ block.text }}</span>
            <el-tag
              v-if="block.semantic_category"
              size="small"
              type="primary"
              effect="plain"
              :title="`语义分类置信度 ${Math.round((block.semantic_confidence ?? 0) * 100)}%`"
            >
              {{ block.semantic_category }}
            </el-tag>
            <span v-if="lowConfidence(block)" class="block-conf">{{ Math.round((block.confidence ?? 0) * 100) }}%</span>
            <el-icon v-if="activeBlockId === block.block_id" class="block-pin"><Location /></el-icon>
          </button>
        </template>
      </section>
      <el-empty v-if="!blocks.length" description="没有可展示的原文块" :image-size="48" />
    </div>

    <div v-if="unclassifiedBlocks.length" class="unclassified" data-testid="resume-unclassified">
      <div class="unclassified-header">
        <el-icon><DocumentChecked /></el-icon>
        <strong>未归类原文 {{ unclassifiedBlocks.length }} 段</strong>
        <small>解析未能判断归属，可手动归入，不会丢失内容</small>
      </div>
      <div v-for="block in unclassifiedBlocks" :key="`u-${block.block_id}`" class="unclassified-row">
        <p>{{ block.text }}</p>
        <div class="unclassified-actions">
          <el-dropdown trigger="click" @command="(section: string) => emit('classify', block.block_id, section)">
            <el-button size="small" text type="primary" :data-testid="`classify-${block.block_id}`">
              归入章节
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="项目经历">项目经历</el-dropdown-item>
                <el-dropdown-item command="教育经历">教育经历</el-dropdown-item>
                <el-dropdown-item command="技能">技能</el-dropdown-item>
                <el-dropdown-item command="其他经历">其他经历</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-button size="small" text :data-testid="`dismiss-${block.block_id}`" @click="dismiss(block.block_id)">
            忽略
          </el-button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.source-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 420px;
  max-height: calc(100vh - 220px);
  position: sticky;
  top: 16px;
}
.source-panel.embedded {
  position: static;
  max-height: none;
  min-height: 0;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
}
.panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.section-kicker {
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
}
.panel-title {
  margin: 4px 0 0;
  font-size: 16px;
}
.source-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.metric-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(0, 108, 255, 0.08);
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 600;
}
.metric-pill.warning {
  background: rgba(247, 144, 9, 0.12);
  color: #b54708;
}
.diagnostic-list {
  display: grid;
  gap: 6px;
}
.diagnostic-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 6px;
  background: rgba(0, 108, 255, 0.05);
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.diagnostic-row.warning {
  background: rgba(247, 144, 9, 0.1);
  color: #93370d;
}
.diagnostic-row.error {
  background: rgba(240, 68, 56, 0.1);
  color: #b42318;
}
.block-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #fbfcfe;
}
.block-group + .block-group { border-top: 1px solid var(--color-border); }
.group-title {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 12px;
  background: #f1f5fb;
  color: var(--color-text-primary);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.group-title small {
  color: var(--color-text-secondary);
  font-weight: 500;
}
.page-sep {
  padding: 4px 12px;
  color: var(--color-text-secondary);
  font-size: 10px;
  text-align: center;
  background: rgba(230, 234, 242, 0.5);
}
.block-row {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto auto auto;
  gap: 8px;
  align-items: start;
  width: 100%;
  padding: 7px 10px;
  border: 0;
  border-bottom: 1px solid rgba(230, 234, 242, 0.7);
  background: transparent;
  text-align: left;
  font-size: 13px;
  line-height: 1.5;
  color: var(--color-text-primary);
  cursor: pointer;
  transition: background 0.15s ease;
}
.block-row:hover {
  background: rgba(0, 108, 255, 0.05);
}
.block-row.highlight {
  background: rgba(0, 185, 239, 0.12);
}
.block-row.active {
  background: rgba(0, 108, 255, 0.14);
  box-shadow: inset 3px 0 0 var(--color-primary);
}
.block-row.low .block-line {
  color: #b54708;
}
.block-line {
  color: var(--color-text-secondary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  padding-top: 2px;
}
.block-text {
  white-space: pre-wrap;
  word-break: break-word;
}
.block-conf {
  padding: 0 5px;
  border-radius: 4px;
  background: rgba(247, 144, 9, 0.16);
  color: #93370d;
  font-size: 10px;
  align-self: center;
}
.block-pin {
  color: var(--color-primary);
  align-self: center;
}
.unclassified {
  border: 1px dashed rgba(115, 87, 255, 0.35);
  border-radius: 8px;
  padding: 10px;
  background: rgba(115, 87, 255, 0.04);
}
.unclassified-header {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--color-text-primary);
  font-size: 12px;
}
.unclassified-header small {
  color: var(--color-text-secondary);
}
.unclassified-row {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(230, 234, 242, 0.9);
}
.unclassified-row p {
  margin: 0 0 4px;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.unclassified-actions {
  display: flex;
  gap: 4px;
}
</style>
