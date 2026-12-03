import {useState, type Ref} from 'react';
import {samplePhoto, uploadPhoto, type AppConfig, type Category, type Sample, type Upload} from './api';
import {datasetName, t} from './copy';

const megabytes = (bytes: number) => (bytes / 1024 / 1024).toFixed(bytes % (1024 * 1024) === 0 ? 0 : 1) + ' MB';

type Toggle = (asset: string) => void;

export function UploadPanel({config, uploads, picked, busy, inputRef, onToggle, onFiles, onRemove}: {
  config: AppConfig; uploads: Upload[]; picked: string[]; busy: boolean; onToggle: Toggle;
  inputRef: Ref<HTMLInputElement>; onFiles: (files: File[]) => void; onRemove: (item: Upload) => void;
}) {
  const help = config.ttlMinutes === null ? 'uploadHelp' : 'uploadHelpDemo';
  return <section className="panel spaced" aria-labelledby="upload-title">
    <h2 id="upload-title">{t('uploadTitle')}</h2>
    <p className="muted">{t(help, {size: megabytes(config.maxUploadBytes), count: config.itemsPerJob,
      minutes: config.ttlMinutes ?? 0})}</p>
    <label className="file-pick">{t('chooseFiles')}
      <input ref={inputRef} type="file" accept="image/png,image/jpeg" multiple disabled={busy}
        onChange={event => {
          onFiles(Array.from(event.target.files ?? []));
          event.target.value = '';
        }}/></label>
    {uploads.length === 0 ? <p className="muted">{t('noUploads')}</p> :
      <ul className="thumb-list">{uploads.map(item => <li key={item.id}>
        <img src={uploadPhoto(item.id)} alt={item.name} loading="lazy" width={96} height={72}/>
        <div><label className="check-label"><input type="checkbox" checked={picked.includes(item.id)}
          onChange={() => onToggle(item.id)} aria-label={t('pickPhoto', {name: item.name})}/>
          <span className="name">{item.name}</span></label>
        <span className="muted">{t('uploadSize', {width: item.width, height: item.height})}</span></div>
        <button className="text-button" disabled={busy} onClick={() => onRemove(item)}
          aria-label={t('removePhoto', {name: item.name})}>{t('removeAction')}</button>
      </li>)}</ul>}
  </section>;
}

export function SamplePanel({category, samples, picked, onToggle}: {
  category: Category; samples: Sample[]; picked: string[]; onToggle: Toggle;
}) {
  const [shown, setShown] = useState(12);
  return <details className="panel spaced samples" open={samples.length > 0 && samples.length <= 12}>
    <summary><strong>{t('samplesTitle')}</strong> <span className="muted">({samples.length})</span></summary>
    {samples.length === 0 ? <p className="muted">{t('noSamples')}</p> : <>
      <p className="muted">{t('samplesHelp', {dataset: datasetName(category.dataset), license: category.license})}</p>
      <ul className="thumb-grid">{samples.slice(0, shown).map(item => {
        const name = item.id.slice(2);
        return <li key={item.id}>
          <img src={samplePhoto(category.id, item.id)} alt={name} loading="lazy" width={140} height={105}/>
          <label className="check-label"><input type="checkbox" checked={picked.includes(item.id)}
            onChange={() => onToggle(item.id)} aria-label={t('pickPhoto', {name})}/>
          <span className="name">{name}</span></label>
          <span className="muted">{item.label === 'good' ? t('sampleGood') :
            t('sampleDefect', {type: item.defectType ?? t('absent')})}</span>
        </li>;
      })}</ul>
      {shown < samples.length && <button className="button" onClick={() => setShown(value => value + 12)}>
        {t('showMore')}</button>}
    </>}
  </details>;
}
