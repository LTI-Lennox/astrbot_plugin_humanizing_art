import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { viteSingleFile } from 'vite-plugin-singlefile'

const metadata = readFileSync(new URL('../metadata.yaml', import.meta.url), 'utf8')
const changelog = readFileSync(new URL('../CHANGELOG.md', import.meta.url), 'utf8')
const version = /^version:\s*(\d+\.\d+\.\d+)\s*$/m.exec(metadata)?.[1]
if (!version) throw new Error('Plugin version is missing from metadata.yaml')

const updated = [...changelog.matchAll(/^##\s+(\d+\.\d+\.\d+)\s*·\s*(\d{4}-\d{2}-\d{2})\s*$/gm)]
  .find(entry => entry[1] === version)?.[2] ?? new Date().toISOString().slice(0, 10)

export default defineConfig({
  define: { __RELEASE_INFO__: JSON.stringify({ version, updated }) },
  base: './',
  plugins: [vue(), viteSingleFile()],
  build: {
    outDir: '../pages/dashboard',
    emptyOutDir: false,
    target: 'es2022',
    license: { fileName: 'THIRD_PARTY_LICENSES.md' },
  },
})
