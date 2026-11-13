<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { DataBoard, Tickets, UploadFilled } from '@element-plus/icons-vue'
import { useAppStore } from '@/stores/app'
import { workspaceCopy as text } from './copy'

defineProps<{ inHero?: boolean }>()

const route = useRoute()
const appStore = useAppStore()
const isAdmin = computed(() => appStore.activeRole === 'admin')
const isIngestion = computed(() => route.name === 'ingestion' || route.name === 'llmUpdate')
const isTasks = computed(() => route.name === 'dataTasks' || route.name === 'dataProvenance')
</script>

<template>
  <nav
    class="workspace-nav"
    :class="{ 'in-hero': inHero }"
    :aria-label="text.navigation"
  >
    <RouterLink
      v-if="isAdmin"
      :to="{ name: 'dataCenter' }"
      class="workspace-link"
      :aria-current="route.name === 'dataCenter' ? 'page' : undefined"
      data-testid="data-tab-overview"
    >
      <el-icon aria-hidden="true">
        <DataBoard />
      </el-icon>
      {{ text.overview }}
    </RouterLink>
    <RouterLink
      :to="{ name: 'ingestion' }"
      class="workspace-link"
      :aria-current="isIngestion ? 'page' : undefined"
      data-testid="data-tab-ingestion"
    >
      <el-icon aria-hidden="true">
        <UploadFilled />
      </el-icon>
      {{ text.ingestion }}
    </RouterLink>
    <RouterLink
      :to="{ name: isAdmin ? 'dataProvenance' : 'dataTasks' }"
      class="workspace-link"
      :aria-current="isTasks ? 'page' : undefined"
      data-testid="data-tab-tasks"
    >
      <el-icon aria-hidden="true">
        <Tickets />
      </el-icon>
      {{ text.tasks }}
    </RouterLink>
  </nav>
</template>

<style scoped>
.workspace-nav {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: clamp(12px, 2vw, 26px);
}

.workspace-link {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 54px;
  margin-bottom: -1px;
  padding: 0 2px;
  border-bottom: 2px solid transparent;
  color: var(--color-text-secondary);
  font-weight: 650;
  white-space: nowrap;
}

.workspace-link .el-icon { font-size: 16px; }
.workspace-link:hover { color: var(--color-primary); }
.workspace-link[aria-current="page"] {
  border-bottom-color: var(--color-primary);
  color: var(--color-primary);
}

.workspace-link:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: -2px;
}

.in-hero {
  gap: 3px;
  padding: 4px;
  border: 1px solid rgba(108, 94, 164, .17);
  border-radius: 9px;
  background: rgba(255, 255, 255, .36);
}

.in-hero .workspace-link {
  flex: 1;
  justify-content: center;
  min-height: 38px;
  margin: 0;
  padding: 0 clamp(7px, 1vw, 12px);
  border: 0;
  border-radius: 6px;
  color: #445777;
  font-size: 13px;
}

.in-hero .workspace-link:hover { background: rgba(255, 255, 255, .52); }
.in-hero .workspace-link[aria-current="page"] {
  color: #2852a6;
  background: rgba(255, 255, 255, .82);
  box-shadow: 0 1px 4px rgba(83, 63, 146, .1);
}

@media (max-width: 680px) {
  .workspace-link { min-height: 48px; }
  .in-hero .workspace-link { gap: 4px; }
  .in-hero .el-icon { font-size: 14px; }
}
</style>
