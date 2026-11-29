import { ref, watchEffect } from 'vue'

export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'theme'

const readSavedTheme = (): Theme | null => {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return saved === 'light' || saved === 'dark' ? saved : null
  } catch {
    return null
  }
}

const systemTheme = (): Theme =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'

// Shared across components so the map canvas can follow the page theme.
const parentTheme = document.documentElement.dataset.siteThemeManaged === 'true'
  ? document.documentElement.dataset.theme : undefined
const theme = ref<Theme>(
  parentTheme === 'light' || parentTheme === 'dark' ? parentTheme : readSavedTheme() ?? systemTheme(),
)

const followParentTheme = (event: Event) => {
  if (event instanceof CustomEvent && (event.detail === 'light' || event.detail === 'dark')) {
    theme.value = event.detail
  }
}
window.addEventListener('site-theme-change', followParentTheme)
if (import.meta.hot) {
  import.meta.hot.dispose(() => window.removeEventListener('site-theme-change', followParentTheme))
}

watchEffect(() => {
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.theme = theme.value
    document.documentElement.dataset.bsTheme = theme.value
  }
})

export const useTheme = () => {
  const toggleTheme = () => {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
    try {
      localStorage.setItem(STORAGE_KEY, theme.value)
    } catch {
      // Storage may be unavailable (e.g. private mode); the toggle still works for this session.
    }
  }
  return { theme, toggleTheme }
}
