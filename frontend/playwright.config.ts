import { defineConfig } from '@playwright/test'
import { existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const py = [join(root, '.venv', 'Scripts', 'python.exe'), join(root, '.venv', 'bin', 'python')].find(existsSync) ?? 'python3'
const tmp = join(tmpdir(), `matchbook-e2e-${Date.now()}`)
const PORT = 8010

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  retries: 0,
  reporter: [['list']],
  use: { screenshot: 'only-on-failure', baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1440, height: 950 } },
  webServer: {
    command: `"${py}" -m uvicorn app.main:app --port ${PORT}`,
    cwd: join(root, 'backend'),
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      DATABASE_URL: `sqlite:///${join(tmp, 'e2e.db').split('\\').join('/')}`,
      STORAGE_DIR: join(tmp, 'storage'),
      EXTRACTION_MODE: 'cache', // never call a live API in tests
      EXPLAIN_MODE: 'template',
      AS_OF_DATE: '2026-12-03',
      GEMINI_API_KEY: '',
      GROQ_API_KEY: '',
      APP_PASSCODE: '',
      PYTHONIOENCODING: 'utf-8',
    },
  },
})
