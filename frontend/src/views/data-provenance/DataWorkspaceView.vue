<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useTaskStore } from '@/stores/task'
import DataWorkspaceTabs from './DataWorkspaceTabs.vue'
import { workspaceCopy as text } from './copy'

const route = useRoute()
const taskStore = useTaskStore()
const isOverview = computed(() => route.name === 'dataCenter')
const isIngestion = computed(() => route.name === 'ingestion' || route.name === 'llmUpdate')


</script>

<template>
  <div
    class="workspace"
    data-testid="data-workspace"
  >
    <header
      v-if="!isOverview"
      class="workspace-header"
    >
      <DataWorkspaceTabs />
      <nav
        v-if="isIngestion"
        class="ingestion-nav"
        :aria-label="text.ingestionModes"
      >
        <RouterLink
          :to="{ name: 'ingestion' }"
          :aria-current="route.name === 'ingestion' ? 'page' : undefined"
          class="mode-link"
          data-testid="data-mode-upload"
        >
          {{ text.upload }}
        </RouterLink>
        <RouterLink
          :to="{ name: 'llmUpdate' }"
          :aria-current="route.name === 'llmUpdate' ? 'page' : undefined"
          class="mode-link"
          data-testid="data-mode-crawl"
        >
          {{ text.crawl }}
        </RouterLink>
      </nav>
    </header>
    <RouterView v-slot="{ Component }">
      <KeepAlive :include="['IngestionView', 'LlmUpdateView']">
        <component
          :is="Component"
          @task-progress="taskStore.trackWorkspaceTask"
        >
          <template
            v-if="isOverview"
            #navigation
          >
            <DataWorkspaceTabs in-hero />
          </template>
        </component>
      </KeepAlive>
    </RouterView>
  </div>
</template>

<style scoped>
.workspace {
  min-width: 0;
}

.workspace-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  column-gap: 16px;
  min-width: 0;
  padding-inline: clamp(12px, 2.5vw, 34px);
  background: #fff;
  border: 1px solid var(--color-border);
  border-radius: 8px 8px 0 0;
}

.ingestion-nav {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
  margin: 8px 0;
  padding: 3px;
  border: 1px solid var(--color-border);
  border-radius: 7px;
  background: #f4f7fb;
}

.mode-link {
  display: inline-flex;
  align-items: center;
  color: var(--color-text-secondary);
  white-space: nowrap;
  justify-content: center;
  min-height: 32px;
  padding: 0 12px;
  border-radius: 5px;
  font-size: 13px;
  font-weight: 600;
}

.mode-link[aria-current="page"] {
  color: var(--color-primary);
  background: #fff;
  box-shadow: 0 1px 3px rgba(48, 72, 118, .12);
}

.mode-link:hover { color: var(--color-primary); }

.mode-link:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: -2px;
}

.workspace :deep(.workspace-intro) {
  border-top: 0;
  border-radius: 0 0 8px 8px;
  border-inline-color: var(--color-border);
}

@media (max-width: 680px) {
  .workspace-header { padding-inline: 12px; }
  .ingestion-nav { flex-basis: 100%; }
  .mode-link { flex: 1; min-height: 36px; }
}
</style>
