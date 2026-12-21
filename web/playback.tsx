import playback from './pcb1-playback.json';
import {message, score, t} from './copy';

export function Playback({expanded}: {expanded: boolean}) {
  return <details className="panel spaced playback" open={expanded}>
    <summary><strong>{t('playbackTitle')}</strong></summary>
    <p>{t('playbackIntro')}</p>
    <p>{t('playbackThresholds', {low: score(playback.low), high: score(playback.high)})}</p>
    <p>{t('playbackReview')}</p>
    <div className="playback-cases">
      {playback.cases.map(example => <article className="playback-case" key={example.id}>
        <h2>{message(example.kind)}</h2>
        <p>{t('playbackResult', {id: example.id, value: score(example.score), candidate: message(example.candidate)})}</p>
        <p>{t('playbackLabel', {label: t(example.label === 'defect' ? 'playbackDefect' : 'playbackGood')})}</p>
        <div className="photo-grid">
          <figure><figcaption>{t('photo')}</figcaption><img loading="lazy"
            src={`playback/${example.id}-photo.webp`} alt={t('playbackPhotoAlt', {id: example.id})}/></figure>
          <figure><figcaption>{t('heatMap')}</figcaption><img loading="lazy"
            src={`playback/${example.id}-heat.webp`} alt={t('playbackHeatAlt', {id: example.id})}/></figure>
        </div>
      </article>)}
    </div>
    <p className="muted">{t('playbackCredit')}{' '}
      <a href={t('playbackSourceUrl')}>{t('playbackSource')}</a>{' · '}
      <a href={t('playbackLicenseUrl')}>{t('playbackLicense')}</a>
    </p>
  </details>;
}
