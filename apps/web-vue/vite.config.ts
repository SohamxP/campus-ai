import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import frappe from 'frappe-ui/vite'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [
    frappe({
      frappeProxy: false,
      buildConfig: false,
      jinjaBootData: false,
    }),
    vue(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    strictPort: false,
  },
  preview: {
    port: 4173,
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
})
