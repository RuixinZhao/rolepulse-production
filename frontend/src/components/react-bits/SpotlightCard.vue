<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  spotlightColor?: string
}>()

const card = ref<HTMLElement | null>(null)

function setPointer(event: PointerEvent) {
  if (event.pointerType === 'touch' || !card.value) return
  const bounds = card.value.getBoundingClientRect()
  card.value.style.setProperty('--spotlight-x', `${event.clientX - bounds.left}px`)
  card.value.style.setProperty('--spotlight-y', `${event.clientY - bounds.top}px`)
  card.value.dataset.spotlightActive = 'true'
}

function clearPointer(event: PointerEvent) {
  if (event.relatedTarget instanceof Node && card.value?.contains(event.relatedTarget)) return
  if (card.value) card.value.dataset.spotlightActive = 'false'
}

function setFocus(event: FocusEvent) {
  const target = event.target
  if (!(target instanceof HTMLElement) || !card.value) return
  const cardBounds = card.value.getBoundingClientRect()
  const focusBounds = target.getBoundingClientRect()
  card.value.style.setProperty('--spotlight-x', `${focusBounds.left + focusBounds.width / 2 - cardBounds.left}px`)
  card.value.style.setProperty('--spotlight-y', `${focusBounds.top + focusBounds.height / 2 - cardBounds.top}px`)
  card.value.dataset.spotlightActive = 'true'
}

function clearFocus(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && card.value?.contains(event.relatedTarget)) return
  if (card.value) card.value.dataset.spotlightActive = 'false'
}
</script>

<template>
  <section
    ref="card"
    class="spotlight-card"
    :style="{ '--spotlight-color': spotlightColor ?? '#006cff' }"
    data-spotlight-active="false"
    @pointerenter="setPointer"
    @pointermove="setPointer"
    @pointerleave="clearPointer"
    @focusin="setFocus"
    @focusout="clearFocus"
  >
    <span class="spotlight-card__light" aria-hidden="true" />
    <div class="spotlight-card__content">
      <slot />
    </div>
    <span class="spotlight-card__rim" aria-hidden="true" />
  </section>
</template>

<style scoped>
/* Vue adaptation of React Bits SpotlightCard, retaining its pointer-following light layer. */
.spotlight-card {
  --spotlight-x: 50%;
  --spotlight-y: 50%;
  position: relative;
  isolation: isolate;
  overflow: hidden;
  border: 1px solid rgba(103, 150, 255, .18);
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 16px 46px rgba(60, 91, 150, .09);
}

.spotlight-card__light,
.spotlight-card__rim {
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
}

.spotlight-card__light {
  z-index: -1;
  opacity: 0;
  background: radial-gradient(circle 250px at var(--spotlight-x) var(--spotlight-y), color-mix(in srgb, var(--spotlight-color) 14%, transparent), transparent 72%);
  transition: opacity 220ms ease;
}

.spotlight-card[data-spotlight-active='true'] .spotlight-card__light { opacity: 1; }

.spotlight-card__content { position: relative; z-index: 0; }

.spotlight-card__rim {
  z-index: 1;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .72);
}

@media (prefers-reduced-motion: reduce) {
  .spotlight-card__light { transition: none; }
}
</style>
