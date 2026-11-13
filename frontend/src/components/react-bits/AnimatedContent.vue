<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

// Vue adaptation of React Bits AnimatedContent (see README.md for upstream source).
gsap.registerPlugin(ScrollTrigger)

const props = withDefaults(defineProps<{
  distance?: number
  duration?: number
  delay?: number
  stagger?: number
  blur?: number
  trigger?: 'mount' | 'scroll'
}>(), {
  distance: 24,
  duration: 0.7,
  delay: 0,
  stagger: 0,
  blur: 0,
  trigger: 'scroll',
})

const host = ref<HTMLElement>()
let media: gsap.MatchMedia | undefined
let reveal: gsap.core.Tween | undefined

function revealForFocus() {
  reveal?.progress(1)
}

onMounted(() => {
  if (!host.value) return
  media = gsap.matchMedia()
  media.add('(prefers-reduced-motion: no-preference)', () => {
    const element = host.value
    if (!element) return
    const targets = props.stagger > 0 && element.children.length ? Array.from(element.children) : element
    reveal = gsap.fromTo(targets, {
      y: props.distance,
      opacity: 0,
      ...(props.blur > 0 ? { filter: `blur(${props.blur}px)` } : {}),
    }, {
      y: 0,
      opacity: 1,
      ...(props.blur > 0 ? { filter: 'blur(0px)' } : {}),
      duration: props.duration,
      delay: props.delay,
      stagger: props.stagger,
      ease: 'power3.out',
      clearProps: 'transform,filter,opacity',
      ...(props.trigger === 'scroll' ? {
        scrollTrigger: { trigger: element, start: 'top 90%', once: true },
      } : {}),
    })
  }, host.value)
})

onBeforeUnmount(() => media?.revert())
</script>

<template>
  <div
    ref="host"
    @focusin="revealForFocus"
  >
    <slot />
  </div>
</template>
