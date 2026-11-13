import { ref } from 'vue'
import type { AsyncStatus } from '@/types/api'

function isEmptyResult(value: unknown) {
  if (value === null || value === undefined) return true
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'object') return Object.keys(value).length === 0
  return false
}

export function useAsync() {
  const status = ref<AsyncStatus>('idle')
  const errorText = ref('')

  async function run<T>(loader: () => Promise<T>): Promise<T | undefined> {
    status.value = 'loading'
    errorText.value = ''
    try {
      const result = await loader()
      status.value = isEmptyResult(result) ? 'empty' : 'success'
      return result
    } catch (error) {
      status.value = 'error'
      errorText.value = error instanceof Error ? error.message : '未知错误'
      return undefined
    }
  }

  function reset() {
    status.value = 'idle'
    errorText.value = ''
  }

  return { status, errorText, run, reset }
}
