import {useEffect, useState} from 'react';
import {api, CANDIDATES, LABELS, MODELS, MODEL_LABEL, photo, type Evaluation, type Metrics, type Model, type Policy} from './api';
import {date, number, percent, t} from './copy';
import {ModelSelect, PageTitle} from './inspection';
import {ScrollRegion} from './scroll';

type Series = {id: string; label: string; stats: Metrics};
const POLICIES = {'selected': 'selectedPolicy', review_light: 'review_light',
  review_first: 'review_first', single_cut: 'single_cut'} as const;

function count(value: number, total: number) {
  return t('countOf', {value, total});
}

export function EvaluationScreen({reconnect, onExample, embedded = false}: {
  reconnect: number; onExample: (id: string) => void; embedded?: boolean;
}) {
  const [version, setVersion] = useState<Model>('reference-v1');
  const [runs, setRuns] = useState<Evaluation[]>([]);
  const [policy, setPolicy] = useState<Policy['policy']>('selected');
  const [failed, setFailed] = useState('');
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const stop = new AbortController();
    void Promise.all(MODELS.map(model => api.evaluation(model, stop.signal))).then(next => {
      if (!stop.signal.aborted) { setRuns(next); setFailed(''); }
    }, exc => {
      if (!stop.signal.aborted) setFailed(exc instanceof Error ? exc.message : t('genericError'));
    });
    return () => stop.abort();
  }, [reconnect, refresh]);

  const run = runs.find(item => item.version === version);
  const selected = run?.calibration.find(item => item.policy === policy);
  return <>
    {embedded ? <div className="page-title"><div><h2 className="synthetic-heading">{t('syntheticSection')}</h2>
      <p>{t('syntheticNote')}</p></div><span className="data-badge">{t('synthetic')}</span></div> :
      <PageTitle title={t('evaluationTitle')} intro={t('evaluationIntro')}/>}
    {failed && <p className="notice error" role="alert">{failed} <button className="button"
      onClick={() => {setFailed(''); setRefresh(value => value + 1);}}>{t('reconnect')}</button></p>}
    {!run && !failed && <p role="status">{t('loadingResults')}</p>}
    {run && selected && <>
      <div className="panel setup"><div className="setup-context"><strong>{t('heldOut')}</strong>
        <span>{t('evaluated', {date: date(run.evaluatedAt)})}</span></div>
        <ModelSelect label="byModel" value={version} onChange={value => {setVersion(value); setPolicy('selected');}}/>
      </div>
      <div className="stat-grid"><RateTile label={t('falseAccept')} value={run.results.views.falseAccepts}
        total={run.results.views.defective} rate={run.results.views.falseAcceptRate}/>
      <RateTile label={t('falseReject')} value={run.results.views.falseRejects} total={run.results.views.acceptable}
        rate={run.results.views.falseRejectRate}/>
      <RateTile label={t('reviewLoad')} value={run.results.views.reviewRequired} total={run.results.views.total}
        rate={run.results.views.reviewRate}/></div>
      <SummaryTable title={t('compared')} rows={runs.map(item => ({id: item.version,
        label: t(MODEL_LABEL[item.version]), stats: item.results.views}))}/>
      <div className="work-grid">
        <Confusion stats={run.results.views}/>
        <section className="panel">
          <h2>{t('objectLevel')}</h2><p>{t('objectRule')}</p>
          <MetricDetails stats={run.results.objects}/>
        </section>
      </div>
      <div className="work-grid">
        <SummaryTable title={t('perBatch')} rows={Object.entries(run.results.byBatch).map(([id, stats]) => ({id, label: id, stats}))}/>
        <SummaryTable title={t('perCondition')} rows={Object.entries(run.results.byCondition)
          .map(([id, stats]) => ({id, label: t(id as keyof typeof run.results.byCondition), stats}))}/>
      </div>
      <section className="panel">
        <h2>{t('validationOnly')}</h2><p>{t('validationIntro')}</p>
        <label>{t('validationPolicy')}<select value={policy} onChange={event => {
          const next = run.calibration.find(row => row.policy === event.target.value);
          if (next) setPolicy(next.policy);
        }}>{run.calibration.map(row => <option key={row.policy} value={row.policy}>{t(POLICIES[row.policy])}</option>)}</select></label>
        <div className="threshold-viz">
          <div className="threshold-rail" aria-hidden="true" style={{
            background: 'linear-gradient(90deg, #78c4a4 ' + selected.low*100 + '%, #efc679 ' +
            selected.low*100 + '% ' + selected.high*100 + '%, #d78680 ' + selected.high*100 + '%)',
          }}/>
          <div><span>{t('passKey')} <strong>{number(selected.low)}</strong></span>
            <span>{t('defectKey')} <strong>{number(selected.high)}</strong></span></div>
        </div>
        <MetricDetails stats={selected}/>
      </section>
      <div className="work-grid"><ModelCard run={run}/><Performance run={run}/></div>
      <section className="panel">
        <h2>{t('gallery')}</h2>
        {!run.results.examples.length && <p>{t('noExamples')}</p>}
        <div className="failure-grid">{run.results.examples.map(example => <article key={example.id} className="failure">
          <img src={photo(example.id)} alt={t('sourceAlt', {id: example.id})} loading="lazy" width={320} height={224}/>
          <div><strong>{t(example.kind === 'unusable' ? 'unusableExample' : example.kind)}</strong>
            <p>{t(example.label)} {t('connector')} {t(example.candidate)}</p>
            <p>{t('scoreAndRegion', {score: number(example.score), region: example.topRegion ?? t('absent')})}</p>
            <button className="text-button" onClick={() => onExample(example.id)}>{t('failureCase', {id: example.id})}</button></div>
        </article>)}</div>
      </section>
    </>}
  </>;
}

function RateTile({label, value, total, rate}: {label: string; value: number; total: number; rate: number | null}) {
  return <article className="stat"><span>{label}</span><strong>{count(value, total)}</strong><span>{percent(rate)}</span></article>;
}

function SummaryTable({title, rows}: {title: string; rows: Series[]}) {
  return <section className="panel spaced">
    <h2>{title}</h2><ScrollRegion label={title}><table>
      <thead><tr><th scope="col">{t('batch')}</th><th scope="col">{t('falseAccept')}</th>
        <th scope="col">{t('falseReject')}</th><th scope="col">{t('reviewLoad')}</th><th scope="col">{t('unusable')}</th></tr></thead>
      <tbody>{rows.map(({id, label, stats}) => <tr key={id}><th scope="row">{label}</th>
        <td>{count(stats.falseAccepts, stats.defective)}</td><td>{count(stats.falseRejects, stats.acceptable)}</td>
        <td>{count(stats.reviewRequired, stats.total)}</td><td>{stats.unusableViews}</td></tr>)}</tbody>
    </table></ScrollRegion>
  </section>;
}

function Confusion({stats}: {stats: Metrics}) {
  return <section className="panel">
    <h2>{t('confusion')}</h2><ScrollRegion label={t('confusion')}><table>
      <thead><tr><th scope="col">{t('actual')}</th>{CANDIDATES.map(state => <th scope="col" key={state}>{t(state)}</th>)}</tr></thead>
      <tbody>{LABELS.map(label => <tr key={label}><th scope="row">{t(label)}</th>
        {CANDIDATES.map(state => <td key={state}>{stats.matrix[label][state]}</td>)}
      </tr>)}</tbody>
    </table></ScrollRegion>
    <p className="muted">{t('notes')}</p>
  </section>;
}

function MetricDetails({stats}: {stats: Metrics}) {
  return <dl className="metric-details">
    <div><dt>{t('falseAccept')}</dt><dd>{count(stats.falseAccepts, stats.defective)}</dd></div>
    <div><dt>{t('falseReject')}</dt><dd>{count(stats.falseRejects, stats.acceptable)}</dd></div>
    <div><dt>{t('reviewLoad')}</dt><dd>{count(stats.reviewRequired, stats.total)}</dd></div>
    <div><dt>{t('precision')}</dt><dd>{percent(stats.precision)}</dd></div>
    <div><dt>{t('recall')}</dt><dd>{percent(stats.recall)}</dd></div>
  </dl>;
}

function ModelCard({run}: {run: Evaluation}) {
  const [low, high] = run.results.thresholds;
  return <section className="panel">
    <h2>{t('modelCard')}</h2><p>{t('modelCardText')}</p>
    <dl className="metric-details">
      <div><dt>{t('modelVersion')}</dt><dd>{run.version}</dd></div>
      <div><dt>{t('trainBatches')}</dt><dd>{run.trainBatches.join(', ')}</dd></div>
      <div><dt>{t('validationBatches')}</dt><dd>{run.validationBatches.join(', ')}</dd></div>
      <div><dt>{t('testBatches')}</dt><dd>{run.testBatches.join(', ')}</dd></div>
      <div><dt>{t('passKey')}</dt><dd>{number(low)}</dd></div>
      <div><dt>{t('defectKey')}</dt><dd>{number(high)}</dd></div>
    </dl>
    <details><summary>{t('artifact')}</summary><code className="hash">{run.results.modelSha256}</code></details>
  </section>;
}

function Performance({run}: {run: Evaluation}) {
  const loc = run.results.localization;
  const latency = run.results.latency;
  return <section className="panel">
    <h2>{t('latency')}</h2><p>{run.environment.cpu}</p>
    <dl className="metric-details">
      {([['first', latency.firstMs], ['p50', latency.p50Ms], ['p95', latency.p95Ms]] as const).map(([key, value]) =>
        <div key={key}><dt>{t(key)}</dt><dd>{t('unitsMs', {value: number(value)})}</dd></div>)}
      <div><dt>{t('rate')}</dt><dd>{number(latency.warmViewsPerSecond)}</dd></div>
    </dl>
    <h3>{t('localization')}</h3>
    <dl className="metric-details">
      <div><dt>{t('iou')}</dt><dd>{number(loc.meanIouIncludingMisses)}</dd></div>
      <div><dt>{t('iouLocalized')}</dt><dd>{number(loc.meanIouWhenLocalized)}</dd></div>
      <div><dt>{t('iouCount')}</dt><dd>{count(loc.iouAtLeastHalf, loc.annotatedDefectiveViews)}</dd></div>
    </dl>
  </section>;
}
