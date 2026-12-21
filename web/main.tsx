import {useCallback, useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {active, api, type AppConfig, type Dataset, type Job, type JobSummary, type Model} from './api';
import {t} from './copy';
import {Inspection} from './inspection';
import {DatasetScreen} from './dataset';
import {EvaluationScreen} from './evaluation';
import {PhotosScreen} from './photos';
import {ResultsScreen, type Prefill} from './results';
import {ThresholdsScreen} from './thresholds';
import './style.css';

type Screen = 'photos' | 'thresholds' | 'evaluation' | 'inspection' | 'dataset';
const SCREENS: Screen[] = ['photos', 'thresholds', 'evaluation', 'inspection', 'dataset'];
const selectionMax = 24;

function App() {
  const [screen, setScreen] = useState<Screen>('photos');
  const [config, setConfig] = useState<AppConfig>();
  const [prefill, setPrefill] = useState<Prefill>();
  const [catalog, setCatalog] = useState<Dataset>();
  const [selected, setSelected] = useState<string[]>([]);
  const [preview, setPreview] = useState<string>();
  const [model, setModel] = useState<Model>('reference-v1');
  const [job, setJob] = useState<Job>();
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [offline, setOffline] = useState(false);
  const [start, setStart] = useState(0);
  const lastSubmission = useRef<{payload: string; key: string} | undefined>(undefined);
  const initialized = useRef(false);
  const heading = useRef<HTMLElement>(null);

  useEffect(() => {
    const stop = new AbortController();
    void (async () => {
      try {
        await api.session(stop.signal);
        const settings = await api.config(stop.signal);
        if (stop.signal.aborted) return;
        setConfig(settings);
        const [data, history] = await Promise.all([api.dataset(stop.signal), api.jobs(stop.signal)]);
        const latest = history[0] ? await api.job(history[0].id, stop.signal) : undefined;
        if (stop.signal.aborted) return;
        setCatalog(data);
        if (!initialized.current) {
          setSelected(data.demoIds);
          initialized.current = true;
        }
        setJobs(history);
        setJob(latest);
        setError('');
        setOffline(false);
      } catch (exc) {
        if (!stop.signal.aborted) {
          setError(exc instanceof Error ? exc.message : t('genericError'));
          setOffline(true);
        }
      }
    })();
    return () => stop.abort();
  }, [start]);

  const jobId = job?.id;
  const isActive = job ? active(job.status) : false;
  useEffect(() => {
    if (!jobId || !isActive || busy || offline) return;
    const stop = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function poll(id: string) {
      try {
        const current = await api.job(id, stop.signal);
        if (stop.signal.aborted) return;
        setJob(current);
        if (active(current.status)) timer = setTimeout(() => void poll(id), 350);
        setJobs(history => history.map(entry => entry.id === id ?
          {...entry, status: current.status, attempt: current.attempt} : entry));
      } catch {
        if (!stop.signal.aborted) setOffline(true);
      }
    }
    timer = setTimeout(() => void poll(jobId), 220);
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [jobId, isActive, busy, offline]);

  const goOffline = useCallback(() => setOffline(true), []);
  const clearPrefill = useCallback(() => setPrefill(undefined), []);

  function reconnect() {
    setConfig(undefined);
    setError('');
    setOffline(false);
    setStart(value => value + 1);
  }

  function go(next: Screen) {
    setScreen(next);
    requestAnimationFrame(() => heading.current?.focus());
  }

  async function operate(action: () => Promise<Job>, refreshOnError = false) {
    setBusy(true);
    setError('');
    try {
      setJob(await action());
      setJobs(await api.jobs());
      setOffline(false);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t('genericError'));
      if (refreshOnError && jobId) {
        try {
          setJob(await api.job(jobId));
        } catch {
          setOffline(true);
        }
      }
    } finally {
      setBusy(false);
    }
  }

  function submit() {
    const payload = JSON.stringify([model, selected]);
    const key = lastSubmission.current?.payload === payload ? lastSubmission.current.key : crypto.randomUUID();
    lastSubmission.current = {payload, key};
    void operate(async () => {
      const next = await api.submit(selected, model, key);
      lastSubmission.current = undefined;
      return next;
    });
  }

  function showAsset(id: string) {
    setPreview(id);
    go('dataset');
  }

  function toggle(asset: string) {
    setSelected(items => items.includes(asset) ? items.filter(id => id !== asset) :
      items.length < selectionMax ? [...items, asset] : items);
  }

  return <>
    <a className="skip" href="#workspace">{t('skip')}</a>
    <header className="masthead">
      <div className="mast-inner">
        <button className="brand" onClick={() => go('inspection')}>
          <span className="brand-icon" aria-hidden="true"><i/><i/><i/><i/></span>
          <span>{t('app')}<small>{t('brandMeta')}</small></span>
        </button>
        <nav aria-label={t('nav')}>
          {SCREENS.map(item => <button key={item} aria-current={screen === item ? 'page' : undefined}
            onClick={() => go(item)}>{t(item)}</button>)}
        </nav>
        {config && <span className="local"><i aria-hidden="true"/>{t(config.mode === 'demo' ? 'demoLabel' : 'local')}</span>}
      </div>
    </header>
    {config?.ttlMinutes != null && <p className="demo-banner" role="note">{t('demoBanner', {minutes: config.ttlMinutes})}</p>}
    <main id="workspace" ref={heading} tabIndex={-1}>
      {offline && <div className="notice" role="status">{t('offline')} <button className="button"
        onClick={reconnect}>{t('reconnect')}</button></div>}
      {error && <p className="notice error" role="alert">{error}</p>}
      {!config && !offline && screen !== 'photos' && <p role="status">{t('load')}</p>}
      {screen === 'photos' && <PhotosScreen config={config} reconnect={start} offline={offline}
        onOffline={goOffline} prefill={prefill} onPrefillUsed={clearPrefill}/>}
      {config && screen === 'thresholds' && <ThresholdsScreen reconnect={start}/>}
      {config && screen === 'evaluation' && <ResultsScreen reconnect={start}
        onInspect={pick => { setPrefill(pick); go('photos'); }}>
        {catalog && <EvaluationScreen embedded reconnect={start} onExample={showAsset}/>}</ResultsScreen>}
      {catalog && screen === 'inspection' && <Inspection job={job} jobs={jobs} selected={selected} model={model}
        busy={busy || offline} onModel={setModel} onEdit={() => go('dataset')} onRun={submit}
        onOpen={id => void operate(() => api.job(id))}
        onAttempt={action => job && void operate(() => api.attempt(job.id, action, job.attempt), true)}
        onReview={async (asset, expected, disposition, reason) => {
          if (!job) return;
          try {
            setJob(await api.review(job.id, asset, expected, disposition, reason));
          } catch (exc) {
            if (jobId) setJob(await api.job(jobId).catch(() => job));
            throw exc;
          }
        }}/>}
      {catalog && screen === 'dataset' && <DatasetScreen catalog={catalog} selected={selected} preview={preview}
        offline={offline} onPreview={setPreview} onToggle={toggle} onClear={() => setSelected([])}
        onUse={() => go('inspection')}/>}
    </main>
  </>;
}

document.title = t('title');
const root = document.getElementById('root');
if (root) createRoot(root).render(<App/>);
