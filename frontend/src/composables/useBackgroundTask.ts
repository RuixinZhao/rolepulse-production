import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useBackgroundTaskStore, type TaskKind, type TaskTypes } from '@/stores/backgroundTasks'

/** A page observes an application task; unmounting only removes this observer. */
export function useBackgroundTask<K extends TaskKind>(kind: K) {
  const store = useBackgroundTaskStore()
  const route = useRoute()
  watch(() => route?.query.task, id => {
    // A result link can recover a known task even if this tab predates tracking.
    if (typeof id === 'string' && route.query.kind === kind) store.restore(kind, id)
  }, { immediate: true })
  return computed(() => store.latest(kind, typeof route?.query.task === 'string' ? route.query.task : undefined))
}

/** Follow a newly submitted task only if its originating page is still open. */
export function useTaskSubmission() {
  const store = useBackgroundTaskStore()
  const route = useRoute()
  const router = useRouter()
  return async <K extends TaskKind>(kind: K, create: () => Promise<TaskTypes[K]>, resourceId?: string) => {
    const origin = route?.fullPath
    const data = await store.submit(kind, create, resourceId)
    if (data && router && route?.fullPath === origin && route?.query.task) {
      await router.replace({ query: { ...route.query, task: undefined, kind: undefined } })
    }
    return data
  }
}
