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
export const percent = (value: number | null) => value === null ? t('absent') : percents.format(value);
export const date = (value: string) => {
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? t('dateUnavailable') :
    new Intl.DateTimeFormat('en', {dateStyle: 'medium', timeStyle: 'short'}).format(parsed);
};
