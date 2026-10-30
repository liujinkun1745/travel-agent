import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from '../travel-h5/node_modules/vite/dist/node/index.js'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const server = await createServer({
  root: path.join(root, 'travel-h5'),
  configFile: path.join(root, 'travel-h5/vite.config.js'),
  server: { host: '127.0.0.1', port: 15174, strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:18081', changeOrigin: true } } }
})
await server.listen()
console.log('Frontend ready: http://127.0.0.1:15174 (no mock model server)')
