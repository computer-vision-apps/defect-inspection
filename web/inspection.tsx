import {useState, type FormEvent} from 'react';
import {active, evidence, MODELS, MODEL_LABEL, photo, type Disposition, type Finding, type Job,
  type JobSummary, type Model} from './api';
import {date, number, percent, t, message} from './copy';
import {ScrollRegion} from './scroll';

export function ModelSelect({value, onChange, label = 'model'}: {
  value: Model; onChange: (value: Model) => void; label?: 'model' | 'byModel';
}) {
  return <label>{t(label)}<select value={value} onChange={event => {
    const next = MODELS.find(model => model === event.target.value);
    if (next) onChange(next);
  }}>{MODELS.map(model => <option key={model} value={model}>{t(MODEL_LABEL[model])}</option>)}</select></label>;
}

export function BoxText({box}: {box: readonly number[]}) {
  const [x, y, w, h] = box;
  return <>{t('boxValue', {x, y, w, h})}</>;
}

export function CandidateBadge({finding}: {finding?: Finding}) {
  return finding ? <span className={'pill ' + finding.candidate}><i aria-hidden="true"/>{t(finding.candidate)}</span> :
    <span className="muted">{t('unfinished')}</span>;
}

export function PageTitle({title, intro, badge = 'synthetic'}: {title: string; intro: string;
  badge?: 'synthetic' | 'realBadge'}) {
  return <div className="page-title"><div><h1>{title}</h1><p>{intro}</p></div><span className="data-badge">{t(badge)}</span></div>;
}

export type ReviewAction = (asset: string, expected: number, disposition: Disposition, reason: string) => Promise<void>;
type Props = {
  job?: Job; jobs: JobSummary[]; selected: string[]; model: Model; busy: boolean;
  onModel: (model: Model) => void; onEdit: () => void; onRun: () => void; onOpen: (id: string) => void;
  onAttempt: (action: 'cancel' | 'retry') => void; onReview: ReviewAction;
};

export function Inspection(props: Props) {
  const {job, jobs, selected, model, busy, onModel, onEdit, onRun, onOpen, onAttempt, onReview} = props;
  const [choice, setChoice] = useState<string>();
  const finding = job?.findings.find(item => item.assetId === choice) ?? job?.findings[0];
  return <>
    <PageTitle title={t('workspace')} intro={t('workIntro')}/>
    <section className="panel setup" aria-label={t('batchSetup')}>
      <div className="setup-context"><strong>{t('batchSetup')}</strong>
        <span>{t('selected', {count: selected.length})} <button className="text-button" onClick={onEdit}>{t('editSelection')}</button></span>
      </div>
      <ModelSelect value={model} onChange={onModel}/>
      <button className="button primary" disabled={busy || selected.length === 0 || Boolean(job && active(job.status))}
        onClick={() => {setChoice(undefined); onRun();}}>{t('run')}</button>
    </section>
    <div className="stat-grid">
      <article className="stat"><span>{t('viewsProcessed')}</span><strong>{job ? t('progress', {done: job.findings.length, total: job.assets.length}) : t('absent')}</strong></article>
      <article className="stat"><span>{t('needsReview')}</span><strong>{job ? job.findings.filter(item => item.candidate === 'REVIEW_REQUIRED').length : t('absent')}</strong></article>
      <article className="stat"><span>{t('reviewerDecisions')}</span><strong>{job ? job.findings.filter(item => item.reviews.length).length : t('absent')}</strong></article>
    </div>
    {job && <div className="job-strip">
      <p aria-live="polite"><strong>{t('statusLabel')}</strong> <span className="pill">{t(job.status)}</span>
        <code>{job.modelVersion}</code></p>
      {active(job.status) && <button className="button" disabled={busy} onClick={() => onAttempt('cancel')}>{t('cancel')}</button>}
      {(job.status === 'cancelled' || job.status === 'failed') && <button className="button" disabled={busy || job.attempt >= 5}
        onClick={() => onAttempt('retry')}>{t('retry')}</button>}
    </div>}
    {job?.error && <p className="notice error" role="status">{message(job.error)}</p>}
    {job?.status === 'cancelled' && <p className="notice" role="status">{t('cancelledHelp')}</p>}
    {job && finding ? <>
      <div className="evidence-grid">
        <EvidenceImages key={job.id + finding.assetId} job={job} finding={finding}/>
        <EvidenceSummary finding={finding} version={job.modelVersion}/>
      </div>
      <div className="work-grid">
        <Findings job={job} selected={finding.assetId} onSelect={setChoice}/>
        <ReviewForm key={job.id + finding.assetId} finding={finding} disabled={busy || active(job.status)} onSave={onReview}/>
      </div>
    </> : <>
      <Previews selected={job?.assets ?? selected}/>
      {job && <Findings job={job} onSelect={setChoice}/>}
    </>}
    <section className="panel batch-history">
      <h2>{t('batchHistory')}</h2>
      {!jobs.length ? <p className="muted">{t('noHistory')}</p> :
        <label>{t('selectJob')}<select value={job?.id ?? ''} disabled={busy} onChange={event => {
          setChoice(undefined); onOpen(event.target.value);
        }}>
          {jobs.map(item => <option key={item.id} value={item.id}>
            {[date(item.createdAt), t(item.status), t(MODEL_LABEL[item.model as Model] ?? 'reference'), item.id.slice(0, 6)].join(t('connector'))}
          </option>)}
        </select></label>}
    </section>
  </>;
}

function Previews({selected}: {selected: string[]}) {
  return <section className="panel">
    <h2>{t('previewTitle')}</h2><p className="muted">{t(selected.length ? 'previewIntro' : 'emptySelection')}</p>
    <div className="photo-grid">{selected.slice(0, 2).map(asset => <figure key={asset}>
      <figcaption>{asset}</figcaption>
      <img src={photo(asset)} alt={t('sourceAlt', {id: asset})} width={320} height={224}/>
    </figure>)}</div>
  </section>;
}

function EvidenceImages({job, finding}: {job: Job; finding: Finding}) {
  return <section className="panel image-panel">
    <div className="section-heading"><div><h2>{t('evidence')}</h2><p>{t('evidenceIntro')}</p></div><code>{finding.assetId}</code></div>
    <div className="photo-grid">
      <figure><figcaption>{t(finding.reason ? 'photo' : 'source')}</figcaption>
        <img src={evidence(job.id, finding.assetId, 'aligned')}
          alt={t(finding.reason ? 'sourceAlt' : 'location', {id: finding.assetId})} width={320} height={224}/></figure>
      <figure><figcaption>{t('residual')}</figcaption>
        <img src={evidence(job.id, finding.assetId, 'overlay')} alt={finding.topRegion ?
          t('overlayFor', {id: finding.assetId, region: finding.topRegion}) : t('noOverlay', {id: finding.assetId})}
          width={320} height={224}/></figure>
    </div>
    {finding.reason ? <p className="notice">{t(finding.reason)}</p> : <>
      <div className="legend" aria-label={t('envelope')}><span>{t('lowMap')}</span><i/><span>{t('highMap')}</span></div>
      <p className="muted">{t('overlayKey')}</p>
    </>}
    {finding.regions.length > 0 && <details><summary>{t('components')}</summary>
      <ScrollRegion label={t('components')}>
        <table><thead><tr>{(['region','roi','component','value','changed'] as const).map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
          <tbody>{finding.regions.map(region => <tr key={region.name}>
            <th scope="row">{region.name}{region.name === finding.topRegion && <span className="top-region">{t('top')}</span>}</th>
            <td><BoxText box={region.roi}/></td><td><BoxText box={region.box}/></td>
            <td>{number(region.score)}</td><td>{percent(region.changedFraction)}</td>
          </tr>)}</tbody>
        </table>
      </ScrollRegion>
    </details>}
  </section>;
}

function EvidenceSummary({finding, version}: {finding: Finding; version: string}) {
  const top = finding.regions.find(region => region.name === finding.topRegion);
  return <aside className="panel evidence-summary" aria-label={t('modelEvidence')}>
    <h2>{t('modelEvidence')}</h2><CandidateBadge finding={finding}/>
    <dl><div><dt>{t('resultScore')}</dt><dd className="big-score">{number(finding.score)}</dd></div>
      <div><dt>{t('passKey')}</dt><dd>{number(finding.low)}</dd></div>
      <div><dt>{t('defectKey')}</dt><dd>{number(finding.high)}</dd></div>
      <div><dt>{t('pixelGate')}</dt><dd>{t('pixelGateValue', {gate: finding.pixelGate ?? 0})}</dd></div>
      <div><dt>{t('region')}</dt><dd>{top?.name ?? t('absent')}</dd></div>
      {top && <div><dt>{t('component')}</dt><dd><BoxText box={top.box}/></dd></div>}
    </dl>
    <p className="muted">{t('reviewBand')}</p>
    <p className="muted">{t(version === 'reference-v1' ? 'referenceScore' : 'logisticScore')}</p>
  </aside>;
}

function Findings({job, selected, onSelect}: {job: Job; selected?: string; onSelect: (asset: string) => void}) {
  return <section className="panel">
    <div className="section-heading"><h2>{t('batchFindings')}</h2><span className="muted">{t('progress',
      {done: job.findings.length, total: job.assets.length})}</span></div>
    <ScrollRegion label={t('batchFindings')}><table>
      <thead><tr><th>{t('itemView')}</th><th>{t('candidate')}</th><th>{t('disposition')}</th></tr></thead>
      <tbody>{job.assets.map(id => {
        const current = job.findings.find(item => item.assetId === id);
        const latest = current?.reviews.at(-1);
        return <tr className={selected === id ? 'selected-row' : ''} key={id}>
          <th scope="row">{current ? <button className="text-button" onClick={() => onSelect(id)}
            aria-pressed={selected === id} aria-label={t('viewEvidence', {id})}>{id}</button> : id}</th>
          <td><CandidateBadge finding={current}/></td>
          <td>{latest ? t(latest.disposition) : t('pending')}</td>
        </tr>;
      })}</tbody>
    </table></ScrollRegion>
  </section>;
}

export function ReviewForm({finding, disabled, onSave}: {finding: Finding; disabled: boolean; onSave: ReviewAction}) {
  const [draft, setDraft] = useState<Disposition | ''>('');
  const [reason, setReason] = useState('');
  const [base, setBase] = useState<number>();
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const latest = finding.reviews.at(-1);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !reason.trim()) return;
    setSaving(true);
    setStatus('');
    setError('');
    try {
      await onSave(finding.assetId, base ?? latest?.version ?? 0, draft, reason);
      setDraft('');
      setReason('');
      setBase(undefined);
      setStatus(t('savedReview'));
    } catch (exc) {
      setBase(undefined);
      setError(exc instanceof Error ? exc.message : t('genericError'));
    } finally {
      setSaving(false);
    }
  }

  return <section className="panel">
    <div className="section-heading"><h2>{t('reviewTitle')}</h2>
      <span className="pill">{latest ? t(latest.disposition) : t('pending')}</span></div>
    <p className="muted">{t('reviewIntro')}</p>
    <form onSubmit={event => void save(event)} className="form-stack">
      <label>{t('disposition')}<select required value={draft} onChange={event => {
        const next = (['accept','reject','hold'] as const).find(value => value === event.target.value);
        setDraft(next ?? ''); setBase(base ?? latest?.version ?? 0);
      }}><option value="">{t('pendingReview')}</option>
        {(['accept','reject','hold'] as const).map(value => <option key={value} value={value}>{t(value)}</option>)}</select></label>
      <label>{t('reason')}<textarea required maxLength={400} rows={2} value={reason}
        placeholder={t('reasonPlaceholder')} onChange={event => { setReason(event.target.value); setBase(base ?? latest?.version ?? 0); }}/></label>
      <button className="button primary" disabled={disabled || saving || !draft || !reason.trim()}>{t('saveReview')}</button>
      {status && <p role="status">{status}</p>}{error && <p className="notice error" role="alert">{error}</p>}
    </form>
    <details><summary>{t('history')} ({finding.reviews.length})</summary>
      {!latest && <p>{t('noReview')}</p>}
      <ol className="event-list">{[...finding.reviews].reverse().map(entry => <li key={entry.version}>
        <strong>{t('version', {version: entry.version})} {t(entry.disposition)}</strong>
        <time dateTime={entry.createdAt}>{date(entry.createdAt)}</time><p>{entry.reason}</p>
      </li>)}</ol>
    </details>
  </section>;
}
