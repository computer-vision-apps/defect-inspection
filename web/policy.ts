import type {ValidationImage} from './api';

export type Tally = {good: number; defective: number; falseAccepts: number; falseRejects: number; review: number};

/**
 * What the thresholds (low, high) would have done on these photos. A score below `low` passes, from `high` up is
 * called a defect, and the band between needs a person. A photo without a score always needs a person.
 * This mirrors `policy.count` on the server, which recomputes the counts again when a policy is saved.
 */
export function tally(images: ValidationImage[], low: number, high: number): Tally {
  const out: Tally = {good: 0, defective: 0, falseAccepts: 0, falseRejects: 0, review: 0};
  for (const image of images) {
    const defect = image.label === 'defect';
    if (defect) out.defective += 1;
    else out.good += 1;
    if (image.score === null) out.review += 1;
    else if (image.score < low) out.falseAccepts += defect ? 1 : 0;
    else if (image.score >= high) out.falseRejects += defect ? 0 : 1;
    else out.review += 1;
  }
  return out;
}

/** The largest score, rounded up, as the right end of the sliders. */
export function sliderMax(images: ValidationImage[]): number {
  const top = Math.max(0, ...images.map(image => image.score ?? 0));
  if (top === 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(top));
  return Math.ceil((top * 1.25) / magnitude) * magnitude;
}
