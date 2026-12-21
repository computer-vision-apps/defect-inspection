import {message} from './copy';

export type Box = [number, number, number, number];
export type Label = 'acceptable' | 'missing_insert' | 'surface_damage';
export type Split = 'train' | 'validation' | 'test';
export type Condition = 'ordinary' | 'pattern' | 'glare';
export type Model = 'reference-v1' | 'regional-logistic-v1';
export const TRAY = 'synthetic-tray';
export type Candidate = 'PASS_CANDIDATE' | 'REVIEW_REQUIRED' | 'DEFECT_CANDIDATE';
export type Status = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type Disposition = 'accept' | 'reject' | 'hold';
export type AnnotationLabel = 'roi' | Exclude<Label, 'acceptable'>;
export type Asset = {id: string; objectId: string; batch: string; split: Split; view: number;
  condition: Condition; label: Label; region: string | null; box: Box | null; sha256: string};
export type Dataset = {assets: Asset[]; sha256: string; width: number; height: number; rights: string; demoIds: string[]};
export type Region = {name: string; roi: Box; box: Box; score: number; changedFraction: number};
export type Review = {version: number; disposition: Disposition; reason: string; createdAt: string};
export type Alignment = {status: 'ok' | 'failed'; matches: number; inliers: number; inlierRatio: number};
export type Finding = {assetId: string; candidate: Candidate; score: number | null; low: number; high: number;
  reason: 'alignment_unavailable' | 'alignment_failed' | null; pixelGate: number | null; topRegion: string | null;
  regions: Region[]; reviews: Review[]; latencyMs: number; box?: Box | null; size?: [number, number];
  alignment?: Alignment | null; policyVersion?: number};
export type JobPolicy = {version: number; low: number; high: number};
export type Job = {id: string; category: string; policy: JobPolicy | Record<string, never>; modelVersion: string;
  modelSha256: string; status: Status; attempt: number; assets: string[]; error: string | null; createdAt: string;
  updatedAt: string; findings: Finding[]};
export type JobSummary = {id: string; model: string; category: string; status: Status; attempt: number; total: number;
  createdAt: string};
export type Family = 'padim' | 'patchcore' | 'reference' | 'tray';
export type Counts = {total: number; good: number; defective: number; falseAccepts: number; falseRejects: number;
  reviewRequired: number; unscored: number; falseAcceptRate: number | null; falseRejectRate: number | null;
  reviewRate: number | null};
export type PolicyEntry = {version: number; low: number; high: number; note: string; builtIn: boolean; counts: Counts;
  createdAt: string | null};
export type ModelInfo = {version: string; family: Family; sha256: string; defaultPolicy: PolicyEntry | null};
export type Category = {id: string; kind: 'synthetic' | 'real'; dataset: string; datasetCategory: string; license: string;
  trainImages: number; samples: number; models: ModelInfo[]};
export type Upload = {id: string; name: string; size: number; width: number; height: number; createdAt: string};
export type Sample = {id: string; label: 'good' | 'defect'; defectType: string | null};
export type ValidationImage = {id: string; label: 'good' | 'defect'; defectType: string | null; score: number | null};
export type Validation = {category: string; model: string; images: ValidationImage[]};
export type AppConfig = {mode: 'local' | 'demo'; maxUploadBytes: number; itemsPerJob: number; ttlMinutes: number | null};
export type RealModelResult = {family: Family; artifactSha256: string; imageAuroc: number | null;
  pixelAuroc: number | null; unscored: number; policy: {version: number; low: number; high: number; source: string};
  scoreCoverage?: {defective: number; good: number; pixelMasks: number; pixelGood: number};
  operatingPoint: Counts; byDefect: Record<string, {images: number; passed: number; review: number; flagged: number;
    flaggedRecall: number; caughtRecall: number}>;
  latency: {p50Ms: number; p95Ms: number; images: number; inputSize: number};
  images: {id: string; label: string; defectType: string | null; score: number | null; candidate: Candidate;
    reason: string | null}[]};
export type RealEvaluation = {category: string; dataset: string; datasetCategory: string; license: string;
  evaluatedAt: string; testImages: number; trainImages: number; validationImages: number;
  environment: {cpu: string; python: string; onnxruntime: string; peakWorkingSetMiB: number | null};
  models: Record<string, RealModelResult>;
  skippedModels?: Record<string, {family: Family; reason: 'no_validation_policy'}>};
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
export const uploadPhoto = (id: string) => root + '/uploads/' + encodeURIComponent(id) + '/photo';
export const samplePhoto = (category: string, id: string) =>
  root + '/categories/' + encodeURIComponent(category) + '/samples/' + encodeURIComponent(id) + '/photo';
export const photo = (asset: string) => root + '/dataset/' + encodeURIComponent(asset) + '/photo';
export const evidence = (job: string, asset: string, kind: 'aligned' | 'overlay') =>
  root + '/inspections/' + encodeURIComponent(job) + '/findings/' + encodeURIComponent(asset) + '/' + kind;

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(message(code));
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  const code = body && typeof body === 'object' && 'code' in body && typeof body.code === 'string' ? body.code : '';
  return new ApiError(response.status, code);
}

async function request<T>(path: string, method = 'GET', input?: unknown, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(7000);
  const response = await fetch(root + path, {
    method, credentials: 'same-origin', signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: input === undefined ? undefined : {'Content-Type': 'application/json'},
    body: input === undefined ? undefined : JSON.stringify(input),
  });
  if (!response.ok) throw await failure(response);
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
  submitReal: (category: string, assetIds: string[], modelVersion: string, policyVersion: number, requestKey: string) =>
    request<Job>('/inspections', 'POST', {category, assetIds, modelVersion, policyVersion, requestKey}),
  async config(signal?: AbortSignal): Promise<AppConfig> {
    const config = await request<AppConfig | null>('/config', 'GET', undefined, signal);
    if (!config || (config.mode !== 'local' && config.mode !== 'demo')
      || !Number.isSafeInteger(config.maxUploadBytes) || config.maxUploadBytes < 1
      || !Number.isSafeInteger(config.itemsPerJob) || config.itemsPerJob < 1 || config.itemsPerJob > 24
      || (config.mode === 'local' ? config.ttlMinutes !== null
        : config.ttlMinutes === null || !Number.isSafeInteger(config.ttlMinutes)
          || config.ttlMinutes < 1 || config.ttlMinutes > 30)) {
      throw new ApiError(502, 'config_unverified');
    }
    return config;
  },
  categories: (signal?: AbortSignal) => request<Category[]>('/categories', 'GET', undefined, signal),
  samples: (category: string, signal?: AbortSignal) =>
    request<Sample[]>('/categories/' + category + '/samples', 'GET', undefined, signal),
  validation: (category: string, model: string, signal?: AbortSignal) =>
    request<Validation>('/categories/' + category + '/models/' + model + '/validation', 'GET', undefined, signal),
  policies: (category: string, model: string, signal?: AbortSignal) =>
    request<PolicyEntry[]>('/categories/' + category + '/models/' + model + '/policies', 'GET', undefined, signal),
  savePolicy: (category: string, model: string, expectedVersion: number, low: number, high: number, note: string) =>
    request<PolicyEntry[]>('/categories/' + category + '/models/' + model + '/policies', 'POST',
      {expectedVersion, low, high, note}),
  realEvaluation: (category: string, signal?: AbortSignal) =>
    request<RealEvaluation>('/categories/' + category + '/evaluation', 'GET', undefined, signal),
  uploads: (signal?: AbortSignal) => request<Upload[]>('/uploads', 'GET', undefined, signal),
  removeUpload: (id: string) => request<void>('/uploads/' + id, 'DELETE'),
  async upload(file: File): Promise<Upload> {
    const response = await fetch(root + '/uploads', {
      method: 'POST', credentials: 'same-origin', signal: AbortSignal.timeout(30000), body: file,
      headers: {'Content-Type': file.type, 'X-File-Name': encodeURIComponent(file.name)},
    });
    if (!response.ok) throw await failure(response);
    return response.json();
  },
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
