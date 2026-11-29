import {defineConfig} from '@playwright/test';

const port = 18060;

export default defineConfig({
  testDir: './tests/browser',
  workers: 1,
  reporter: 'list',
  timeout: 30_000,
  use: {baseURL: 'http://127.0.0.1:' + port, channel: 'msedge', viewport: {width: 1440, height: 1000}},
  webServer: {
    command: '.venv\\Scripts\\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port ' + port +
      ' --limit-concurrency 32 --timeout-keep-alive 5',
    url: 'http://127.0.0.1:' + port + '/health/ready',
    env: {CV06_TEST_RUN: 'edge-' + process.pid + '-' + Date.now()},
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
