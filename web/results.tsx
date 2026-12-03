import {useEffect, useState} from 'react';
import {api, type Category, type RealEvaluation, type RealModelResult} from './api';
import {datasetName, date, fixed3, percent, score, t} from './copy';
import {PageTitle} from './inspection';
import {ScrollRegion} from './scroll';

export type Prefill = {category: string; model: string; asset: string};
type Failure = {id: string; kind: 'false_accept' | 'false_reject' | 'unscored'; score: number | null;
  defectType: string | null};

const fail = (exc: unknown) => exc instanceof Error ? exc.message : t('genericError');
const ratio = (value: number, total: number) => t('countOf', {value, total});

function failures(result: RealModelResult): Failure[] {
  return result.images.flatMap(item => {
    const kind = item.score === null ? 'unscored' : item.label === 'defect' && item.candidate === 'PASS_CANDIDATE' ?
      'false_accept' : item.label === 'good' && item.candidate === 'DEFECT_CANDIDATE' ? 'false_reject' : undefined;
    return kind ? [{id: item.id, kind, score: item.score, defectType: item.defectType}] : [];
  });
}

function ModelRow({version, result}: {version: string; result: RealModelResult}) {
  const op = result.operatingPoint;
  const coverage = result.scoreCoverage;
  return <tr>
    <th scope="row">{t(`family_${result.family}`)}<span className="muted"> · {version}</span></th>
    <td>{fixed3(result.imageAuroc)}{coverage && <small className="coverage-count">
      {t('imageCoverage', {defective: ratio(coverage.defective, op.defective), good: ratio(coverage.good, op.good)})}
    </small>}</td>
    <td>{fixed3(result.pixelAuroc)}{coverage && <small className="coverage-count">
      {t('pixelCoverage', {masks: ratio(coverage.pixelMasks, op.defective), good: ratio(coverage.pixelGood, op.good)})}
    </small>}</td>
    <td>{ratio(result.unscored, op.total)}</td>
    <td>{ratio(op.falseAccepts, op.defective)}</td><td>{ratio(op.falseRejects, op.good)}</td>
    <td>{ratio(op.reviewRequired, op.total)}</td>
    <td>{t('milliseconds', {value: Math.round(result.latency.p50Ms)})}</td>
    <td>{t('milliseconds', {value: Math.round(result.latency.p95Ms)})}</td>
  </tr>;
}

function DefectTable({result}: {result: RealModelResult}) {
  const rows = Object.entries(result.byDefect);
  return <ScrollRegion label={t('byDefectType')}><table>
    <thead><tr><th>{t('defectKind')}</th><th>{t('flaggedShare')}</th><th>{t('caughtShare')}</th></tr></thead>
    <tbody>{rows.map(([name, row]) => <tr key={name}>
      <th scope="row">{name} <span className="muted">({row.images})</span></th>
      <td>{ratio(row.flagged, row.images)} ({percent(row.flaggedRecall)})</td>
      <td>{ratio(row.flagged + row.review, row.images)} ({percent(row.caughtRecall)})</td></tr>)}</tbody>
  </table></ScrollRegion>;
}

function Report({category, report, onInspect}: {
  category: Category; report: RealEvaluation; onInspect: (pick: Prefill) => void;
}) {
  const entries = Object.entries(report.models);
  return <section className="panel spaced" aria-labelledby={'report-' + category.id}>
    <div className="section-heading"><div><h2 id={'report-' + category.id}>
      {category.datasetCategory} <span className="muted">({datasetName(category.dataset)})</span></h2>
      <p>{t('datasetCredit', {dataset: datasetName(category.dataset), license: report.license})}
        {' '}{t('testPhotos', {count: report.testImages})}</p></div>
      <span className="muted">{t('evaluatedOn', {date: date(report.evaluatedAt), cpu: report.environment.cpu})}
        {report.environment.peakWorkingSetMiB !== null && ' ' + t('peakMemory', {mib: Math.round(report.environment.peakWorkingSetMiB)})}</span>
    </div>
    <ScrollRegion label={t('resultsTitle')}><table>
      <thead><tr><th>{t('modelColumn')}</th><th>{t('imageAuroc')}</th><th>{t('pixelAuroc')}</th>
        <th>{t('unscoredPhotos')}</th>
        <th>{t('missedDefects')}</th><th>{t('flaggedGood')}</th><th>{t('sentToReview')}</th>
        <th>{t('medianTime')}</th><th>{t('slowTime')}</th></tr></thead>
      <tbody>{entries.map(([version, result]) => <ModelRow key={version} version={version} result={result}/>)}</tbody>
    </table></ScrollRegion>
    {Object.entries(report.skippedModels ?? {}).map(([version, entry]) =>
      <p className="muted" key={version}>{t('skippedEvaluation', {model: t(`family_${entry.family}`), version})}</p>)}
    {entries.map(([version, result]) => {
      const list = failures(result);
      return <details key={version}><summary>{t(`family_${result.family}`)} · {t('byDefectType')}</summary>
        <DefectTable result={result}/>
        <h3>{t('failuresTitle')}</h3><p className="muted">{t('failuresIntro')}</p>
        {list.length === 0 ? <p>{t('noFailures')}</p> : <ScrollRegion label={t('failuresTitle')}><table>
          <thead><tr><th>{t('photoName')}</th><th>{t('failuresTitle')}</th><th>{t('defectKind')}</th>
            <th>{t('scoreLabel')}</th><th/></tr></thead>
          <tbody>{list.slice(0, 12).map(item => <tr key={item.id}>
            <th scope="row">{item.id}</th><td>{t(`failure_${item.kind}`)}</td>
            <td>{item.defectType ?? t('absent')}</td>
            <td>{item.score === null ? t('noScore') : score(item.score)}</td>
            <td><button className="text-button" aria-label={t('inspectThis') + ': ' + item.id}
              onClick={() => onInspect({category: category.id, model: version, asset: 's-' + item.id})}>
              {t('inspectThis')}</button></td></tr>)}</tbody>
        </table></ScrollRegion>}
      </details>;
    })}
  </section>;
}

export function ResultsScreen({reconnect, onInspect, children}: {
  reconnect: number; onInspect: (pick: Prefill) => void; children: React.ReactNode;
}) {
  const [reports, setReports] = useState<{category: Category; report: RealEvaluation | null}[]>();
  const [error, setError] = useState('');

  useEffect(() => {
    const stop = new AbortController();
    void (async () => {
      try {
        const real = (await api.categories(stop.signal)).filter(item => item.kind === 'real');
        const loaded = await Promise.all(real.map(async category => ({category,
          report: await api.realEvaluation(category.id, stop.signal).catch(() => null)})));
        if (!stop.signal.aborted) setReports(loaded);
      } catch (exc) {
        if (!stop.signal.aborted) setError(fail(exc));
      }
    })();
    return () => stop.abort();
  }, [reconnect]);

  return <>
    <PageTitle title={t('resultsTitle')} intro={t('resultsIntro')} badge="realBadge"/>
    {error && <p className="notice error" role="alert">{error}</p>}
    {!reports && !error && <p role="status">{t('loadingResults')}</p>}
    {reports?.map(({category, report}) => report ?
      <Report key={category.id} category={category} report={report} onInspect={onInspect}/> :
      <section className="panel spaced" key={category.id}><h2>{category.datasetCategory}
        <span className="muted"> ({datasetName(category.dataset)})</span></h2><p>{t('noRealResults')}</p></section>)}
    {children}
  </>;
}
