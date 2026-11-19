<script setup lang="ts">
defineProps<{ noticeId: string; notice: string }>()
</script>

<template>
  <details class="processing-details">
    <summary :data-testid="noticeId + '-toggle'">数据处理说明</summary>
    <p :id="noticeId" :data-testid="noticeId">{{ notice }}</p>
  </details>
</template>

<style scoped>
.processing-details { min-width: 0; color: var(--color-text-secondary); font-size: 14px; }
.processing-details summary { width: fit-content; padding: 7px 3px; color: var(--color-primary); cursor: pointer; }
.processing-details summary:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; border-radius: 3px; }
.processing-details p { margin: 2px 0 6px; line-height: 1.6; overflow-wrap: anywhere; }
@media (pointer: coarse) {
  .processing-details summary { min-height: 44px; box-sizing: border-box; padding-block: 12px; }
}
</style>
