// Capture the screenshots used in the README and the user guide from a running server that has fitted models.
//
//   python -m backend.serve          (in one terminal, with the models in artifacts/)
//   node tools/screenshots.mjs       (in another; writes docs/images/*.png)
//
// The photos come from the VisA "pcb1" and "capsules" test splits (CC BY 4.0). For the main pictures the script picks the
// defective photo that the model scores highest and the good photo it scores lowest, so they show the model working
// as intended. The README says so, and the results table shows how often it does not.
import {mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {chromium} from '@playwright/test';

const base = process.env.BASE_URL ?? 'http://127.0.0.1:8060';
const out = resolve('docs', 'images');
mkdirSync(out, {recursive: true});

const browser = await chromium.launch({channel: 'msedge'});
const page = await browser.newPage({viewport: {width: 1280, height: 900}});
const shot = (name, target = page) => target.screenshot({path: resolve(out, name)});
const open = async (screen, heading) => {
  await page.getByRole('button', {name: screen, exact: true}).click();
  await page.getByRole('heading', {name: heading, level: 1}).waitFor();
};

async function openSamples() {
  const details = page.locator('details.samples');
  if (!(await details.evaluate(element => element.open))) await page.getByText('Sample photos').first().click();
}

async function pick(ids) {
  await openSamples();
  for (const id of ids) {
    const box = page.getByLabel('Include ' + id, {exact: true});
    while (await box.count() === 0) await page.getByRole('button', {name: 'Show more'}).click();
    await box.check();
  }
}

async function choose(category, model) {
  await page.getByLabel('Kind of part').waitFor();
  await page.getByLabel('Kind of part').selectOption(category);
  await page.locator('.setup label').filter({hasText: /^Model/}).locator('select').selectOption({label: model});
}

async function run(count) {
  await page.getByRole('button', {name: `Inspect ${count} photos`}).click();
  await page.getByText('Completed', {exact: true}).waitFor();
}

async function best(category, family) {
  const report = await page.evaluate(async id => (await fetch(`/api/v1/categories/${id}/evaluation`)).json(), category);
  const model = Object.values(report.models).find(item => item.family === family);
  const scored = label => model.images.filter(item => item.label === label && item.score !== null);
  return {
    defect: scored('defect').reduce((a, b) => a.score > b.score ? a : b),
    good: scored('good').reduce((a, b) => a.score < b.score ? a : b),
  };
}

page.on('pageerror', error => console.log('page error:', error.message));
try {
  await page.goto(base + '/');
  await page.getByRole('heading', {name: 'Inspect photos', level: 1}).waitFor();

  // Inspect photos with PaDiM on a PCB.
  const pcb = await best('visa-pcb1', 'padim');
  console.log('pcb1 defect', pcb.defect.id, pcb.defect.score, 'good', pcb.good.id, pcb.good.score);
  await choose('visa-pcb1', 'PaDiM');
  await openSamples();
  await shot('setup.png', page.locator('.setup'));
  await pick([pcb.defect.id, pcb.good.id]);
  await run(2);
  await page.getByRole('button', {name: 'Show ' + pcb.defect.id}).click();
  await page.getByRole('heading', {name: 'Result for ' + pcb.defect.id}).scrollIntoViewIfNeeded();
  await page.waitForTimeout(600);
  await shot('inspect.png');
  await shot('heat-map.png', page.locator('.evidence-grid').first());

  // A recorded decision and its history.
  await page.getByRole('combobox', {name: 'Disposition', exact: true}).selectOption('reject');
  await page.getByLabel('Review reason').fill('The heat map marks a spot outside the board edge. Checking the part.');
  await page.getByRole('button', {name: 'Save disposition'}).click();
  await page.getByText('Disposition saved.').waitFor();
  await page.getByRole('combobox', {name: 'Disposition', exact: true}).selectOption('hold');
  await page.getByLabel('Review reason').fill('Keeping it back until a second person has looked.');
  await page.getByRole('button', {name: 'Save disposition'}).click();
  await page.getByText('Review history (2)').click();
  await shot('decision.png', page.locator('section').filter({has: page.getByRole('heading', {name: 'Reviewer disposition'})}));

  // Alignment: the reference model works on the PCB and gives up on a bottle seen from above.
  await page.reload();
  await page.getByRole('heading', {name: 'Inspect photos', level: 1}).waitFor();
  await choose('visa-pcb1', 'Reference difference');
  await pick([pcb.good.id]);
  await run(1);
  await page.getByRole('heading', {name: 'Result for ' + pcb.good.id}).scrollIntoViewIfNeeded();
  await shot('alignment-ok.png', page.locator('.evidence-grid').first());
  // Only VisA photos (CC BY 4.0) are used in the pictures: MVTec AD forbids commercial use and requires sharing alike.
  const capsules = await page.evaluate(async () => {
    const report = await (await fetch('/api/v1/categories/visa-capsules/evaluation')).json();
    const model = Object.values(report.models).find(item => item.family === 'reference');
    return model.images.find(item => item.reason === 'alignment_failed' && item.label === 'good');
  });
  await choose('visa-capsules', 'Reference difference');
  await pick([capsules.id]);
  await run(1);
  await page.getByRole('heading', {name: 'Result for ' + capsules.id}).scrollIntoViewIfNeeded();
  await shot('alignment-failed.png', page.locator('.evidence-grid').first());

  // Cancel and retry: start a large batch and cancel it straight away, then reload to show the saved state.
  const cancelled = await page.evaluate(async () => {
    const cats = await (await fetch('/api/v1/categories')).json();
    const pcbCat = cats.find(item => item.id === 'visa-pcb1');
    const samples = (await (await fetch('/api/v1/categories/visa-pcb1/samples')).json()).slice(0, 24);
    for (let attempt = 0; attempt < 8; attempt += 1) {
      const response = await fetch('/api/v1/inspections', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({category: 'visa-pcb1', assetIds: samples.map(item => item.id), policyVersion: 1,
          modelVersion: pcbCat.models.find(item => item.family === 'padim').version,
          requestKey: crypto.randomUUID()})});
      const job = await response.json();
      await fetch(`/api/v1/inspections/${job.id}/cancel`, {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({expectedAttempt: job.attempt})});
      const after = await (await fetch(`/api/v1/inspections/${job.id}`)).json();
      if (after.status === 'cancelled' && after.findings.length < 24) return {id: job.id, done: after.findings.length};
      await new Promise(resolveWait => setTimeout(resolveWait, 1500));
    }
    return null;
  });
  console.log('cancelled batch', cancelled);
  await page.reload();
  await page.getByRole('heading', {name: 'Inspect photos', level: 1}).waitFor();
  await page.getByText('Cancelled', {exact: true}).first().waitFor();
  await page.getByRole('button', {name: 'Retry unfinished views'}).scrollIntoViewIfNeeded();
  await shot('cancelled.png', page.locator('.job-strip'));

  // Thresholds, results and the synthetic tray screens.
  await open('Thresholds', 'Thresholds');
  await page.getByLabel('Kind of part').selectOption('visa-pcb1');
  await page.waitForTimeout(600);
  await shot('thresholds.png');
  await open('Results', 'Results');
  await page.getByRole('heading', {name: 'pcb1'}).waitFor();
  await page.waitForTimeout(600);
  await shot('results.png');
  await open('Tray dataset', 'Tray dataset');
  await page.getByRole('combobox', {name: 'Split', exact: true}).selectOption('validation');
  await page.getByRole('button', {name: 'B05-P02-V1', exact: true}).click();
  await page.waitForTimeout(600);
  await shot('tray-dataset.png');

} catch (error) {
  await page.screenshot({path: resolve(out, '_failure.png')});
  throw error;
} finally {
  await browser.close();
}
