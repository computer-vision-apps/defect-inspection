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

const photos = resolve('.local', 'e2e', 'photos');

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
  await expect(page.getByText('Completed', {exact: true})).toBeVisible();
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
  await expect(page.getByText('No real-photo results for this part yet.')).toBeVisible();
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
  const playback = page.locator('summary').filter({hasText: 'Real photo playback'});
  await playback.focus();
  await expect(playback).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Recorded results for three VisA circuit boards.', {exact: false})).toBeVisible();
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
