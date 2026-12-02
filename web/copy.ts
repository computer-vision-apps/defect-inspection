import content from '../public/defect-inspection.model.json';

const english = content.locales.en;
export type CopyKey = keyof typeof english;
type Values = Record<string, string | number>;

if (content.schemaVersion !== 1 || content.defaultLocale !== 'en' ||
    Object.values(english).some(value => typeof value !== 'string' || value.length === 0)) {
  throw new Error('Invalid workspace content model');
}

export function t(key: CopyKey, values: Values = {}): string {
  return english[key].replace(/\{([a-z]+)\}/gi, (_match, name: string) => String(values[name] ?? english.absent));
}

export function message(code: string): string {
  return Object.hasOwn(english, code) ? t(code as CopyKey) : t('genericError');
}

const units = new Intl.NumberFormat('en', {maximumFractionDigits: 3});
const percents = new Intl.NumberFormat('en', {style: 'percent', maximumFractionDigits: 1});
export const number = (value: number | null) => value === null ? t('absent') : units.format(value);
const scores = new Intl.NumberFormat('en', {maximumSignificantDigits: 4});
/** Anomaly scores keep four significant digits, so a 0.0123 and a 13.75 both stay readable. */
export const score = (value: number) => scores.format(value);
const fixed = new Intl.NumberFormat('en', {minimumFractionDigits: 3, maximumFractionDigits: 3});
/** Rankings such as AUROC always show three decimals, so 0.5 reads as 0.500. */
export const fixed3 = (value: number | null) => value === null ? t('absent') : fixed.format(value);
const datasets: Record<string, string> = {visa: 'VisA', mvtec: 'MVTec AD'};
export const datasetName = (id: string) => datasets[id] ?? id;
export const percent = (value: number | null) => value === null ? t('absent') : percents.format(value);
export const date = (value: string) => {
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? t('dateUnavailable') :
    new Intl.DateTimeFormat('en', {dateStyle: 'medium', timeStyle: 'short'}).format(parsed);
};
