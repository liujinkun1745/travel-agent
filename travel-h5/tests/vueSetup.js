import { readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import { setImmediate as flush } from 'node:timers/promises'
import { JSDOM } from 'jsdom'

// Install DOM globals before loading Vue, then compile the real views in memory.
const { window } = new JSDOM('<div id="app"></div>', { url: 'http://localhost/', pretendToBeVisual: true })
globalThis.window = window
for (const key of ['document', 'Document', 'Element', 'HTMLElement', 'SVGElement', 'sessionStorage',
  'localStorage', 'history', 'location', 'requestAnimationFrame', 'cancelAnimationFrame', 'getComputedStyle']) {
  globalThis[key] = window[key]
}
const { parse, compileScript } = await import('vue/compiler-sfc')
registerHooks({ load(url, context, next) {
  if (!url.endsWith('.vue')) return next(url, context)
  const { descriptor } = parse(readFileSync(new URL(url), 'utf8'), { filename: url })
  const { content } = compileScript(descriptor, { id: url, inlineTemplate: true })
  return { format: 'module', source: content, shortCircuit: true }
} })
const { createApp, h, nextTick } = await import('vue')
const { createPinia, disposePinia } = await import('pinia')
const { RouterView, createRouter, createMemoryHistory } = await import('vue-router')
const { default: vant } = await import('vant')
const { useAuthStore } = await import('../src/stores/auth.js')
export { flush, nextTick }

// Keep planning, map and persistence fixtures independent of the pricing endpoint.
export function budgetResponse(body) {
  const {budget, budgetOptions} = JSON.parse(body)
  const budgetBreakdown = {accommodation:0, food:100, transportation:0, tickets:0, other:20}
  const items = Object.fromEntries(Object.keys(budgetBreakdown).map(key => [key, []]))
  return Response.json({code:200, data:{
    budgetLimit:budget, budgetOptions, totalBudget:120, budgetBreakdown,
    budgetEstimate:{items, pending:2, suggestions:[]}
  }})
}

export async function mountView(t, view, { path = '/', beforeMount } = {}) {
  localStorage.clear()
  sessionStorage.clear()
  const app = createApp({ render: () => h(RouterView) })
  const pinia = createPinia()
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path, component: view },
    { path: '/:pathMatch(.*)*', component: { render: () => null } }
  ] })
  app.use(pinia).use(router).use(vant)
  useAuthStore().setAuth('token', { userId: 1 })
  if (path !== '/') await router.push(path)
  await router.isReady()
  await beforeMount?.({ router, app })
  app.mount('#app')
  t.after(() => { app.unmount(); disposePinia(pinia) })
  await flush()
  return { router, app }
}
