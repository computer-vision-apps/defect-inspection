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

export function PhotosScreen({reconnect, onOffline, prefill, onPrefillUsed}: {
  reconnect: number; onOffline: () => void; prefill?: Prefill; onPrefillUsed: () => void;
}) {
  const [config, setConfig] = useState<AppConfig>();
  const [categories, setCategories] = useState<Category[]>();
  const [categoryId, setCategoryId] = useState('');
  const [modelVersion, setModelVersion] = useState('');
  const [policies, setPolicies] = useState<PolicyEntry[]>([]);
  const [policyVersion, setPolicyVersion] = useState(1);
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
  const restorePicker = useRef(false);
  const wanted = useRef(prefill);
  const category = categories?.find(item => item.id === categoryId);
  const model = category?.models.find(item => item.version === modelVersion);

  useEffect(() => {
    const stop = new AbortController();
    void (async () => {
      try {
        const [settings, found, mine, history] = await Promise.all([api.config(stop.signal),
          api.categories(stop.signal), api.uploads(stop.signal), api.jobs(stop.signal)]);
        const real = found.filter(item => item.kind === 'real');
        const recent = history.find(item => item.category !== TRAY);
        const latest = recent ? await api.job(recent.id, stop.signal) : undefined;
        if (stop.signal.aborted) return;
        setConfig(settings);
        setCategories(real);
        setUploads(mine);
        setJobs(history.filter(item => item.category !== TRAY));
        setJob(latest);
        const first = real.find(item => item.id === latest?.category) ?? real[0];
        const pick = wanted.current && real.some(item => item.id === wanted.current?.category) ? wanted.current : undefined;
        if (pick) {
          setCategoryId(pick.category);
          setModelVersion(pick.model);
          setPicked([pick.asset]);
          wanted.current = undefined;
          onPrefillUsed();
        } else {
          setCategoryId(current => current || first?.id || '');
          setModelVersion(current => current || (latest && latest.category === first?.id ? latest.modelVersion :
            first?.models[0]?.version) || '');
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
  }, [reconnect, onOffline, onPrefillUsed]);

  useEffect(() => {
    if (!categoryId) return;
    const stop = new AbortController();
    api.samples(categoryId, stop.signal).then(items => {
      if (!stop.signal.aborted) setSamples(items);
    }).catch(() => undefined);
    return () => stop.abort();
  }, [categoryId]);

  useEffect(() => {
    if (!categoryId || !modelVersion) return;
    const stop = new AbortController();
    api.policies(categoryId, modelVersion, stop.signal).then(items => {
      if (stop.signal.aborted) return;
      setPolicies(items);
      setPolicyVersion(items.at(-1)?.version ?? 1);
    }).catch(() => undefined);
    return () => stop.abort();
  }, [categoryId, modelVersion]);

  const jobId = job?.id;
  const running = job ? active(job.status) : false;
  useEffect(() => {
    if (!jobId || !running || busy) return;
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
  }, [jobId, running, busy, onOffline]);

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
    setCategoryId(id);
    setModelVersion(categories?.find(item => item.id === id)?.models[0]?.version ?? '');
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
    <PageTitle title={t('photosTitle')} intro={t('photosIntro')} badge="realBadge"/>
    {error && <p className="notice error" role="alert">{error}</p>}
    <p className="visually-hidden" role="status">{status}</p>
    <Playback/>
    {categories?.length === 0 ? <p className="notice" role="status">{t('noModels')}</p> :
      !category || !config ? <p role="status">{error ? t('absent') : t('load')}</p> : <>
      <section className="panel setup" aria-label={t('batchSetup')}>
        <label>{t('product')}<select value={categoryId} onChange={event => chooseCategory(event.target.value)}>
          {categories?.map(item => <option key={item.id} value={item.id}>{item.datasetCategory} ({datasetName(item.dataset)})</option>)}
        </select></label>
        <label>{t('modelChoice')}<select value={modelVersion} onChange={event => setModelVersion(event.target.value)}>
          {category.models.map(item => <option key={item.version} value={item.version}>
            {t(`family_${item.family}`)}</option>)}
        </select></label>
        <label>{t('policyChoice')}<select value={policyVersion}
          onChange={event => setPolicyVersion(Number(event.target.value))}>
          {policies.map(item => <option key={item.version} value={item.version}>
            {t(item.builtIn ? 'policyDefault' : 'policyOption', {version: item.version, low: score(item.low),
              high: score(item.high)})}</option>)}
        </select></label>
        <button className="button primary" disabled={busy || picked.length === 0 || running || !model}
          onClick={() => { void run(); }}>{t('inspectPhotos', {count: picked.length})}</button>
      </section>
      <p className="muted">{t('productInfo', {dataset: datasetName(category.dataset),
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
