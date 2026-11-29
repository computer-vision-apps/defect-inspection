import {randomUUID} from 'node:crypto';
import {AxeBuilder} from '@axe-core/playwright';
import {expect, test, type Page} from '@playwright/test';

async function loadWorkspace(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Inspection workspace'})).toBeVisible();
}

async function inspectDemo(page: Page) {
  await loadWorkspace(page);
  await expect(page.getByText('2 views selected')).toBeVisible();
  await page.getByRole('button', {name: 'Run inspection'}).click();
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
  await expect(page.getByText('2 of 2').first()).toBeVisible();
  await page.getByRole('button', {name: 'View evidence for B05-P02-V1'}).click();
  await expect(page.getByRole('img', {name: 'Aligned specimen B05-P02-V1'})).toBeVisible();
  await expect.poll(() => page.getByRole('img', {name: /Residual overlay for B05-P02/})
    .evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(320);
}

test('batch evidence and two reviewer decisions persist after reload', async ({page}) => {
  const errors: string[] = [];
  const external: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', event => { if (event.type() === 'error') errors.push(event.text()); });
  page.on('request', request => { if (!request.url().startsWith('http://127.0.0.1:18060/')) external.push(request.url()); });
  await inspectDemo(page);
  await expect(page.getByRole('combobox', {name: 'Open batch'})).toContainText('Completed');
  await page.getByText('Regional evidence', {exact: true}).click();
  await expect(page.getByRole('cell', {name: 'x 174, y 121, width 75, height 42'})).toBeVisible();
  await expect(page.getByRole('combobox', {name: 'Open batch'})).toContainText('Completed');
  await page.getByText('Regional evidence', {exact: true}).click();
  await page.getByRole('combobox', {name: 'Disposition', exact: true}).selectOption('reject');
  await page.getByLabel('Review reason').fill('The southeast seat is empty.');
  await page.getByRole('button', {name: 'Save disposition'}).click();
  await expect(page.getByText('Disposition saved.')).toBeVisible();
  await page.getByRole('combobox', {name: 'Disposition', exact: true}).selectOption('hold');
  await page.getByLabel('Review reason').fill('Keep for a second visual check.');
  await page.getByRole('button', {name: 'Save disposition'}).click();
  await expect(page.getByText('Review history (2)')).toBeVisible();
  await page.getByText('Review history (2)').click();
  await expect(page.getByText('Version 2 Hold for recheck')).toBeVisible();
  await expect(page.getByText('Version 1 Reject')).toBeVisible();
  await page.reload();
  await page.getByRole('button', {name: 'View evidence for B05-P02-V1'}).click();
  await expect(page.getByText('Review history (2)')).toBeVisible();
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
  expect(errors).toEqual([]);
  expect(external).toEqual([]);
  await page.screenshot({path: '.local/workspace.png', fullPage: true});
});

test('dataset validation, source annotation and selected views', async ({page}) => {
  await loadWorkspace(page);
  await page.getByRole('button', {name: 'Dataset', exact: true}).click();
  await page.getByRole('combobox', {name: 'Split', exact: true}).selectOption('validation');
  await page.getByRole('button', {name: 'B05-P02-V1', exact: true}).click();
  await page.getByLabel('Left (x)').fill('301');
  await expect(page.getByText('Enter a box within the 320 × 224 photograph.')).toBeVisible();
  await page.getByLabel('Left (x)').fill('174');
  await page.getByLabel('Top (y)').fill('121');
  await page.getByLabel('Annotation label').selectOption('missing_insert');
  await page.getByLabel('Annotation note').fill('Mark the empty pocket.');
  await page.getByRole('button', {name: 'Save annotation'}).click();
  await expect(page.getByText('Annotation saved.')).toBeVisible();
  await page.getByText('Annotation history (1)').click();
  await expect(page.getByText('Mark the empty pocket.')).toBeVisible();
  await page.getByLabel('Include B05-P01-V2', {exact: true}).check();
  await page.getByRole('button', {name: 'Use selection'}).click();
  await expect(page.getByText('3 views selected')).toBeVisible();
});

test('evaluation comparison, validation policies and held-out failure example', async ({page}) => {
  await loadWorkspace(page);
  await page.getByRole('button', {name: 'Evaluation', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Model comparison · held-out views'})).toBeVisible();
  await page.getByLabel('Evaluation model').selectOption('regional-logistic-v1');
  await page.getByLabel('Threshold policy').selectOption('review_light');
  await expect(page.getByRole('heading', {name: 'Confusion matrix · views'})).toBeVisible();
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
  await page.getByRole('button', {name: 'Open example B07-P10-V2'}).click();
  await expect(page.getByRole('heading', {name: 'Tray dataset'})).toBeVisible();
  await expect(page.getByRole('img', {name: 'Synthetic tray photograph for B07-P10-V2'})).toBeVisible();
});

test('320-pixel reflow and keyboard navigation', async ({page}) => {
  await page.setViewportSize({width: 320, height: 720});
  await loadWorkspace(page);
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', {name: 'Skip to workspace'})).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
  await inspectDemo(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.getByRole('button', {name: 'Dataset', exact: true}).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
});

test('HTTP admission, replay, version conflict and cross-session denial', async ({request, playwright, baseURL}) => {
  const prefix = '/api/v1';
  expect((await request.get(prefix + '/dataset')).status()).toBe(401);
  expect((await request.post(prefix + '/session', {headers: {Origin: 'https://example.invalid'}})).status()).toBe(403);
  expect((await request.post(prefix + '/session')).status()).toBe(204);
  expect((await request.post(prefix + '/inspections', {data: {padding: 'x'.repeat(9000)}})).status()).toBe(413);
  const assetIds = ['B05-P01-V1', 'B05-P02-V1'];
  const payload = {assetIds, modelVersion: 'reference-v1', requestKey: randomUUID()};
  expect((await request.post(prefix + '/inspections', {data: {...payload, assetIds: [assetIds[0], assetIds[0]]}})).status()).toBe(422);
  const [one, two] = await Promise.all([request.post(prefix + '/inspections', {data: payload}),
    request.post(prefix + '/inspections', {data: payload})]);
  expect(one.status()).toBe(202);
  expect(two.status()).toBe(202);
  const job = await one.json();
  expect((await two.json()).id).toBe(job.id);
  const url = prefix + '/inspections/' + job.id;
  await expect.poll(async () => (await (await request.get(url)).json()).status).toBe('completed');
  expect((await (await request.get(url)).json()).findings).toHaveLength(2);
  expect((await request.post(url + '/cancel', {data: {expectedAttempt: 1}})).status()).toBe(409);
  const change = {assetId: assetIds[0], expectedVersion: 0, disposition: 'accept', reason: 'Cosmetic pattern'};
  expect((await request.patch(url + '/review', {data: change})).status()).toBe(200);
  expect((await request.patch(url + '/review', {data: change})).status()).toBe(409);
  const other = await playwright.request.newContext({baseURL});
  try {
    await other.post(prefix + '/session');
    expect((await other.get(url)).status()).toBe(404);
    expect((await other.patch(url + '/review', {data: change})).status()).toBe(404);
    expect((await other.get(url + '/findings/' + assetIds[0] + '/overlay')).status()).toBe(404);
  } finally {
    await other.dispose();
  }
});
