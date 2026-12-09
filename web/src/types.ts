// Shapes of the data the API sends. Engine data (cases, forms, rules) keeps the engine's camelCase keys.
// Big engine objects are typed loosely (Dict) on purpose: the engine is the source of truth for them,
// and React only reads the few keys it displays.

export type Dict = Record<string, any>;

export interface Person { id: string; name: string; role: string; roleLabel: string; title: string; unit: string; email?: string }

export interface Bootstrap {
  /** "entra" when Microsoft sign-in is on: ``me`` is then the signed-in person and "Viewing as" is hidden. */
  authMode: 'demo' | 'entra';
  /** True when AURA_MAIL=graph: emails in the outbox are also sent. */
  mailSending: boolean;
  me: string | null;
  logoutUrl: string | null;
  people: Person[];
  rules: Dict;
  stageLabels: Record<string, string>;
  tierLabels: Record<string, string>;
  roleLabels: Record<string, string>;
  stages: string[];
  formFields: { k: string; label: string }[];
  toolStatus: Record<string, string>;
  scopeOpts: { id: string; label: string; help?: string }[];
  autonomyOpts: { id: string; label: string }[];
  ongoingBasis: Record<string, string>;
  ctlStatus: Record<string, string>;
  questionOptions: Record<string, { id: string; label: string }[]>;
  clockOffsetMs?: number;
  serverNow?: number;
}

/** One input in an action dialog, as the engine's actions_for describes it. */
export interface Field {
  name: string;
  type: string; // text, textarea, select, number, checks, hidden, note, measures, overrides, support, panelnotes, smetable, stkblock
  label?: string;
  value?: any;
  required?: boolean;
  options?: Dict[];
  tab?: string;
  sec?: string;
  secTitle?: string;
  [k: string]: any;
}

/** Something a person can do now, from the engine's actions_for. */
export interface Action {
  id: string;
  label: string;
  tone: string;
  fields: Field[];
  intro?: string;
  inline?: boolean;
  hidden?: boolean;
  /** A finalizing action whose tabs can also be saved for the other reviewers without deciding (review_draft). */
  canDraft?: boolean;
  form?: boolean;
  tabs?: [string, string][];
  defaultTab?: string;
  confirmLabel?: string;
  /** The confirmation shown after the action succeeds, when it says more than "Done". */
  doneText?: string;
  disabled?: boolean;
  why?: string;
  blockedMsg?: string;
  evidenceId?: string;
}

export interface CaseRow {
  id: string; title: string; submitterId: string; ownerId?: string; advisorId?: string;
  stage: string; stageLabel: string; tier?: string; tierLabel: string; returned: boolean;
  dueAt?: number; late: boolean; stageSince?: number;
  gaps: { gates: number; newStops: number; other: number };
  stopFlags: string[]; acceptanceExpired: boolean; notPermitted: boolean;
  awaitingSignoff?: boolean; budget?: boolean; createdAt?: number;
}

export interface QueueItem extends CaseRow { why: string; actions: string[]; readyToFinalize: boolean; deadlock: boolean }

export interface CaseDetail {
  case: Dict;
  row: CaseRow;
  actions: Action[];
  editable: boolean;
  waitingOn: string[];
  /** People who may be named to confirm a control on this case. */
  confirmers: string[];
  /** Why the viewing reviewer cannot review this case, or ''. */
  dutyBlock: string;
  scoring: Dict | null;
  support: Dict;
  measures: Dict[];
  stopFlags: string[];
  consultNeeds: Dict;
  review: Dict | null;
  roi: Dict;
  budgetFlag: Dict | null;
  auditCheck: { ok: boolean; entries: number; [k: string]: any };
  /** Data readiness: checks met, of, needed, ok. */
  ready: { count: number; of: number; need: number; ok: boolean };
  /** Risk and readiness answers in words, with Missing marks once the case is scored. */
  answerRows: { questions: { id: string; label: string; guidance?: string; value: string | null; off: boolean; miss: 'gate' | 'any' | null }[];
    readiness: { id: string; text: string; guidance?: string; value: boolean | 'unknown' | null; miss: boolean }[] };
  gapLists: { gates: string[]; other: string[]; newStops: string[] };
  kpis: { rows: Dict[]; history: { at: number; by: string; text: string }[]; approved: boolean; proposed: Dict[]; proposedDiffers: boolean };
  rulesVersion: number;
  now: number;
  rounds: Dict[];
  decLabels: Record<string, string>;
}

export interface Mail { ts: number; n?: number; to: string[]; subject: string; body: string; kind?: string; second?: boolean; x?: unknown; ref: { id: string; title: string };
  /** Present when the email was sent (or tried) with sending on. */
  delivery?: { status: 'sent' | 'failed' | 'skipped'; at: number; to: string[]; missing?: string[]; error?: string; sentTo?: string[] } }

/** One row of the Audit log: an audit entry plus its case and the actor's name (GET /api/audit). */
export interface AuditEntry {
  ts: number; actor: string; actorName: string; action: string; note?: string;
  from?: string; to?: string; auto?: boolean; rv?: number; hash?: string;
  caseId: string; caseTitle: string;
}

/** GET /api/audit: the first rows that match, newest first, and how many matched in all. */
export interface AuditPage { entries: AuditEntry[]; total: number }

/** POST /api/audit/verify: the hash chain check on every case, and when it ran. */
export interface AuditCheck {
  at: number;
  results: { id: string; ok: boolean; entries: number; brokenAt?: number; reason?: string }[];
}

/** A course's state for one person. JavaScript trainingState. */
export type TrainingState = 'current' | 'soon' | 'due' | 'overdue';

/** One course as the person acting sees it. */
export interface TrainingCard {
  id: string; title: string; summary?: string; link?: string; contact?: string;
  refreshMonths: number; version?: string; requiredToSubmit?: boolean;
  state: TrainingState; completedAt: number | null; completedVersion: string | null; validUntil: number | null;
}

/** GET /api/training: my courses, and for the lead, auditor and admin, everyone's. */
export interface TrainingPageData {
  mine: TrainingCard[];
  dueCount: number;
  canMark: boolean;
  canRemind: boolean;
  matrix: null | {
    trainings: { id: string; title: string }[];
    rows: { id: string; name: string; title: string; unit: string; states: Record<string, TrainingState | null> }[];
  };
}

/** A goal shown under a dashboard figure; met is null when there is no data to compare yet. */
export interface Goal { text: string; met: boolean | null }

/** GET /api/dashboard. Every figure is worked out by the API; the page only draws it. */
export interface DashboardData {
  kpis: {
    open: number; inReview: number; alerts: number;
    overdue: { count: number; pct: number; goal: Goal | null };
    avgDays: { value: number | null; goal: Goal | null };
    reachProd: { pct: number; goal: Goal | null };
    sentBack: { pct: number; goal: Goal | null };
    value: { text: string; goal: Goal | null };
  };
  pipeline: { stage: string; label: string; total: number; tiers: Record<string, number> }[];
  sentBackAt: { label: string; count: number }[];
  rejected: { label: string; count: number }[];
  mostOverdue: { id: string; title: string; stage: string; stageLabel: string; daysOverdue: number; dueAt: number }[];
  recent: AuditEntry[];
  alerts: { id: string; title: string; stageLabel: string; tier?: string; tierLabel: string; items: string[] }[];
  exceptions: {
    days: number; periods: [number, string][]; kinds: [string, string][];
    rows: { head: string; total: number; kinds: Record<string, number>; cases: { id: string; title: string; stageLabel: string; tier?: string; tierLabel: string }[] }[];
  };
  training: null | { id: string; title: string; requiredToSubmit: boolean; applies: number; ok: number; soon: number; notDone: number }[];
}
