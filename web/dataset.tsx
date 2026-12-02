import {useEffect, useState, type FormEvent} from 'react';
import {api, LABELS, photo, type Annotation, type AnnotationLabel, type Asset, type Box, type Dataset} from './api';
import {date, t} from './copy';
import {BoxText, PageTitle} from './inspection';
import {ScrollRegion} from './scroll';

type Props = {
  catalog: Dataset; selected: string[]; preview?: string; offline: boolean;
  onToggle: (id: string) => void; onPreview: (id: string) => void; onClear: () => void; onUse: () => void;
};
const pageSize = 12;

export function DatasetScreen(props: Props) {
  const {catalog, selected, preview, offline, onToggle, onPreview, onClear, onUse} = props;
  const [split, setSplit] = useState('');
  const [label, setLabel] = useState('');
  const [page, setPage] = useState(0);
  const [selectedOnly, setSelectedOnly] = useState(false);
  const filtered = catalog.assets.filter(asset => (!split || asset.split === split) && (!label || asset.label === label) &&
    (!selectedOnly || selected.includes(asset.id)));
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visiblePage = Math.min(page, pages - 1);
  const visible = filtered.slice(visiblePage * pageSize, (visiblePage + 1) * pageSize);
  const item = catalog.assets.find(asset => asset.id === preview) ?? visible[0];

  return <>
    <PageTitle title={t('datasetTitle')} intro={t('datasetIntro')}/>
    <div className="stat-grid">
      <article className="stat"><span>{t('dataset')}</span><strong>{catalog.assets.length}</strong><span>{t('datasetSize', {
        views: catalog.assets.length, objects: new Set(catalog.assets.map(asset => asset.objectId)).size,
        batches: new Set(catalog.assets.map(asset => asset.batch)).size,
      })}</span></article>
      <article className="stat"><span>{t('rights')}</span><p>{t('rightsNote')}</p></article>
      <article className="stat"><span>{t('previewInputs')}</span><strong>{t('selected', {count: selected.length})}</strong>
        <span>{t('selectionLimit')}</span></article>
    </div>
    <div className="work-grid dataset-grid">
      <section className="panel">
        <h2>{t('datasetTable')}</h2>
        <div className="filters">
          <label>{t('split')}<select value={split} onChange={event => {setSplit(event.target.value); setPage(0);}}>
            <option value="">{t('all')}</option>
            {(['train', 'validation', 'test'] as const).map(value => <option key={value} value={value}>{t(value)}</option>)}
          </select></label>
          <label>{t('label')}<select value={label} onChange={event => {setLabel(event.target.value); setPage(0);}}>
            <option value="">{t('all')}</option>
            {LABELS.map(value => <option key={value} value={value}>{t(value)}</option>)}
          </select></label>
          <label className="check-label"><input type="checkbox" checked={selectedOnly}
            onChange={event => {setSelectedOnly(event.target.checked); setPage(0);}}/>{t('previewInputs')}</label>
        </div>
        <ScrollRegion label={t('datasetTable')}><table>
          <thead><tr><th>{t('selection')}</th><th>{t('itemView')}</th><th>{t('split')}</th><th>{t('label')}</th><th>{t('condition')}</th></tr></thead>
          <tbody>{visible.map(asset => <tr key={asset.id} className={asset.id === item?.id ? 'selected-row' : ''}>
            <td><input type="checkbox" aria-label={t('include', {id: asset.id})} checked={selected.includes(asset.id)}
              disabled={selected.length >= 24 && !selected.includes(asset.id)} onChange={() => onToggle(asset.id)}/></td>
            <th scope="row"><button className="text-button" aria-pressed={asset.id === item?.id}
              onClick={() => onPreview(asset.id)}>{asset.id}</button></th>
            <td>{t(asset.split)}</td><td>{t(asset.label)}</td><td>{t(asset.condition)}</td>
          </tr>)}</tbody>
        </table></ScrollRegion>
        {!visible.length && <p>{t('noAssets')}</p>}
        <div className="pager">
          <button className="button" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}>{t('previous')}</button>
          <span aria-live="polite">{t('page', {current: visiblePage + 1, total: pages})}</span>
          <button className="button" disabled={visiblePage + 1 >= pages} onClick={() => setPage(visiblePage + 1)}>{t('next')}</button>
        </div>
        <div className="actions"><button className="button primary" onClick={onUse}>{t('useSelection')}</button>
          <button className="button" onClick={onClear} disabled={!selected.length}>{t('clearSelection')}</button></div>
      </section>
      {item && <AnnotationForm key={item.id} asset={item} width={catalog.width} height={catalog.height} offline={offline}/>}
    </div>
  </>;
}

const initialBox: Box = [75, 65, 72, 45];
const annotationLabels: AnnotationLabel[] = ['roi', 'missing_insert', 'surface_damage'];
const axes = ['x', 'y', 'w', 'h'] as const;
const labelName = (label: AnnotationLabel) => t(label === 'roi' ? 'roiLabel' : label);

function AnnotationForm({asset, width, height, offline}: {asset: Asset; width: number; height: number; offline: boolean}) {
  const [shape, setShape] = useState<string[]>(initialBox.map(String));
  const [label, setLabel] = useState<AnnotationLabel>('roi');
  const [note, setNote] = useState('');
  const [entries, setEntries] = useState<Annotation[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [x, y, w, h] = shape.map(Number);
  const box: Box = [x, y, w, h];
  const valid = shape.every(value => /^\d+$/.test(value)) && x >= 0 && y >= 0 && w > 0 && h > 0 &&
    x + w <= width && y + h <= height;

  useEffect(() => {
    if (offline) return;
    const stop = new AbortController();
    void api.annotations(asset.id, stop.signal).then(next => {
      if (!stop.signal.aborted) { setEntries(next); setLoaded(true); }
    }, exc => {
      if (!stop.signal.aborted) setError(exc instanceof Error ? exc.message : t('genericError'));
    });
    return () => stop.abort();
  }, [asset.id, refresh, offline]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!valid || !note.trim()) return;
    setBusy(true);
    setError('');
    setStatus('');
    try {
      const next = await api.annotate(asset.id, entries.at(-1)?.version ?? 0, label, box, note);
      setEntries(next);
      setNote('');
      setStatus(t('savedAnnotation'));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t('genericError'));
      setRefresh(value => value + 1);
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel annotation">
    <div className="section-heading"><h2>{t('annotate')}</h2><code>{asset.id}</code></div>
    <p className="muted">{t('annotateIntro')}</p>
    <div className="annotated-photo">
      <img src={photo(asset.id)} alt={t('sourceAlt', {id: asset.id})} width={width} height={height}/>
      {valid && <span className="box-outline" aria-hidden="true" style={{
        left: x/width*100 + '%', top: y/height*100 + '%', width: w/width*100 + '%', height: h/height*100 + '%',
      }}/>}
    </div>
    <dl className="truth"><dt>{t('truth')}</dt><dd>{t(asset.label)} {asset.region}</dd></dl>
    <form className="form-stack" onSubmit={event => void save(event)}>
      <label>{t('annotationLabel')}<select value={label} onChange={event => {
        const next = annotationLabels.find(value => value === event.target.value);
        if (next) setLabel(next);
      }}>{annotationLabels.map(value => <option key={value} value={value}>{labelName(value)}</option>)}</select></label>
      <div className="coordinates">{axes.map((axis, index) => <label key={axis}>{t(axis)}
        <input type="number" min={index < 2 ? 0 : 1} required max={index % 2 ? height : width}
          value={shape[index]} aria-invalid={!valid || undefined} onChange={event => {
            const next = [...shape]; next[index] = event.target.value; setShape(next);
          }}/></label>)}</div>
      {!valid && <p role="status">{t('invalidBox')}</p>}
      <label>{t('note')}<textarea maxLength={400} required rows={2} value={note} onChange={event => setNote(event.target.value)}/></label>
      <button className="button primary" disabled={busy || !loaded || offline || !valid || !note.trim()}>{t('saveAnnotation')}</button>
      {error && <p role="alert" className="notice error">{error} {!loaded && <button type="button" className="button"
        onClick={() => {setError(''); setRefresh(value => value + 1);}}>{t('reconnect')}</button>}</p>}
      {status && <p role="status">{status}</p>}
    </form>
    <details><summary>{t('annotationHistory')} ({entries.length})</summary>
      {!entries.length && <p>{t('noAnnotations')}</p>}
      <ol className="event-list">{[...entries].reverse().map(entry => <li key={entry.version}>
        <strong>{t('version', {version: entry.version})} {labelName(entry.label)}</strong>
        <span><BoxText box={entry.box}/></span><time dateTime={entry.createdAt}>{date(entry.createdAt)}</time><p>{entry.note}</p>
      </li>)}</ol>
    </details>
  </section>;
}
