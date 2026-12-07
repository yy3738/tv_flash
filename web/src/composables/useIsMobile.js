import { ref, onMounted, onBeforeUnmount } from 'vue'

export function useIsMobile(breakpoint = 768) {
  const isMobile = ref(false)
  let mql = null
  const update = (e) => {
    isMobile.value = e.matches
  }
  onMounted(() => {
    mql = window.matchMedia(`(max-width: ${breakpoint}px)`)
    isMobile.value = mql.matches
    mql.addEventListener('change', update)
  })
  onBeforeUnmount(() => {
    if (mql) mql.removeEventListener('change', update)
  })
  return { isMobile }
}
