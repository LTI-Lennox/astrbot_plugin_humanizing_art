import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { viteSingleFile } from 'vite-plugin-singlefile'

export default defineConfig({
  base: './',
  plugins: [vue(), viteSingleFile()],
  build: {
    outDir: '../pages/dashboard',
    emptyOutDir: false,
    target: 'es2022',
    license: { fileName: 'THIRD_PARTY_LICENSES.md' },
  },
})
