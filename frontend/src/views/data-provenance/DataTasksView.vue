<script setup lang="ts">
import { computed } from 'vue'
import { useAppStore } from '@/stores/app'
import { useTaskStore } from '@/stores/task'
import { workspaceCopy as text } from './copy'

const appStore = useAppStore()
const taskStore = useTaskStore()
const tasks = computed(() => Object.values(taskStore.workspaceTasks))
</script>

<template>
  <div
    class="page-grid"
    data-testid="data-workspace-tasks"
  >
    <section class="panel workspace-intro recent-tasks">
      <h2 class="panel-title">
        {{ text.recentTasks }}
      </h2>
      <p
        v-if="!tasks.length"
        class="empty-tasks"
      >
        {{ text.emptyTasks }}
      </p>
      <ul
        v-else
        class="task-list"
      >
        <li
          v-for="task in tasks"
          :key="task.id"
          class="task-row"
          :data-testid="`data-workspace-task-${task.kind}`"
        >
          <strong>{{ text.taskKinds[task.kind] }}</strong>
          <span>{{ text.statuses[task.status] }}</span>
          <el-progress
            :percentage="task.progress"
            :status="task.status === 'failed' ? 'exception' : undefined"
          />
          <RouterLink
            :to="{ name: task.kind === 'upload' ? 'ingestion' : 'llmUpdate' }"
            class="task-link"
          >
            {{ text.taskDetails }}
          </RouterLink>
          <RouterLink
            v-if="appStore.activeRole === 'admin' && task.batchId"
            :to="{ name: 'dataProvenance', query: { batch: task.batchId } }"
            class="task-link"
          >
            {{ text.batchDetails }}
          </RouterLink>
        </li>
      </ul>
    </section>
    <RouterView />
  </div>
</template>

<style scoped>
.recent-tasks { padding: 16px; }
.empty-tasks { margin: 8px 0 0; color: var(--color-text-secondary); }
.task-list { display: grid; gap: 8px; margin: 12px 0 0; padding: 0; list-style: none; }
.task-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  align-items: center;
  padding: 8px 0;
  border-top: 1px solid var(--color-border);
}
.task-row .el-progress { flex: 1 1 180px; }
.task-link { color: var(--color-primary); }
.task-link:hover, .task-link:focus-visible { text-decoration: underline; }
</style>
