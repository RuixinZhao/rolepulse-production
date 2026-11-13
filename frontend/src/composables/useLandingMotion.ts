import { nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import Lenis from 'lenis'
import 'lenis/dist/lenis.css'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

/** Landing-only wheel interpolation; touch scrolling stays native. */
export function useLandingMotion(enabled: Ref<boolean>) {
  const scrolled = ref(false)
  const activeSection = ref('overview')
  let lenis: Lenis | undefined
  let observer: IntersectionObserver | undefined
  let media: MediaQueryList | undefined
  let stopWatch: (() => void) | undefined
  let generation = 0

  function updateScroll() {
    scrolled.value = window.scrollY > 36
  }

  function dispose() {
    observer?.disconnect()
    observer = undefined
    lenis?.destroy()
    lenis = undefined
  }

  async function initialize() {
    const currentGeneration = ++generation
    dispose()
    await nextTick()
    if (!enabled.value || currentGeneration !== generation) return
    if (!media?.matches) {
      lenis = new Lenis({ autoRaf: true, lerp: 0.095, smoothWheel: true, syncTouch: false })
      lenis.on('scroll', ScrollTrigger.update)
    }
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) activeSection.value = entry.target.id
      }
    }, { rootMargin: '-20% 0px -55% 0px' })
    document.querySelectorAll('[data-landing-section]').forEach(element => observer?.observe(element))
    ScrollTrigger.refresh()
  }

  function scrollToSection(id: string) {
    const target = document.getElementById(id)
    if (!target) return
    activeSection.value = id
    if (lenis) lenis.scrollTo(id === 'overview' ? 0 : target, { duration: 1.05 })
    else target.scrollIntoView({ behavior: media?.matches ? 'instant' : 'smooth', block: 'start' })
  }

  // Also runs after the homepage/login transition has mounted its new surface.
  function refreshSurface() {
    void initialize()
  }

  onMounted(() => {
    media = window.matchMedia('(prefers-reduced-motion: reduce)')
    media.addEventListener('change', refreshSurface)
    window.addEventListener('scroll', updateScroll, { passive: true })
    updateScroll()
    stopWatch = watch(enabled, () => {
      window.scrollTo({ top: 0, behavior: 'instant' })
      refreshSurface()
    }, { immediate: true })
  })

  onBeforeUnmount(() => {
    generation++
    stopWatch?.()
    media?.removeEventListener('change', refreshSurface)
    window.removeEventListener('scroll', updateScroll)
    dispose()
  })

  return { scrolled, activeSection, scrollToSection, refreshSurface }
}
