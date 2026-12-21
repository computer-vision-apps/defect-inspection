import {resolve} from 'node:path';
import {defineConfig} from '@playwright/test';

const port = 18060;
const fixture = process.env.DEFECT_E2E_FIXTURE ?? resolve('.local', 'e2e', 'run-' + process.pid + '-' + Date.now());
process.env.DEFECT_E2E_FIXTURE = fixture;
const windows = process.platform === 'win32';
// Forward slashes keep the quoted path valid in cmd.exe and in POSIX shells alike.
const python = '"' + (process.env.DEFECT_PYTHON ??
  (windows ? resolve('.venv', 'Scripts', 'python.exe') : 'python')).replaceAll('\\', '/') + '"';

export default defineConfig({
  testDir: './tests/browser',
  workers: 1,
  reporter: 'list',
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:' + port,
    // Locally the installed Microsoft Edge is used; CI downloads Chromium.
    channel: process.env.CI ? undefined : 'msedge',
    viewport: {width: 1440, height: 1000},
  },
  webServer: {
    command: python + ' -m tools.demo_category "' + fixture.replaceAll('\\', '/') + '" --alternates && ' + python +
      ' -m uvicorn backend.app:app --host 127.0.0.1 --port ' + port +
      ' --limit-concurrency 32 --timeout-keep-alive 5',
    url: 'http://127.0.0.1:' + port + '/health/ready',
    env: {
      DEFECT_TEST_RUN: 'edge-' + process.pid + '-' + Date.now(),
      DEFECT_ARTIFACTS_DIR: resolve(fixture, 'artifacts'),
      DEFECT_DATA_ROOT: resolve(fixture, 'data'),
      DEFECT_STATE_DIR: resolve(fixture, 'state'),
    },
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
