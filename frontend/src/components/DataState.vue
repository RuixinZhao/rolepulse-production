<script setup lang="ts">
import type { AsyncStatus } from '@/types/api'

withDefaults(defineProps<{
  status: AsyncStatus
  emptyText?: string
  errorText?: string
  retryable?: boolean
}>(), {
  retryable: false,
})

const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div v-if="status === 'loading'" class="async-state" data-testid="state-loading" aria-live="polite">
    <el-skeleton :rows="4" animated />
  </div>
  <div v-else-if="status === 'empty'" class="async-state" data-testid="state-empty">
    <el-empty :description="emptyText ?? '暂无数据'" />
  </div>
  <div v-else-if="status === 'error'" class="async-state async-state-error" data-testid="state-error" aria-live="assertive">
    <el-result icon="warning" title="加载失败" :sub-title="errorText ?? '请稍后重试'">
      <template v-if="retryable" #extra>
        <el-button type="primary" :icon="'RefreshRight'" data-testid="state-retry" @click="emit('retry')">重新加载</el-button>
      </template>
    </el-result>
  </div>
  <slot v-else />
</template>

<style scoped>
.async-state {
  min-height: 220px;
  display: grid;
  place-items: center;
  padding: 28px;
}

.async-state :deep(.el-skeleton) {
  width: min(100%, 520px);
}

.async-state :deep(.el-result) {
  padding: 12px 0;
}

.async-state-error :deep(.el-result__subtitle) {
  max-width: 520px;
}
</style>
