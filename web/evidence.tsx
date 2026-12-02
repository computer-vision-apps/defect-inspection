import {evidence, type Finding, type Job} from './api';
import {score, t} from './copy';
import {BoxText, CandidateBadge} from './inspection';
import {ScrollRegion} from './scroll';

export type Names = Record<string, string>;
export const nameOf = (names: Names, asset: string) => names[asset] ?? asset.replace(/^s-/, '');

/** One plain-language sentence that says what the score means next to the two thresholds. */
export function explain(finding: Finding): string {
  if (finding.score === null) return t('scoreNone');
  const values = {score: score(finding.score), low: score(finding.low), high: score(finding.high)};
  if (finding.candidate === 'PASS_CANDIDATE') return t('scoreGood', values);
  return t(finding.candidate === 'DEFECT_CANDIDATE' ? 'scoreDefect' : 'scoreReview', values);
}

export function RealEvidence({job, finding, names}: {job: Job; finding: Finding; names: Names}) {
  const name = nameOf(names, finding.assetId);
  const [x, y, w, h] = finding.box ?? [0, 0, 0, 0];
  const heatAlt = finding.box ? t('heatAlt', {name, x, y, w, h}) : t('heatAltFlat', {name});
  const alignment = finding.alignment;
  return <div className="evidence-grid">
    <section className="panel image-panel real-photos">
      <div className="section-heading"><h2>{t('photoResult', {name})}</h2></div>
      <div className="photo-grid">
        <figure><figcaption>{t(finding.alignment?.status === 'ok' ? 'alignedPhoto' : 'photo')}</figcaption>
          <img src={evidence(job.id, finding.assetId, 'aligned')} alt={t('plainPhotoAlt', {name})}/></figure>
        <figure><figcaption>{t('heatMap')}</figcaption>
          <img src={evidence(job.id, finding.assetId, 'overlay')} alt={heatAlt}/></figure>
      </div>
      {finding.reason ? <p className="notice" role="status">{t(finding.reason)}</p> :
        <><div className="legend" aria-hidden="true"><span>{t('lowMap')}</span><i/><span>{t('highMap')}</span></div>
          <p className="muted">{t('heatMapKey')}</p></>}
    </section>
    <aside className="panel evidence-summary" aria-label={t('modelEvidence')}>
      <h2>{t('modelEvidence')}</h2><CandidateBadge finding={finding}/>
      <p className="verdict">{explain(finding)}</p>
      <dl>
        <div><dt>{t('scoreLabel')}</dt><dd className="big-score">{finding.score === null ? t('noScore') : score(finding.score)}</dd></div>
        <div><dt>{t('passKey')}</dt><dd>{score(finding.low)}</dd></div>
        <div><dt>{t('defectKey')}</dt><dd>{score(finding.high)}</dd></div>
        {finding.box && <div><dt>{t('unusualRegion')}</dt><dd><BoxText box={finding.box}/></dd></div>}
        <div><dt>{t('alignmentTitle')}</dt><dd>{alignment && alignment.status === 'ok' ?
          t('alignmentOk', {inliers: alignment.inliers, matches: alignment.matches}) :
          alignment ? t('alignment_failed') : t('alignmentNone')}</dd></div>
        <div><dt>{t('processingTime')}</dt><dd>{t('milliseconds', {value: Math.round(finding.latencyMs)})}</dd></div>
        {finding.policyVersion && <div><dt>{t('policyChoice')}</dt>
          <dd>{t('policyUsed', {version: finding.policyVersion})}</dd></div>}
      </dl>
    </aside>
  </div>;
}

export function RealFindings({job, selected, names, onSelect}: {
  job: Job; selected?: string; names: Names; onSelect: (asset: string) => void;
}) {
  return <section className="panel">
    <div className="section-heading"><h2>{t('batchFindings')}</h2><span className="muted">{t('progress',
      {done: job.findings.length, total: job.assets.length})}</span></div>
    <ScrollRegion label={t('batchFindings')}><table>
      <thead><tr><th>{t('photoName')}</th><th>{t('candidate')}</th><th>{t('scoreLabel')}</th>
        <th>{t('disposition')}</th></tr></thead>
      <tbody>{job.assets.map(id => {
        const current = job.findings.find(item => item.assetId === id);
        const latest = current?.reviews.at(-1);
        const name = nameOf(names, id);
        return <tr className={selected === id ? 'selected-row' : ''} key={id}>
          <th scope="row">{current ? <button className="text-button" onClick={() => onSelect(id)}
            aria-pressed={selected === id} aria-label={t('viewPhoto', {name})}>{name}</button> : name}</th>
          <td><CandidateBadge finding={current}/></td>
          <td>{current ? (current.score === null ? t('noScore') : score(current.score)) : t('absent')}</td>
          <td>{latest ? t(latest.disposition) : t('pending')}</td>
        </tr>;
      })}</tbody>
    </table></ScrollRegion>
  </section>;
}
