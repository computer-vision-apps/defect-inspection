import {useEffect, useState, type FormEvent} from 'react';
import {api, type Category, type PolicyEntry, type Validation, type ValidationImage} from './api';
import {datasetName, date, percent, score, t} from './copy';
import {PageTitle} from './inspection';
import {sliderMax, tally} from './policy';
import {ScrollRegion} from './scroll';

const fail = (exc: unknown) => exc instanceof Error ? exc.message : t('genericError');

function ScoreChart({images, low, high, top}: {images: ValidationImage[]; low: number; high: number; top: number}) {
  const width = 640;
  const x = (value: number) => 12 + (Math.min(value, top) / top) * (width - 24);
  const rows = {good: 36, defect: 88};
  const good = images.filter(item => item.label === 'good').length;
  return <svg role="img" viewBox={`0 0 ${width} 124`} className="score-chart"
    aria-label={t('scoreChartAlt', {good, defect: images.length - good})}>
    <text x="12" y="14" className="chart-label">{t('goodPhotos')}</text>
    <text x="12" y="66" className="chart-label">{t('defectivePhotos')}</text>
    <rect x={x(low)} y="20" width={Math.max(0, x(high) - x(low))} height="84" className="band"/>
    {images.map(item => item.score === null ? null : item.label === 'good' ?
      <circle key={item.id} cx={x(item.score)} cy={rows.good} r="5" className="dot good"/> :
      <path key={item.id} className="dot defect" d={`M${x(item.score)} ${rows.defect - 6} l6 6 l-6 6 l-6 -6 z`}/>)}
    <line x1={x(low)} x2={x(low)} y1="18" y2="106" className="cut"/>
    <line x1={x(high)} x2={x(high)} y1="18" y2="106" className="cut"/>
    <text x={x(low)} y="119" textAnchor="middle" className="chart-label">{score(low)}</text>
    <text x={x(high)} y="119" textAnchor="middle" className="chart-label">{score(high)}</text>
  </svg>;
}

export function ThresholdsScreen({reconnect}: {reconnect: number}) {
  const [categories, setCategories] = useState<Category[]>();
  const [categoryId, setCategoryId] = useState('');
  const [modelVersion, setModelVersion] = useState('');
  const [data, setData] = useState<Validation>();
  const [policies, setPolicies] = useState<PolicyEntry[]>([]);
  const [low, setLow] = useState(0);
  const [high, setHigh] = useState(0);
  const [note, setNote] = useState('');
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const category = categories?.find(item => item.id === categoryId);

  useEffect(() => {
    const stop = new AbortController();
    api.categories(stop.signal).then(found => {
      if (stop.signal.aborted) return;
      const real = found.filter(item => item.kind === 'real');
      setCategories(real);
      setCategoryId(current => current || real[0]?.id || '');
      setModelVersion(current => current || real[0]?.models[0]?.version || '');
    }).catch(exc => { if (!stop.signal.aborted) setError(fail(exc)); });
    return () => stop.abort();
  }, [reconnect]);

  useEffect(() => {
    if (!categoryId || !modelVersion) return;
    const stop = new AbortController();
    Promise.all([api.validation(categoryId, modelVersion, stop.signal), api.policies(categoryId, modelVersion, stop.signal)])
      .then(([scores, saved]) => {
        if (stop.signal.aborted) return;
        setData(scores);
        setPolicies(saved);
        setLow(saved.at(-1)?.low ?? 0);
        setHigh(saved.at(-1)?.high ?? 0);
        setError('');
      }).catch(exc => { if (!stop.signal.aborted) setError(fail(exc)); });
    return () => stop.abort();
  }, [categoryId, modelVersion]);

  const images = data?.images ?? [];
  const top = sliderMax(images);
  const ordered = low <= high;
  const counts = tally(images, ordered ? low : high, high);
  const share = images.length ? (counts.review / images.length) : null;

  function chooseCategory(id: string) {
    if (id === categoryId) return; // nothing changed, so nothing is re-fetched: keep what is already loaded
    setCategoryId(id);
    setModelVersion(categories?.find(item => item.id === id)?.models[0]?.version ?? '');
    setData(undefined);
    setStatus('');
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const latest = policies.at(-1)?.version ?? 1;
    setSaving(true);
    setError('');
    setStatus('');
    try {
      const saved = await api.savePolicy(categoryId, modelVersion, latest, low, high, note.trim());
      setPolicies(saved);
      setNote('');
      setStatus(t('savedPolicy', {version: saved.at(-1)?.version ?? latest}));
    } catch (exc) {
      setError(fail(exc));
      setPolicies(await api.policies(categoryId, modelVersion).catch(() => policies));
    } finally {
      setSaving(false);
    }
  }

  const slider = (id: string, label: string, value: number, set: (next: number) => void) =>
    <div className="slider-pair"><label htmlFor={id + '-range'}>{label}</label>
      <input id={id + '-range'} type="range" min={0} max={top} step={top / 500} value={Math.min(value, top)}
        onChange={event => set(Number(event.target.value))}/>
      <input id={id + '-number'} type="number" min={0} step="any" value={value} aria-label={label}
        aria-invalid={!ordered} onChange={event => set(Math.max(0, Number(event.target.value)))}/></div>;

  return <>
    <PageTitle title={t('thresholdsTitle')} intro={t('thresholdsIntro')} badge="realBadge"/>
    {error && <p className="notice error" role="alert">{error}</p>}
    {categories?.length === 0 ? <p className="notice" role="status">{t('noModels')}</p> :
      !category ? <p role="status">{error ? t('absent') : t('load')}</p> : <>
      <section className="panel setup" aria-label={t('batchSetup')}>
        <label>{t('product')}<select value={categoryId} onChange={event => chooseCategory(event.target.value)}>
          {categories?.map(item => <option key={item.id} value={item.id}>{item.datasetCategory} ({datasetName(item.dataset)})</option>)}
        </select></label>
        <label>{t('modelChoice')}<select value={modelVersion} onChange={event => setModelVersion(event.target.value)}>
          {category.models.map(item => <option key={item.version} value={item.version}>{t(`family_${item.family}`)}</option>)}
        </select></label>
      </section>
      <div className="evidence-grid">
        <section className="panel">
          <h2>{t('scoreChartTitle')}</h2>
          <p className="muted">{t('chosenOn', {total: images.length, good: counts.good, defect: counts.defective})}</p>
          {slider('low', t('passBelow'), low, setLow)}
          {slider('high', t('defectFrom'), high, setHigh)}
          {!ordered && <p className="notice error" role="alert">{t('thresholdOrder')}</p>}
          <ScoreChart images={images} low={Math.min(low, high)} high={high} top={top}/>
          <details><summary>{t('scoreTable')}</summary>
            <ScrollRegion label={t('scoreTableLabel')}><table aria-label={t('scoreTableLabel')}>
              <thead><tr><th>{t('photoName')}</th><th>{t('photoLabel')}</th><th>{t('defectKind')}</th>
                <th>{t('scoreLabel')}</th></tr></thead>
              <tbody>{[...images].sort((a, b) => (b.score ?? -1) - (a.score ?? -1)).map(item => <tr key={item.id}>
                <th scope="row">{item.id}</th><td>{item.label === 'good' ? t('sampleGood') : t('defectivePhotos')}</td>
                <td>{item.defectType ?? t('absent')}</td>
                <td>{item.score === null ? t('noScore') : score(item.score)}</td></tr>)}</tbody>
            </table></ScrollRegion></details>
        </section>
        <aside className="panel" aria-live="polite" aria-label={t('thresholdsTitle')}>
          <h2>{t('thresholdsTitle')}</h2>
          <dl className="counts">
            <div><dt>{t('falseAccept')}</dt><dd>{t('faResult', {count: counts.falseAccepts, total: counts.defective})}</dd></div>
            <div><dt>{t('falseReject')}</dt><dd>{t('frResult', {count: counts.falseRejects, total: counts.good})}</dd></div>
            <div><dt>{t('reviewShare')}</dt><dd>{t('reviewResult', {count: counts.review, total: images.length,
              share: percent(share)})}</dd></div>
          </dl>
          <form className="form-stack" onSubmit={event => void save(event)}>
            <h3>{t('savePolicyTitle')}</h3>
            <label>{t('policyNoteLabel')}<input value={note} maxLength={400} required placeholder={t('policyNotePlaceholder')}
              onChange={event => setNote(event.target.value)}/></label>
            <button className="button primary" disabled={saving || !ordered || !note.trim()}>{t('saveAsVersion')}</button>
            {status && <p role="status">{status}</p>}
          </form>
        </aside>
      </div>
      <section className="panel">
        <h2>{t('savedVersions')}</h2>
        <ScrollRegion label={t('savedVersions')}><table>
          <thead><tr><th>{t('policyChoice')}</th><th>{t('passBelow')}</th><th>{t('defectFrom')}</th>
            <th>{t('falseAccept')}</th><th>{t('falseReject')}</th><th>{t('reviewShare')}</th><th>{t('policyNoteLabel')}</th></tr></thead>
          <tbody>{policies.map(item => <tr key={item.version}>
            <th scope="row">{t('versionRow', {version: item.version})}{item.builtIn && <> · {t('builtInRow')}</>}
              {item.createdAt && <span className="muted"> · {date(item.createdAt)}</span>}</th>
            <td>{score(item.low)}</td><td>{score(item.high)}</td>
            <td>{item.counts.falseAccepts} / {item.counts.defective}</td>
            <td>{item.counts.falseRejects} / {item.counts.good}</td>
            <td>{item.counts.reviewRequired} / {item.counts.total}</td>
            <td>{item.builtIn ? t('defaultNote') : item.note}</td></tr>)}</tbody>
        </table></ScrollRegion>
      </section>
    </>}
  </>;
}
