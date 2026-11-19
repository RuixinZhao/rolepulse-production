<script setup lang="ts">
import { taskProgressLabel } from '@/utils/modelBrand'
import { ElMessage } from 'element-plus'
import { computed, ref } from 'vue'
import { useBackgroundTaskStore, taskLabels, taskRoutes, taskIsActive, canCancelTask } from '@/stores/backgroundTasks'
const store = useBackgroundTaskStore()
const open = ref(false)
const entries = computed(() => [...store.entries].reverse())
const pausedCount = computed(() => entries.value.filter(entry => entry.paused).length)
const statuses: Record<string, string> = { pending: '等待中', queued: '排队中', running: '运行中', success: '已完成', succeeded: '已完成', partial: '部分完成', failed: '失败', cancelled: '已取消' }
async function endTask(key: string) {
  try { await store.cancel(key) }
  catch (error) { ElMessage.error(error instanceof Error ? error.message : '结束任务失败，请重试') }
}
</script>
<template>
  <el-button data-testid="background-tasks-open" @click="open = true">
    后台任务<span v-if="store.activeCount">（运行中 {{ store.activeCount }}）</span>
  </el-button>
  <el-drawer append-to-body v-model="open" title="后台任务" size="min(460px, 100vw)" data-testid="background-tasks-drawer">
    <p>运行中 {{ store.activeCount }} 项 · 同步暂停 {{ pausedCount }} 项 · 共 {{ entries.length }} 项记录</p>
    <p>切换页面后可继续跟踪任务；服务重启后，未持久保存的任务可能失效。</p>
    <el-empty v-if="!entries.length" description="暂无任务" />
    <article v-for="entry in entries" :key="entry.key" class="background-task" :data-testid="`background-task-${entry.kind}`">
      <strong>{{ taskLabels[entry.kind] }}</strong>
      <small class="task-id">任务编号：{{ entry.id }}</small>
      <span>{{ entry.paused ? '同步已暂停' : statuses[entry.data?.status ?? ''] ?? '正在恢复进度' }}</span>
      <el-progress v-if="entry.data && !entry.paused" :percentage="Math.min(100, Math.max(0, entry.data?.progress ?? 0))" />
      <p v-if="entry.warning" role="status">{{ entry.warning }}{{ entry.paused ? '' : '，正在自动重试' }}</p>
      <p v-else-if="entry.data && 'message' in entry.data">{{ taskProgressLabel(entry.data.message) }}</p>
      <el-button v-if="entry.paused" size="small" @click="store.retry(entry.key)">重新同步</el-button>
      <el-button v-if="!entry.paused && taskIsActive(entry.data?.status) && canCancelTask(entry.kind)" type="danger" plain size="small" :loading="store.ending[entry.key]" data-testid="background-task-end" @click="endTask(entry.key)">结束任务</el-button>
      <el-button v-if="entry.paused || !taskIsActive(entry.data?.status)" size="small" data-testid="background-task-remove" @click="store.remove(entry.key)">移除记录</el-button>
      <template v-else-if="!canCancelTask(entry.kind)">
        <p>此类任务暂不支持中止后台执行，可停止前端跟踪。</p>
        <el-button size="small" @click="store.remove(entry.key)">停止跟踪</el-button>
      </template>
      <RouterLink :to="{ path: taskRoutes[entry.kind], query: { task: entry.id, kind: entry.kind, ...(entry.kind === 'resume' ? { resume: entry.resourceId } : {}) } }" @click="open = false">{{ entry.paused ? '返回任务页面' : taskIsActive(entry.data?.status) ? '查看进度' : '查看结果' }}</RouterLink>
    </article>
  </el-drawer>
</template>
<style scoped>
.background-task { display: grid; gap: 10px; margin-block: 16px; padding: 16px; border: 1px solid var(--color-border); border-radius: 8px; }
.background-task p { margin: 0; color: var(--color-text-secondary); overflow-wrap: anywhere; }
.task-id { overflow-wrap: anywhere; color: var(--color-text-secondary); }
.background-task a { color: var(--color-primary); }
</style>
