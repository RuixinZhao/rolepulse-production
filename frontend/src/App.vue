<script setup lang="ts">
import { watch } from 'vue'
import { useAppStore } from '@/stores/app'
import { useBackgroundTaskStore } from '@/stores/backgroundTasks'
import { useTaskStore } from '@/stores/task'
const app = useAppStore()
const background = useBackgroundTaskStore()
const tasks = useTaskStore()
watch([() => app.authUser?.id ?? '', () => app.activeRole === 'admin'], ([id, allowGraphTasks]) => {
  tasks.clearWorkspaceTasks()
  background.setOwner(id, allowGraphTasks)
}, { immediate: true, flush: 'sync' })
watch(() => background.entries.map(entry => ({ id: entry.id, kind: entry.kind, status: entry.data?.status, progress: entry.data?.progress })), () => {
  for (const kind of ['upload', 'crawl', 'evidence'] as const) {
    const data = background.latest(kind)
    if (!data) continue
    const id = data.id
    tasks.trackWorkspaceTask({ id, kind, status: data.status, progress: data.progress,
      batchId: data.status === 'success' && kind !== 'evidence' ? id : undefined })
  }
})
</script>

<template>
  <RouterView />
</template>
