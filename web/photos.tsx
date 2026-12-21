import {useEffect, useRef, useState} from 'react';
import {active, api, TRAY, type AppConfig, type Category, type Disposition, type Job, type JobSummary,
  type PolicyEntry, type Sample, type Upload} from './api';
import {datasetName, date, message, score, t} from './copy';
import {RealEvidence, RealFindings, type Names} from './evidence';
import {PageTitle, ReviewForm} from './inspection';
import {Playback} from './playback';
import type {Prefill} from './results';
import {SamplePanel, UploadPanel} from './sources';

const FORMATS = ['image/png', 'image/jpeg'];
const fail = (exc: unknown) => exc instanceof Error ? exc.message : t('genericError');

type PolicyLoad = {scope: string; state: 'empty' | 'error'}
  | {scope: string; state: 'ready'; items: PolicyEntry[]; selected: number};

function verifiedPolicies(items: PolicyEntry[]) {
  return Array.isArray(items) && items.every((item, index) =>
    item && Number.isInteger(item.version) && item.version > (items[index - 1]?.version ?? 0)
    && item.version <= 50 && Number.isFinite(item.low) && Number.isFinite(item.high)
    && item.low >= 0 && item.low <= item.high && typeof item.builtIn === 'boolean');
}

export function PhotosScreen({config, reconnect, offline, onOffline, prefill, onPrefillUsed}: {
  config?: AppConfig; reconnect: number; offline: boolean; onOffline: () => void;
  prefill?: Prefill; onPrefillUsed: () => void;
}) {
  const [categories, setCategories] = useState<Category[]>();
  const [loadedConnection, setLoadedConnection] = useState(-1);
  const [{categoryId, modelVersion}, setSelection] = useState({categoryId: '', modelVersion: ''});
  const [policyLoad, setPolicyLoad] = useState<PolicyLoad>();
  const [policyAttempt, setPolicyAttempt] = useState(0);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [job, setJob] = useState<Job>();
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [choice, setChoice] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const lastSubmission = useRef<{payload: string; key: string} | undefined>(undefined);
  const uploadPicker = useRef<HTMLInputElement>(null);
  const policyStatus = useRef<HTMLParagraphElement>(null);
  const restorePicker = useRef(false);
  const wanted = useRef(prefill);
  const category = categories?.find(item => item.id === categoryId);
  const model = category?.models.find(item => item.version === modelVersion);
  const workspaceCurrent = !!config && loadedConnection === reconnect;
  const policyScope = workspaceCurrent && model ? JSON.stringify([reconnect, policyAttempt, categoryId, modelVersion]) : '';
  const currentPolicies = policyLoad?.scope === policyScope ? policyLoad : undefined;
  const rule = currentPolicies?.state === 'ready'
    ? currentPolicies.items.find(item => item.version === currentPolicies.selected) : undefined;

  useEffect(() => {
    if (!config) return;
    const stop = new AbortController();
    void (async () => {
      try {
        const [found, mine, history] = await Promise.all([
          api.categories(stop.signal), api.uploads(stop.signal), api.jobs(stop.signal),
        ]);
        const real = found.filter(item => item.kind === 'real');
        const recent = history.find(item => item.category !== TRAY);
        const latest = recent ? await api.job(recent.id, stop.signal) : undefined;
        if (stop.signal.aborted) return;
        setCategories(real);
        setLoadedConnection(reconnect);
        setUploads(mine);
        setJobs(history.filter(item => item.category !== TRAY));
        setJob(latest);
        const first = real.find(item => item.id === latest?.category) ?? real[0];
        const pick = wanted.current && real.some(item => item.id === wanted.current?.category) ? wanted.current : undefined;
        if (pick) {
          setSelection({categoryId: pick.category, modelVersion: pick.model});
          setPicked([pick.asset]);
          wanted.current = undefined;
          onPrefillUsed();
        } else {
          setSelection(current => {
            const part = real.find(item => item.id === current.categoryId) ?? first;
            const wantedModel = part?.id === current.categoryId ? current.modelVersion : latest?.modelVersion;
            const version = part?.models.find(item => item.version === wantedModel)?.version ?? part?.models[0]?.version;
            return {categoryId: part?.id ?? '', modelVersion: version ?? ''};
          });
          setPicked(items => items.filter(id => !id.startsWith('u-') || mine.some(item => item.id === id)));
        }
        setError('');
      } catch (exc) {
        if (!stop.signal.aborted) {
          setError(fail(exc));
          onOffline();
        }
      }
    })();
    return () => stop.abort();
  }, [config, reconnect, onOffline, onPrefillUsed]);

  useEffect(() => {
    if (!workspaceCurrent || !categoryId) return;
    const stop = new AbortController();
    api.samples(categoryId, stop.signal).then(items => {
      if (stop.signal.aborted) return;
      setSamples(items);
      setPicked(previous => previous.filter(id => id.startsWith('u-') || items.some(item => item.id === id)));
    }).catch(() => undefined);
    return () => stop.abort();
  }, [categoryId, workspaceCurrent]);

  useEffect(() => {
    if (!policyScope) return;
    const stop = new AbortController();
    void api.policies(categoryId, modelVersion, stop.signal).then(items => {
      if (stop.signal.aborted) return;
      if (!verifiedPolicies(items)) {
        setPolicyLoad({scope: policyScope, state: 'error'});
        return;
      }
      const latest = items.at(-1);
      setPolicyLoad(latest ? {scope: policyScope, state: 'ready', items, selected: latest.version}
        : {scope: policyScope, state: 'empty'});
    }).catch(() => {
      if (!stop.signal.aborted) setPolicyLoad({scope: policyScope, state: 'error'});
    });
    return () => stop.abort();
  }, [categoryId, modelVersion, policyScope]);

  const jobId = job?.id;
  const running = job ? active(job.status) : false;
  useEffect(() => {
    if (!jobId || !running || busy || offline || !workspaceCurrent) return;
    const stop = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function poll(id: string) {
      try {
        const current = await api.job(id, stop.signal);
        if (stop.signal.aborted) return;
        setJob(current);
        if (active(current.status)) timer = setTimeout(() => void poll(id), 350);
        else setJobs(history => history.map(item => item.id === id ? {...item, status: current.status} : item));
      } catch {
        if (!stop.signal.aborted) onOffline();
      }
    }
    timer = setTimeout(() => void poll(jobId), 220);
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [jobId, running, busy, offline, workspaceCurrent, onOffline]);

  const names: Names = Object.fromEntries(uploads.map(item => [item.id, item.name]));
  const limit = config?.itemsPerJob ?? 24;

  useEffect(() => {
    if (restorePicker.current && !busy) {
      restorePicker.current = false;
      uploadPicker.current?.focus();
    }
  }, [busy]);

  function chooseCategory(id: string) {
    if (id === categoryId) return; // nothing changed, so nothing is re-fetched: keep what is already loaded
    setSelection({categoryId: id, modelVersion: categories?.find(item => item.id === id)?.models[0]?.version ?? ''});
    setPolicyAttempt(attempt => attempt + 1);
    setSamples([]);
    setPicked(items => items.filter(asset => asset.startsWith('u-')));
  }

  function toggle(asset: string) {
    setPicked(items => items.includes(asset) ? items.filter(id => id !== asset) :
      items.length < limit ? [...items, asset] : items);
  }

  async function addFiles(files: File[]) {
    if (!config) return;
    setBusy(true);
    setError('');
    for (const file of files) {
      if (!FORMATS.includes(file.type)) {
        setError(t('image_required'));
        continue;
      }
      if (file.size > config.maxUploadBytes) {
        setError(t('body_too_large'));
        continue;
      }
      setStatus(t('uploadingFile', {name: file.name}));
      try {
        const added = await api.upload(file);
        setUploads(items => [...items, added]);
        setPicked(items => items.length < limit ? [...items, added.id] : items);
        setStatus(t('uploadedFile', {name: added.name}));
      } catch (exc) {
        setError(fail(exc));
        setStatus('');
      }
    }
    setBusy(false);
  }

  async function remove(item: Upload) {
    if (!window.confirm(t('confirmRemovePhoto', {name: item.name}))) return;
    setBusy(true);
    setError('');
    try {
      await api.removeUpload(item.id);
      restorePicker.current = true;
      setUploads(items => items.filter(upload => upload.id !== item.id));
      setPicked(items => items.filter(asset => asset !== item.id));
      setStatus(t('removedPhoto', {name: item.name}));
    } catch (exc) {
      setError(fail(exc));
    } finally {
      setBusy(false);
    }
  }

  async function operate(action: () => Promise<Job>) {
    setBusy(true);
    setError('');
    try {
      const next = await action();
      setJob(next);
      setChoice(undefined);
      setJobs((await api.jobs()).filter(item => item.category !== TRAY));
    } catch (exc) {
      setError(fail(exc));
      if (jobId) setJob(await api.job(jobId).catch(() => job));
    } finally {
      setBusy(false);
    }
  }

  function run() {
    if (!rule || !model || busy || running || offline || picked.length === 0) return;
    const policyVersion = rule.version;
    const payload = JSON.stringify([categoryId, modelVersion, policyVersion, picked]);
    const key = lastSubmission.current?.payload === payload ? lastSubmission.current.key : crypto.randomUUID();
    lastSubmission.current = {payload, key};
    void operate(async () => {
      const next = await api.submitReal(categoryId, picked, modelVersion, policyVersion, key);
      lastSubmission.current = undefined;
      setStatus('');
      return next;
    });
  }

  const finding = job?.findings.find(item => item.assetId === choice) ?? job?.findings[0];
  const saveReview = async (asset: string, expected: number, disposition: Disposition, reason: string) => {
    if (!job) return;
    try {
      setJob(await api.review(job.id, asset, expected, disposition, reason));
    } catch (exc) {
      setJob(await api.job(job.id).catch(() => job));
      throw exc;
    }
  };

  return <>
    <PageTitle title={t('photosTitle')} intro={t(model && workspaceCurrent ? 'photosIntro' : 'photosSampleIntro')} badge="realBadge"/>
    {error && <p className="notice error" role="alert">{error}</p>}
    <p className="visually-hidden" role="status">{status}</p>
    <Playback expanded={!model || !workspaceCurrent}/>
    {workspaceCurrent && categories?.length === 0 ? <section className="panel spaced" aria-labelledby="live-unavailable">
      <h2 id="live-unavailable">{t('noModelsTitle')}</h2>
      <p>{t('noModels')}</p>
      <p>{t('modelRecovery')} <a href={t('fitGuideUrl')}>{t('fitGuide')}</a></p>
      <button type="button" className="button" onClick={() => window.location.reload()}>{t('reloadWorkspace')}</button>
    </section> :
      !workspaceCurrent || !category || !config ? !offline && <p role="status">{t('load')}</p> : <>
      <section className="panel setup" aria-label={t('batchSetup')}>
        <label>{t('product')}<select value={categoryId} onChange={event => chooseCategory(event.target.value)}>
          {categories?.map(item => <option key={item.id} value={item.id}>{item.datasetCategory} ({datasetName(item.dataset)})</option>)}
        </select></label>
        <label>{t('modelChoice')}<select value={modelVersion} onChange={event => {
          if (modelVersion === event.target.value) return;
          setSelection({categoryId, modelVersion: event.target.value});
          setPolicyAttempt(attempt => attempt + 1);
        }}>
          {category.models.map(item => {
            const family = t(`family_${item.family}`);
            return <option key={item.version} value={item.version}>
              {category.models.some(other => other !== item && other.family === item.family)
                ? t('modelWithVersion', {family, version: item.version}) : family}</option>;
          })}
        </select></label>
        <div className="policy-field">
          <label>{t('policyChoice')}<select value={rule?.version ?? ''} disabled={!rule}
            aria-describedby="live-policy-status" onChange={event => {
              const selected = Number(event.target.value);
              if (currentPolicies?.state === 'ready' && currentPolicies.items.some(item => item.version === selected)) {
                setPolicyLoad({...currentPolicies, selected});
              }
            }}>
            {currentPolicies?.state === 'ready' ? currentPolicies.items.map(item =>
              <option key={item.version} value={item.version}>
                {t(item.builtIn ? 'policyDefault' : 'policyOption', {version: item.version, low: score(item.low),
                  high: score(item.high)})}</option>) : <option value="">{t('policyPendingOption')}</option>}
          </select></label>
          <p id="live-policy-status" ref={policyStatus} tabIndex={-1}
            role={currentPolicies && !rule ? 'alert' : 'status'}>
            {rule ? t('policyValues', {low: rule.low, high: rule.high})
              : t(currentPolicies?.state === 'empty' ? 'policyEmpty'
                : currentPolicies?.state === 'error' ? 'policyLoadError' : 'policyLoading')}
          </p>
          {currentPolicies && !rule && <button type="button" className="button"
            onClick={() => {
              policyStatus.current?.focus();
              setPolicyAttempt(attempt => attempt + 1);
            }}>{t('policyLoadRetry')}</button>}
        </div>
        <button className="button primary" disabled={busy || picked.length === 0 || running || !model || !rule || offline}
          onClick={run}>{t(picked.length === 1 ? 'inspectPhoto' : 'inspectPhotos', {count: picked.length})}</button>
      </section>
      <p className="muted">{t(category.trainImages === 1 ? 'productInfoSingle' : 'productInfo', {dataset: datasetName(category.dataset),
        license: category.license, count: category.trainImages})} {model && t(`familyHelp_${model.family}`)}</p>
      <UploadPanel config={config} uploads={uploads} picked={picked} busy={busy} onToggle={toggle}
        inputRef={uploadPicker} onFiles={files => void addFiles(files)} onRemove={item => void remove(item)}/>
      <SamplePanel category={category} samples={samples} picked={picked} onToggle={toggle}/>
      {picked.length === 0 && !job && <p className="muted">{t('photosEmpty')}</p>}
      {job && <>
        <div className="stat-grid">
          <article className="stat"><span>{t('viewsProcessed')}</span>
            <strong>{t('progress', {done: job.findings.length, total: job.assets.length})}</strong></article>
          <article className="stat"><span>{t('needsReview')}</span>
            <strong>{job.findings.filter(item => item.candidate === 'REVIEW_REQUIRED').length}</strong></article>
          <article className="stat"><span>{t('reviewerDecisions')}</span>
            <strong>{job.findings.filter(item => item.reviews.length).length}</strong></article>
        </div>
        <div className="job-strip">
          <p aria-live="polite"><strong>{t('statusLabel')}</strong> <span className="pill">{t(job.status)}</span></p>
          {running && <button className="button" disabled={busy}
            onClick={() => void operate(() => api.attempt(job.id, 'cancel', job.attempt))}>{t('cancel')}</button>}
          {(job.status === 'cancelled' || job.status === 'failed') && <button className="button"
            disabled={busy || job.attempt >= 5}
            onClick={() => void operate(() => api.attempt(job.id, 'retry', job.attempt))}>{t('retry')}</button>}
        </div>
        {job.error && <p className="notice error" role="status">{message(job.error)}</p>}
        {finding ? <>
          <RealEvidence key={job.id + finding.assetId} job={job} finding={finding} names={names}/>
          <div className="work-grid">
            <RealFindings job={job} selected={finding.assetId} names={names} onSelect={setChoice}/>
            <ReviewForm key={job.id + finding.assetId} finding={finding} disabled={busy || running}
              onSave={saveReview}/>
          </div>
        </> : <RealFindings job={job} names={names} onSelect={setChoice}/>}
      </>}
      <section className="panel batch-history">
        <h2>{t('batchHistory')}</h2>
        {jobs.length === 0 ? <p className="muted">{t('noRealBatches')}</p> :
          <label>{t('selectJob')}<select value={job?.id ?? ''} disabled={busy}
            onChange={event => void operate(() => api.job(event.target.value))}>
            {jobs.map(item => <option key={item.id} value={item.id}>
              {[date(item.createdAt), t(item.status), item.category, item.id.slice(0, 6)].join(t('connector'))}
            </option>)}
          </select></label>}
      </section>
    </>}
  </>;
}
