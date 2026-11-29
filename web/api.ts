import {message} from './copy';

export type Box = [number, number, number, number];
export type Label = 'acceptable' | 'missing_insert' | 'surface_damage';
export type Split = 'train' | 'validation' | 'test';
export type Condition = 'ordinary' | 'pattern' | 'glare';
export type Model = 'reference-v1' | 'regional-logistic-v1';
export type Candidate = 'PASS_CANDIDATE' | 'REVIEW_REQUIRED' | 'DEFECT_CANDIDATE';
export type Status = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type Disposition = 'accept' | 'reject' | 'hold';
export type AnnotationLabel = 'roi' | Exclude<Label, 'acceptable'>;
export type Asset = {id: string; objectId: string; batch: string; split: Split; view: number;
  condition: Condition; label: Label; region: string | null; box: Box | null; sha256: string};
export type Dataset = {assets: Asset[]; sha256: string; width: number; height: number; rights: string; demoIds: string[]};
export type Region = {name: string; roi: Box; box: Box; score: number; changedFraction: number};
export type Review = {version: number; disposition: Disposition; reason: string; createdAt: string};
export type Finding = {assetId: string; candidate: Candidate; score: number | null; low: number; high: number;
  reason: 'alignment_unavailable' | null; pixelGate: number; topRegion: string | null; regions: Region[];
  reviews: Review[]; latencyMs: number};
export type Job = {id: string; modelVersion: Model; modelSha256: string; status: Status; attempt: number; assets: string[];
  error: string | null; createdAt: string; updatedAt: string; findings: Finding[]};
export type JobSummary = {id: string; model: Model; status: Status; attempt: number; total: number; createdAt: string};
export type Annotation = {version: number; label: AnnotationLabel; box: Box; note: string; createdAt: string};
export type Metrics = {total: number; acceptable: number; defective: number; falseAccepts: number; falseRejects: number;
  reviewRequired: number; falseAcceptRate: number | null; falseRejectRate: number | null; reviewRate: number;
  precision: number | null; recall: number | null; unusableViews: number; matrix: Record<Label, Record<Candidate, number>>};
export type Policy = Metrics & {policy: 'selected' | 'review_light' | 'review_first' | 'single_cut'; low: number; high: number};
export type Failure = {id: string; kind: 'false_accept' | 'false_reject' | 'unusable'; condition: Condition;
  score: number | null; candidate: Candidate; label: Label; topRegion: string | null};
export type Evaluation = {version: Model; evaluatedAt: string; datasetSha256: string; testBatches: string[];
  trainBatches: string[]; validationBatches: string[]; calibration: Policy[]; environment: {cpu: string; python: string};
  results: {thresholds: [number, number]; modelSha256: string; views: Metrics; objects: Metrics;
    byBatch: Record<string, Metrics>; byCondition: Record<Condition, Metrics>; examples: Failure[];
    localization: {meanIouIncludingMisses: number | null; meanIouWhenLocalized: number | null;
      iouAtLeastHalf: number; annotatedDefectiveViews: number};
    latency: {firstMs: number; p50Ms: number; p95Ms: number; warmViewsPerSecond: number; warmViews: number}}};

export const MODELS: Model[] = ['reference-v1', 'regional-logistic-v1'];
export const MODEL_LABEL = {'reference-v1': 'reference', 'regional-logistic-v1': 'logistic'} as const;
export const CANDIDATES: Candidate[] = ['PASS_CANDIDATE', 'REVIEW_REQUIRED', 'DEFECT_CANDIDATE'];
export const LABELS: Label[] = ['acceptable', 'missing_insert', 'surface_damage'];
export const active = (status: Status) => status === 'queued' || status === 'running';
const root = '/api/v1';
export const photo = (asset: string) => root + '/dataset/' + encodeURIComponent(asset) + '/photo';
export const evidence = (job: string, asset: string, kind: 'aligned' | 'overlay') =>
  root + '/inspections/' + encodeURIComponent(job) + '/findings/' + encodeURIComponent(asset) + '/' + kind;

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(message(code));
  }
}

async function request<T>(path: string, method = 'GET', input?: unknown, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(7000);
  const response = await fetch(root + path, {
    method, credentials: 'same-origin', signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: input === undefined ? undefined : {'Content-Type': 'application/json'},
    body: input === undefined ? undefined : JSON.stringify(input),
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const code = body && typeof body === 'object' && 'code' in body && typeof body.code === 'string' ? body.code : '';
    throw new ApiError(response.status, code);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export const api = {
  session: (signal?: AbortSignal) => request<void>('/session', 'POST', undefined, signal),
  dataset: (signal?: AbortSignal) => request<Dataset>('/dataset', 'GET', undefined, signal),
  jobs: (signal?: AbortSignal) => request<JobSummary[]>('/inspections', 'GET', undefined, signal),
  job: (id: string, signal?: AbortSignal) => request<Job>('/inspections/' + id, 'GET', undefined, signal),
  submit: (assetIds: string[], modelVersion: Model, requestKey: string) =>
    request<Job>('/inspections', 'POST', {assetIds, modelVersion, requestKey}),
  attempt: (id: string, action: 'cancel' | 'retry', expectedAttempt: number) =>
    request<Job>('/inspections/' + id + '/' + action, 'POST', {expectedAttempt}),
  review: (job: string, assetId: string, expectedVersion: number, disposition: Disposition, reason: string) =>
    request<Job>('/inspections/' + job + '/review', 'PATCH', {assetId, expectedVersion, disposition, reason}),
  annotations: (asset: string, signal?: AbortSignal) =>
    request<Annotation[]>('/dataset/' + asset + '/annotations', 'GET', undefined, signal),
  annotate: (asset: string, expectedVersion: number, label: AnnotationLabel, box: Box, note: string) =>
    request<Annotation[]>('/dataset/' + asset + '/annotations', 'POST', {expectedVersion, label, box, note}),
  evaluation: (model: Model, signal?: AbortSignal) =>
    request<Evaluation>('/models/' + model + '/evaluation', 'GET', undefined, signal),
};
