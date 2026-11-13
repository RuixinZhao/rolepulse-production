<script setup lang="ts">
import brandMarkUrl from '@/assets/images/role-pulse-mark.png'
</script>

<template>
  <span
    class="brand-emblem"
    aria-hidden="true"
  >
    <img
      :src="brandMarkUrl"
      alt=""
    >
    <span class="brand-emblem-shine" />
    <span class="brand-emblem-spark" />
  </span>
</template>

<style scoped>
.brand-emblem {
  position: relative;
  width: var(--brand-emblem-size, 43px);
  height: var(--brand-emblem-size, 43px);
  display: inline-grid;
  flex: 0 0 auto;
  place-items: center;
  overflow: hidden;
  border-radius: 50%;
  filter: drop-shadow(0 7px 12px rgba(0, 108, 255, .2));
  isolation: isolate;
  animation: brand-breathe 3.8s ease-in-out infinite;
}

.brand-emblem::before {
  content: "";
  position: absolute;
  inset: 8%;
  z-index: -1;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(64, 218, 241, .18), rgba(0, 108, 255, .04) 58%, transparent 72%);
}

.brand-emblem img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: contain;
}

.brand-emblem-shine {
  position: absolute;
  inset: -28%;
  background: linear-gradient(112deg, transparent 35%, rgba(255, 255, 255, .92) 48%, transparent 59%);
  mix-blend-mode: screen;
  transform: translateX(-72%) rotate(9deg);
  animation: brand-shine 4.8s ease-in-out infinite;
}

.brand-emblem-spark {
  position: absolute;
  top: 17%;
  right: 19%;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 0 4px #fff, 0 0 10px #5ce4ff, 0 0 16px #148cff;
  animation: brand-spark 2.6s ease-in-out infinite;
}

@keyframes brand-shine {
  0%, 58% { opacity: 0; transform: translateX(-72%) rotate(9deg); }
  66% { opacity: .9; }
  84%, 100% { opacity: 0; transform: translateX(74%) rotate(9deg); }
}

@keyframes brand-breathe {
  0%, 100% { filter: drop-shadow(0 7px 12px rgba(0, 108, 255, .18)); }
  50% { filter: drop-shadow(0 8px 15px rgba(0, 185, 239, .3)); }
}

@keyframes brand-spark {
  0%, 42%, 100% { opacity: .25; transform: scale(.65); }
  52% { opacity: 1; transform: scale(1.45); }
  65% { opacity: .45; transform: scale(.8); }
}

@media (prefers-reduced-motion: reduce) {
  .brand-emblem,
  .brand-emblem-shine,
  .brand-emblem-spark { animation: none; }

  .brand-emblem-spark { opacity: .65; }
}
</style>
