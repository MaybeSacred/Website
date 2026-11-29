import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueJsx from '@vitejs/plugin-vue-jsx'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig(({ command, isPreview }) => ({
  base: command === 'build' || isPreview ? '/dist/' : '/',
  server: {
    open: '/pi-website/',
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
      },
    },
  },
  preview: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
      },
    },
  },
  plugins: [
    vue(),
    vueJsx(),
    vueDevTools(),
    {
      name: 'preview-smart-home-routes',
      configurePreviewServer(server) {
        server.middlewares.use((request, _response, next) => {
          if (request.url?.match(/^\/pi-website(?:\/|$)/)) {
            request.url = `/dist${request.url}`
          }
          next()
        })
      },
    },
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    },
  },
  build: {
    outDir: '../../../public/dist',
    rollupOptions: {
      output: {
        // Customize entry file names (e.g., main JS files)
        entryFileNames: `assets/[name].js`,
        assetFileNames: asset => asset.names.includes('index.css')
          ? 'assets/smart-home.css' : 'assets/[name]-[hash][extname]',
      }
    }
  }
}))
