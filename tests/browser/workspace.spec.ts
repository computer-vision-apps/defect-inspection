import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {AxeBuilder} from '@axe-core/playwright';
import {expect, test, type Page} from '@playwright/test';

async function openTray(page: Page) {
  await page.getByRole('button', {name: 'Tray inspection', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Inspection workspace'})).toBeVisible();
}

async function loadWorkspace(page: Page) {
  await page.goto('/');
  await openTray(page);
}

async function runDemo(page: Page) {
  await expect(page.getByText('2 views selected')).toBeVisible();
  await page.getByRole('button', {name: 'Run inspection'}).click();
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
  await expect(page.getByText('2 of 2').first()).toBeVisible();
  await page.getByRole('button', {name: 'Show result for B05-P02-V1'}).click();
  await expect(page.getByRole('img', {name: 'Aligned specimen B05-P02-V1'})).toBeVisible();
  await expect.poll(() => page.getByRole('img', {name: /Difference map for B05-P02/})
    .evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(320);
}

async function inspectDemo(page: Page) {
  await loadWorkspace(page);
  await runDemo(page);
}

test('batch evidence and two reviewer decisions persist after reload', async ({page}) => {
  const errors: string[] = [];
  const external: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', event => { if (event.type() === 'error') errors.push(event.text()); });
  page.on('request', request => { if (!request.url().startsWith('http://127.0.0.1:18060/')) external.push(request.url()); });
  await inspectDemo(page);
  await expect(page.getByRole('combobox', {name: 'Open batch'})).toContainText('Completed');
  await page.getByText('Pocket details', {exact: true}).click();
  await expect(page.getByRole('cell', {name: 'x 174, y 121, width 75, height 42'})).toBeVisible();
  await expect(page.getByRole('combobox', {name: 'Open batch'})).toContainText('Completed');
  await page.getByText('Pocket details', {exact: true}).click();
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
  await openTray(page);
  await page.getByRole('button', {name: 'Show result for B05-P02-V1'}).click();
  await expect(page.getByText('Review history (2)')).toBeVisible();
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
  expect(errors).toEqual([]);
  expect(external).toEqual([]);
  await page.screenshot({path: '.local/workspace.png', fullPage: true});
});

test('dataset validation, source annotation and selected views', async ({page}) => {
  await loadWorkspace(page);
  await page.getByRole('button', {name: 'Tray dataset', exact: true}).click();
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
  await page.getByRole('button', {name: 'Results', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Synthetic fixtures (not real-world accuracy)'})).toBeVisible();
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
  await page.goto('/');
  const skip = page.getByRole('link', {name: 'Skip to workspace'});
  await expect(skip).toBeAttached();
  await page.keyboard.press('Tab');
  await expect(skip).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
  await openTray(page);
  await runDemo(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.getByRole('button', {name: 'Tray dataset', exact: true}).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  for (const screen of ['Inspect photos', 'Thresholds', 'Results']) {
    await page.getByRole('button', {name: screen, exact: true}).click();
    await expect(page.getByRole('heading', {name: screen, level: 1})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  }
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

const photos = resolve(process.env.DEFECT_E2E_FIXTURE ?? resolve('.local', 'e2e'), 'photos');

async function openPhotos(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Inspect photos', level: 1})).toBeVisible();
  await expect(page.getByLabel('Kind of part')).toHaveValue('demo-board');
}

test('upload two photos, read the heat map and record a decision', async ({page}) => {
  const errors: string[] = [];
  const external: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', event => { if (event.type() === 'error') errors.push(event.text()); });
  page.on('request', request => { if (!request.url().startsWith('http://127.0.0.1:18060/')) external.push(request.url()); });
  await openPhotos(page);
  await page.getByLabel('Add photos').setInputFiles([resolve(photos, 'good-board.png'), resolve(photos, 'damaged-board.png')]);
  await expect(page.getByRole('button', {name: 'Inspect 2 photos'})).toBeEnabled();
  await page.getByRole('button', {name: 'Inspect 2 photos'}).click();
  await expect(page.getByText('Completed', {exact: true})).toBeVisible({timeout: 15_000});
  await page.getByRole('button', {name: 'Show damaged-board.png'}).click();
  await expect(page.getByText('likely shows a defect')).toBeVisible();
  await expect(page.getByText('Matched to the reference picture')).toBeVisible();
  const heat = page.getByRole('img', {name: /Heat map for damaged-board\.png\. The most unusual region is at x/});
  await expect.poll(() => heat.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(300);
  await page.getByRole('button', {name: 'Show good-board.png'}).click();
  await expect(page.getByText('This looks like a good part.')).toBeVisible();
  await page.getByRole('button', {name: 'Show damaged-board.png'}).click();
  await page.getByRole('combobox', {name: 'Disposition', exact: true}).selectOption('reject');
  await page.getByLabel('Review reason').fill('A black patch covers the centre.');
  await page.getByRole('button', {name: 'Save disposition'}).click();
  await expect(page.getByText('Disposition saved.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Show damaged-board.png'}).click();
  await expect(page.getByText('Review history (1)')).toBeVisible();
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
  expect(errors).toEqual([]);
  expect(external).toEqual([]);
});

test('a wrong file type is refused with a message and nothing is stored', async ({page}) => {
  await openPhotos(page);
  await page.getByLabel('Add photos').setInputFiles({name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello')});
  await expect(page.getByRole('alert')).toContainText('Only PNG and JPEG photos can be added.');
  await expect(page.getByText('No photos yet.')).toBeVisible();
});

test('threshold explorer shows live counts and saves a new version', async ({page}) => {
  await page.goto('/');
  await page.getByRole('button', {name: 'Thresholds', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Thresholds', level: 1})).toBeVisible();
  await expect(page.getByText('0 of 3 defective photos would pass')).toBeVisible();
  await page.locator('#low-number').fill('0.045');
  await page.locator('#high-number').fill('0.2');
  await expect(page.getByText('1 of 7 photos would need a review (14.3%)')).toBeVisible();
  await page.locator('#low-number').fill('0.5');
  await page.locator('#high-number').fill('0.2');
  await expect(page.getByText('Pass below must not be higher than defect from.')).toBeVisible();
  await expect(page.getByRole('button', {name: 'Save as new version'})).toBeDisabled();
  await page.locator('#low-number').fill('0.045');
  await page.getByLabel('Why these thresholds').fill('Stricter on scratches');
  await page.getByRole('button', {name: 'Save as new version'}).click();
  await expect(page.getByText('Saved as version 2.')).toBeVisible();
  await expect(page.getByRole('row', {name: /Version 2/})).toContainText('0 / 3');
  await page.reload();
  await page.getByRole('button', {name: 'Thresholds', exact: true}).click();
  await expect(page.getByRole('row', {name: /Version 2/})).toContainText('Stricter on scratches');
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
});

test('results keep real-photo and synthetic numbers apart', async ({page}) => {
  await page.goto('/');
  await page.getByRole('button', {name: 'Results', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Results', level: 1})).toBeVisible();
  const boardResults = page.locator('section.panel').filter({has: page.getByRole('heading', {name: 'board (VisA)', exact: true})});
  await expect(boardResults.getByText('No real-photo results for this part yet.')).toBeVisible();
  await expect(page.getByRole('heading', {name: 'Synthetic fixtures (not real-world accuracy)'})).toBeVisible();
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
});

test('upload API limits, content types and owner scoping', async ({request, playwright, baseURL}) => {
  const prefix = '/api/v1';
  expect((await request.post(prefix + '/session')).status()).toBe(204);
  const png = readFileSync(resolve(photos, 'good-board.png'));
  const wrong = await request.post(prefix + '/uploads', {data: png, headers: {'Content-Type': 'text/plain'}});
  expect([wrong.status(), (await wrong.json()).code]).toEqual([415, 'image_required']);
  const fake = await request.post(prefix + '/uploads', {data: Buffer.from('not an image'), headers: {'Content-Type': 'image/png'}});
  expect([fake.status(), (await fake.json()).code]).toEqual([415, 'unsupported_image']);
  const added = await request.post(prefix + '/uploads', {data: png, headers: {'Content-Type': 'image/png', 'X-File-Name': 'mine.png'}});
  expect(added.status()).toBe(201);
  const id = (await added.json()).id;
  const other = await playwright.request.newContext({baseURL});
  try {
    await other.post(prefix + '/session');
    expect((await other.get(prefix + '/uploads/' + id + '/photo')).status()).toBe(404);
    expect(await (await other.get(prefix + '/uploads')).json()).toEqual([]);
  } finally {
    await other.dispose();
  }
  expect((await request.delete(prefix + '/uploads/' + id)).status()).toBe(204);
});

test('choosing the part that is already selected keeps its sample photos', async ({page}) => {
  await openPhotos(page);
  await expect(page.getByText('Sample photos', {exact: true})).toBeVisible();
  await expect(page.getByRole('checkbox', {name: 'Include t0'})).toBeVisible();
  await page.getByLabel('Kind of part').selectOption('demo-board');
  await expect(page.getByRole('checkbox', {name: 'Include t0'})).toBeVisible();
  await expect(page.getByRole('checkbox', {name: 'Include t1'})).toBeVisible();
});

test('with no fitted models the photo screen says so instead of loading forever', async ({page}) => {
  await page.setViewportSize({width: 320, height: 720});
  await page.route('**/api/v1/categories', async route => {
    const real = await (await route.fetch()).json() as {kind: string}[];
    await route.fulfill({json: real.filter(item => item.kind === 'synthetic')});
  });
  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'Inspect photos', level: 1})).toBeVisible();
  await expect(page.getByText('No fitted models were found.')).toBeVisible();
  await expect(page.getByText('Loading workspace…')).toHaveCount(0);
  const playback = page.locator('summary').filter({hasText: 'Inspect sample'});
  await expect(playback).toBeVisible();
  await expect(page.getByText('Recorded results for three VisA circuit boards.', {exact: false})).toBeVisible();
  await playback.focus();
  await expect(playback).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Recorded results for three VisA circuit boards.', {exact: false})).toBeHidden();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Recorded results for three VisA circuit boards.', {exact: false})).toBeVisible();
  await expect(page.getByText(/23\.73.*Defect candidate/i)).toBeVisible();
  await expect(page.getByText(/10\.37.*Pass candidate/i)).toBeVisible();
  await expect(page.getByText(/17\.16.*Defect candidate/i)).toBeVisible();
  await expect(page.getByRole('link', {name: 'Fit and verify a model'})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Reload workspace'})).toBeVisible();
  await expect(page.getByLabel('Add photos')).toHaveCount(0);
  await expect(page.getByText(/dataset label: defect/i)).toHaveCount(2);
  await expect(page.getByText(/dataset label: good/i)).toHaveCount(1);
  const maps = page.getByRole('img', {name: /Recorded heat map for/});
  await expect(maps).toHaveCount(3);
  for (const map of await maps.all()) {
    await map.scrollIntoViewIfNeeded();
    await expect.poll(() => map.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(400);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  const a11y = await new AxeBuilder({page}).include('.playback')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);
  await page.setViewportSize({width: 712, height: 500});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(712);
  await page.getByRole('button', {name: 'Thresholds', exact: true}).click();
  await expect(page.getByText('No fitted models were found.')).toBeVisible();
});

test('cancelling removal keeps the upload and confirming deletes it across reloads', async ({page}) => {
  await page.setViewportSize({width: 320, height: 720});
  await openPhotos(page);
  await page.getByLabel('Add photos').setInputFiles(resolve(photos, 'good-board.png'));
  const remove = page.getByRole('button', {name: 'Remove good-board.png'});
  await expect(remove).toBeVisible();
  const original = await page.getByRole('img', {name: 'good-board.png', exact: true}).getAttribute('src');
  expect(original).toBeTruthy();
  const dismissed = page.waitForEvent('dialog').then(dialog => dialog.dismiss());
  await remove.focus();
  await page.keyboard.press('Enter');
  await dismissed;
  await expect(remove).toBeFocused();
  await expect(remove).toBeVisible();
  const accepted = page.waitForEvent('dialog').then(dialog => dialog.accept());
  await page.keyboard.press('Enter');
  await accepted;
  await expect(page.getByLabel('Add photos')).toBeFocused();
  await expect(page.getByText('No photos yet.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('No photos yet.')).toBeVisible();
  expect((await page.request.get(original!)).status()).toBe(404);
});

const policyRoutes = '**/api/v1/categories/*/models/*/policies';
const policyPath = '/api/v1/categories/demo-board/models/reference-orb-v1/policies';

function signal() {
  let release = () => {};
  const wait = new Promise<void>(resolve => { release = resolve; });
  return {wait, release};
}

test('failed, empty and slow policies block the fitted batch until retry verifies visible thresholds', async ({page}) => {
  await page.setViewportSize({width: 320, height: 720});
  let load = 'failed';
  const gate = signal();
  const entered = signal();
  let submitted = 0;
  page.on('request', request => {
    if (request.url().endsWith('/api/v1/inspections') && request.method() === 'POST') submitted++;
  });
  await page.route(policyRoutes, async route => {
    if (load === 'failed') return route.fulfill({status: 503});
    if (load === 'empty') return route.fulfill({json: []});
    const real = await route.fetch();
    entered.release();
    await gate.wait;
    await route.fulfill({response: real});
  });
  await openPhotos(page);
  await page.getByLabel('Add photos').setInputFiles(resolve(photos, 'good-board.png'));
  const picked = page.getByRole('checkbox', {name: 'Include good-board.png'});
  const run = page.getByRole('button', {name: 'Inspect 1 photo', exact: true});
  const retry = page.getByRole('button', {name: 'Retry thresholds'});
  const thresholds = page.getByRole('combobox', {name: 'Thresholds', exact: true});
  const status = page.locator('#live-policy-status');
  await expect(picked).toBeChecked();
  await expect(status).toHaveText('The thresholds for this model could not be verified.');
  await expect(status).toHaveAttribute('role', 'alert');
  await expect(thresholds).toBeDisabled();
  await expect(run).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  const a11y = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(a11y.violations).toEqual([]);

  load = 'empty';
  await retry.press('Enter');
  await expect(status).toHaveText('No verified thresholds are available for this model.');
  await expect(status).toBeFocused();
  await expect(run).toBeDisabled();
  await expect(picked).toBeChecked();

  const saved = await page.request.post(policyPath, {data: {
    expectedVersion: 1, low: 0.0005, high: 0.0006, note: 'strict browser fixture',
  }});
  expect(saved.status()).toBe(201);
  load = 'slow';
  await retry.press('Enter');
  await entered.wait;
  await expect(status).toHaveText('Loading thresholds for this model?');
  await expect(run).toBeDisabled();
  expect(submitted).toBe(0);
  gate.release();
  await expect(thresholds).toHaveValue('2');
  await expect(status).toHaveText('Pass below 0.0005, defect from 0.0006.');
  await expect(picked).toBeChecked();
  await expect(run).toBeEnabled();
  const [created] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/api/v1/inspections')
      && response.request().method() === 'POST'),
    run.press('Enter'),
  ]);
  expect(created.status()).toBe(202);
  expect(created.request().postDataJSON().policyVersion).toBe(2);
  const job = await created.json();
  expect(job.policy).toEqual({version: 2, low: 0.0005, high: 0.0006});
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
  const newer = await page.request.post(policyPath, {data: {
    expectedVersion: 2, low: 0.8, high: 0.9, note: 'relaxed browser fixture',
  }});
  expect(newer.status()).toBe(201);
  await page.reload();
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
  const stored = await (await page.request.get('/api/v1/inspections/' + job.id)).json();
  expect(stored.policy).toEqual(job.policy);
  expect(stored.findings[0]).toMatchObject({policyVersion: 2, low: 0.0005, high: 0.0006,
    candidate: 'DEFECT_CANDIDATE'});
  await expect(page.getByText(/likely shows a defect/)).toBeVisible();
  expect(submitted).toBe(1);
});

test('changing model or part ignores obsolete thresholds and reconnect verifies the live selection', async ({page, context}) => {
  const oldResponse = signal();
  const oldStarted = signal();
  const oldFinished = signal();
  const categoryResponse = signal();
  const categoryStarted = signal();
  let holdAlternate = true;
  let holdCategory = true;
  await page.route(policyRoutes, async route => {
    const path = new URL(route.request().url()).pathname;
    if (holdAlternate && path.includes('reference-orb-v2')) {
      holdAlternate = false;
      const response = await route.fetch();
      oldStarted.release();
      await oldResponse.wait;
      try {
        await route.fulfill({response});
      } catch {
        // The browser may have already cancelled the obsolete request.
      } finally {
        oldFinished.release();
      }
    } else if (holdCategory && path.includes('demo-board-secondary')) {
      holdCategory = false;
      const response = await route.fetch();
      categoryStarted.release();
      await categoryResponse.wait;
      await route.fulfill({response});
    } else {
      await route.continue();
    }
  });

  await openPhotos(page);
  const model = page.getByRole('combobox', {name: 'Model', exact: true});
  const part = page.getByLabel('Kind of part');
  const run = page.getByRole('button', {name: 'Inspect 1 photo', exact: true});
  const status = page.locator('#live-policy-status');
  const picked = page.getByRole('checkbox', {name: 'Include good-board.png'});
  await page.getByLabel('Add photos').setInputFiles(resolve(photos, 'good-board.png'));
  await expect(picked).toBeChecked();
  await expect(status).toHaveText('Pass below 0.1, defect from 0.3.');
  await model.selectOption('reference-orb-v2');
  await oldStarted.wait;
  await expect(status).toHaveText('Loading thresholds for this model?');
  await expect(run).toBeDisabled();
  await model.selectOption('reference-orb-v1');
  await expect(status).toHaveText('Pass below 0.1, defect from 0.3.');
  oldResponse.release();
  await oldFinished.wait;
  await expect(status).toHaveText('Pass below 0.1, defect from 0.3.');

  await part.selectOption('demo-board-secondary');
  await categoryStarted.wait;
  await expect(status).toHaveText('Loading thresholds for this model?');
  await expect(run).toBeDisabled();
  await expect(picked).toBeChecked();
  categoryResponse.release();
  await expect(run).toBeEnabled();
  await part.selectOption('demo-board');
  await model.selectOption('reference-orb-v2');
  await expect(status).toHaveText('Pass below 0.0005, defect from 0.0006.');

  const [created] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/api/v1/inspections')
      && response.request().method() === 'POST'),
    run.click(),
  ]);
  const job = await created.json();
  expect(created.status()).toBe(202);
  expect(job.modelVersion).toBe('reference-orb-v2');
  await context.setOffline(true);
  const reconnect = page.getByRole('button', {name: 'Reconnect'});
  await expect(reconnect).toBeVisible();
  await context.setOffline(false);
  const [refreshed] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/reference-orb-v2/policies')),
    reconnect.press('Enter'),
  ]);
  expect(refreshed.status()).toBe(200);
  await expect(picked).toBeChecked();
  await expect(model).toHaveValue('reference-orb-v2');
  await expect(status).toHaveText('Pass below 0.0005, defect from 0.0006.');
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
});

test('a failed first config read leaves the session mode unknown', async ({page}) => {
  let fail = true;
  await page.route('**/api/v1/config', route => fail ? route.fulfill({status: 503}) : route.continue());
  await page.goto('/');
  const reconnect = page.getByRole('button', {name: 'Reconnect'});
  await expect(reconnect).toBeVisible();
  await expect(page.getByText('Local session', {exact: true})).toHaveCount(0);
  await expect(page.getByText('Public demo', {exact: true})).toHaveCount(0);
  await expect(page.getByText(/Recorded results for three VisA circuit boards/)).toBeVisible();
  fail = false;
  await reconnect.press('Enter');
  const settings = await (await page.request.get('/api/v1/config')).json();
  await expect(page.getByText(settings.mode === 'demo' ? 'Public demo' : 'Local session',
    {exact: true})).toBeVisible();
});
