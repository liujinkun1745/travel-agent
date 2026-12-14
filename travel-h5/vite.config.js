import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Only the public browser Key may enter the client bundle. Sign SDK requests on the dev server.
const enabled = process.env.TRAVEL_AMAP_ENABLED === '1'
const jsKey = enabled ? process.env.AMAP_JS_KEY || '' : ''
const jsCode = process.env.AMAP_SECURITY_JS_CODE
const mapProxy = jsKey && jsCode ? {
  '^/_AMapService/v[0-9]+/': {
    target: 'https://restapi.amap.com',
    changeOrigin: true,
    timeout: 12000,
    rewrite: url => url.slice('/_AMapService'.length),
    configure(proxy) {
      proxy.on('proxyReq', req => {
        const url = new URL(req.path, 'https://restapi.amap.com')
        url.searchParams.set('jscode', jsCode)
        req.path = url.pathname + url.search
        for (const name of ['cookie', 'authorization', 'proxy-authorization']) req.removeHeader(name)
      })
    }
  }
} : {}

export default defineConfig({
  plugins: [vue()],
  define: { __TRAVEL_AMAP__: JSON.stringify({ enabled, jsKey }) },
  server: {
    port: 5174,
    proxy: {
      ...mapProxy,
      '/api': {
        target: 'http://localhost:8081',
        changeOrigin: true
      }
    }
  }
})
