import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'

// The built page goes into the Python package, which serves it: no Node.js at run time.
export default defineConfig({
  plugins: [svelte()],
  // the map library is the biggest part by far: it gets a file of its own, named for what it is, shared by every pane with a map
  // (its style sheet stays with the page's own, which main.ts asks for: named here too, the whole library would load at the start)
  build: { outDir: '../meshfu/static', emptyOutDir: true, chunkSizeWarningLimit: 1500,
           rollupOptions: { output: { manualChunks: (id) => (id.includes('/node_modules/maplibre-gl/') && !id.endsWith('.css') ? 'maplibre' : undefined) } } },
  server: { proxy: { '/api': 'http://127.0.0.1:8200', '/ws': { target: 'ws://127.0.0.1:8200', ws: true } } },
})
