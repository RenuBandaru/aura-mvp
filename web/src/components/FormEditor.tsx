// The use case form, while the submitter (or the owner signing off) can still edit it. Port of build
// 27's ucFormHtml, in the same six sections. As you type, the form is sent to the API's preview
// endpoint, and the engine answers which questions and controls apply and what is still missing, so
// the rules stay in one place.

import { useEffect, useRef, useState } from 'react';
import { post } from '../api';
import { useApp } from '../state';
import type { CaseDetail, Dict } from '../types';
import { ALERT, AdvisorNote, InfoTip } from './bits';
import { MeasuresEditor, toRows } from './MeasuresEditor';
import { fdate, money } from '../format';

const SECTIONS: [string, string][] = [['about', 'The idea'], ['cost', 'Cost'], ['measures', 'KPIs'], ['risk', 'Risk'], ['ready', 'Data'], ['controls', 'Controls']];
/** Full section names, for tooltips and the Next buttons. JavaScript FTAB_FULL. */
const FULL: Record<string, string> = { about: 'About the idea', cost: 'Cost and budget', measures: 'KPIs (key performance indicators)', risk: 'Risk questions', ready: 'Data readiness', controls: 'Controls' };
const OWNER_ROLES = ['submitter', 'stakeholder', 'exec'];

/** What the editor holds: the case form, with KPIs as editable text rows. */
export type DraftForm = Dict;
export const draftFrom = (form: Dict): DraftForm => ({ ...form, measures: toRows(form.measures), answers: { ...(form.answers || {}) },
  readiness: { ...(form.readiness || {}) }, controls: [...(form.controls || [])], attesters: { ...(form.attesters || {}) }, evidence: { ...(form.evidence || {}) } });

/** The current answer as the token the inputs use: yes/no questions store true and false. */
const token = (q: Dict, a: unknown) => (q.type === 'yesno' ? (a === true ? 'yes' : a === false ? 'no' : a) : a);
const fromToken = (q: Dict, t: string) => (q.type === 'yesno' ? (t === 'yes' ? true : t === 'no' ? false : t) : t);

export function FormEditor({ d, form, setForm, onPreview, unitId, accepting, returned, jump, showNeed, onEvidence, onRemoveEvidence, onRequest, onExisting }: {
  d: CaseDetail; form: DraftForm; setForm: (f: DraftForm) => void; onPreview: (p: Dict | null) => void;
  /** A submit was tried with answers missing: list them at the top and mark them (build 27's S.need). */
  showNeed?: boolean;
  /** Open the evidence dialog for a claimed control. */
  onEvidence: (controlId: string) => void;
  onRemoveEvidence: (evidenceId: string) => void;
  /** "Send confirmation requests...". */
  onRequest: () => void;
  /** "Existing solutions" next to Alternatives considered. */
  onExisting: () => void;
  /** The case's business unit, shown until the form names one. */
  unitId?: string;
  /** The owner is signing off, so the owner cannot be changed. */
  accepting?: boolean;
  returned?: boolean;
  /** Show this section; n changes each time the page asks, so asking twice works. */
  jump?: { k: string; n: number };
}) {
  const { boot, me, name } = useApp();
  const R = boot.rules;
  const caseId = d.case.id, c = d.case;
  const [sec, setSec] = useState('about');
  const [preview, setPreview] = useState<Dict | null>(null);
  const timer = useRef<number>();
  useEffect(() => { if (jump) setSec(s => (s === 'all' ? 'all' : jump.k)); }, [jump]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      post<Dict>(`/cases/${caseId}/preview`, { form }).then(p => { setPreview(p); onPreview(p); }).catch(() => undefined);
    }, 250);
    return () => window.clearTimeout(timer.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form, caseId]);

  const set = (k: string, v: unknown) => setForm({ ...form, [k]: v });
  const setIn = (k: string, id: string, v: unknown) => {
    const next = { ...(form[k] || {}) };
    if (v === undefined || v === '') delete next[id]; else next[id] = v;
    setForm({ ...form, [k]: next });
  };
  const gapFields = new Set<string>(preview?.submitGaps?.fields || []);
  const need = (k: string) => !!showNeed && boot.formFields.some(x => x.k === k && gapFields.has(x.label));
  const Help = ({ t }: { t?: React.ReactNode }) => t ? <span className="help">{t}</span> : null;
  const T = (k: string, label: string, area = false, wide = false, help?: React.ReactNode, placeholder?: string) => (
    <div className={'field' + (wide ? ' wide' : '') + (need(k) ? ' need' : '')}><label htmlFor={'uf_' + k}>{label}</label>
      {area ? <textarea id={'uf_' + k} value={form[k] ?? ''} placeholder={placeholder} onChange={e => set(k, e.target.value)} />
        : <input id={'uf_' + k} type="text" value={form[k] ?? ''} placeholder={placeholder} onChange={e => set(k, e.target.value)} />}<Help t={help} /></div>
  );
  const S = (k: string, label: string, opts: { id: string; label: string }[], wide = false, help?: React.ReactNode, choose = true) => (
    <div className={'field' + (wide ? ' wide' : '') + (need(k) ? ' need' : '')}><label htmlFor={'uf_' + k}>{label}</label>
      <select id={'uf_' + k} value={form[k] ?? ''} onChange={e => set(k, e.target.value)}>
        {choose && <option value="">Choose...</option>}{opts.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}</select><Help t={help} /></div>
  );
  const N = (k: string, label: string, help?: React.ReactNode) => (
    <div className={'field' + (need(k) ? ' need' : '')}><label htmlFor={'uf_' + k}>{label}</label><input id={'uf_' + k} type="number" min={0} step="any" value={form[k] ?? ''} onChange={e => set(k, e.target.value)} /><Help t={help} /></div>
  );

  const shownQ = new Set(preview?.questionsShown || []);
  const needs: Dict = preview?.controlNeeds || {};
  const gaps = preview?.submitGaps;
  const owners = boot.people.filter(p => OWNER_ROLES.includes(p.role));
  // The business unit and department rows from the organization; a row that was turned off stays listed only where it is already chosen.
  const curUnit = form.unitId || unitId || '';
  const allRows: Dict[] = R.units || [];
  const rowsFor = (keep?: string) => allRows.filter(u => u.enabled !== false || u.id === keep);
  const rowLabels = allRows.map(u => u.label);
  const budgetValue = form.budgetSource || allRows.find(u => u.id === (unitId || curUnit))?.label || '';
  // The budget holder starts as the suggestion's business unit; after that it is the submitter's choice.
  useEffect(() => { if (!form.budgetSource && budgetValue) set('budgetSource', budgetValue); }, [form.budgetSource, budgetValue]); // eslint-disable-line react-hooks/exhaustive-deps
  const confirmers = (d.confirmers || []).map(id => boot.people.find(p => p.id === id)).filter(Boolean) as typeof boot.people;
  const canSave = d.actions.some(a => a.id === 'save_draft');
  const controls = (R.controls || []).filter((k: Dict) => k.enabled !== false && (needs[k.id] || form.controls.includes(k.id)))
    .sort((a: Dict, b: Dict) => Number(needs[b.id]?.level === 'required') - Number(needs[a.id]?.level === 'required'));

  // What is still to answer in each section, for the badges on the section tabs (the API's tabGaps).
  const left: Record<string, number> = preview?.sectionGaps || { about: 0, cost: 0, measures: 0, risk: 0, ready: 0, controls: 0 };
  const total = SECTIONS.reduce((a, [k]) => a + left[k], 0), doneN = SECTIONS.filter(([k]) => !left[k]).length;
  const all = sec === 'all';
  const show = (k: string) => all || sec === k;
  const go = (k: string) => { setSec(k); window.scrollTo({ top: 0 }); };
  /** Back and Next buttons under each section. JavaScript fnav. */
  const Nav = ({ k }: { k: string }) => {
    if (all) return null;
    const i = SECTIONS.findIndex(x => x[0] === k), prev = SECTIONS[i - 1], next = SECTIONS[i + 1];
    return <div className="fnav">{prev ? <button type="button" className="btn" onClick={() => go(prev[0])}>&larr; {FULL[prev[0]]}</button> : <span />}
      {next ? <button type="button" className="btn" onClick={() => go(next[0])}>Next: {FULL[next[0]]} &rarr;</button> : <span />}</div>;
  };
  const ownerId = form.ownerId || '';
  const ownerHint = ownerId === me.id ? 'You own this use case, so submitting sends it straight to triage.'
    : (name(ownerId) || 'The owner') + ' will be asked to sign off first. They can edit the draft, accept (which submits it) or decline with a reason. The review clock starts only at submission.';
  const naCtl = form.controls.filter((id: string) => !needs[id]).map((id: string) => R.controls.find((k: Dict) => k.id === id)).filter(Boolean);

  return (
    <div className="card">
      <h2>Use case details <span className="chip">{accepting ? 'You are the owner: edit, then accept or decline' : returned ? 'Returned, please update' : 'Editable'}</span></h2>
      {showNeed && gaps && <NeedBox gaps={gaps} onTab={k => go(k)} />}
      <div className="tabs" role="tablist" aria-label="Form sections">
        {SECTIONS.map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={k === sec} title={FULL[k]} onClick={() => setSec(k)}>{l}
          {preview && <span className={'n ' + (left[k] ? 'bad' : 'ok')} title={left[k] ? left[k] + ' still to answer' : 'Complete'}>{left[k] ? left[k] : '\u2713'}</span>}</button>)}
      </div>
      <div className="fprow"><span className="muted small" aria-live="polite">{preview ? (total ? `${doneN} of ${SECTIONS.length} sections complete. ${total} answer${total > 1 ? 's' : ''} still needed before you can submit.`
        : 'All sections complete. You can submit for triage.') : ''}</span>
        <button type="button" className="btn ghost sm" aria-pressed={all} onClick={() => setSec(all ? 'about' : 'all')}>{all ? 'Show one section at a time' : 'Show all on one page'}</button></div>

      {show('about') && <div className="fallsec"><div className="formgrid">
        <div className="field"><label htmlFor="uf_unitId">Business unit and department</label>
          <select id="uf_unitId" value={curUnit} onChange={e => set('unitId', e.target.value)}>
            {rowsFor(curUnit).map((u: Dict) => <option key={u.id} value={u.id}>{u.label}</option>)}</select>
          <AdvisorNote unitId={curUnit} /><Help t="Decides your adoption advisor. Changing it sends the case to that advisor." /></div>
        <div className="field"><label htmlFor="uf_process">Affected process or department</label>
          <select id="uf_process" value={form.process ?? ''} onChange={e => set('process', e.target.value)}>
            <option value="">Choose...</option>
            {form.process && !rowLabels.includes(form.process) && <option value={form.process}>{form.process}</option>}
            {rowsFor().map((u: Dict) => <option key={u.id} value={u.label}>{u.label}</option>)}</select>
          <Help t="The business unit or department whose work this changes, if it is not the one above." /></div>
        {T('problem', 'Problem to solve', true, true)}
        {T('solution', 'Proposed solution: what will be built or bought, how it works, what data it uses, who uses it and what it can do on its own', true, true)}
        {T('businessCase', 'Business case', true)}{T('successMetric', 'Success metric, in words', true)}
        {T('dataRequired', 'Data required', false, true)}
        {S('ucType', 'Type of AI use case', R.ucTypes || [], true, 'This decides which questions you see.')}
        <div className={'field' + (need('ownerId') || need('owner') ? ' need' : '')}><label htmlFor="uf_ownerId">Owner (accountable, usually holds the budget)</label>
          <select id="uf_ownerId" value={ownerId} disabled={accepting} onChange={e => set('ownerId', e.target.value)}>
            {owners.map(p => <option key={p.id} value={p.id}>{p.name}, {p.title}</option>)}</select><Help t={ownerHint} /></div>
        <div className={'field' + (need('sponsor') ? ' need' : '')}><label htmlFor="uf_sponsor">Sponsor</label>
          <input id="uf_sponsor" type="text" list="sponsorlist" autoComplete="off" value={form.sponsor ?? ''} placeholder="Start typing a name" onChange={e => set('sponsor', e.target.value)} />
          <datalist id="sponsorlist">{boot.people.filter(p => p.role !== 'admin').map(p => <option key={p.id} value={p.name}>{p.title}</option>)}</datalist>
          <Help t="Pick from the list or type a name that is not in it." /></div>
        {N('valueUSD', 'Estimated annual benefit value (USD)')}
      </div><Nav k="about" /></div>}

      {show('cost') && <div className="fallsec"><h3 style={{ margin: '0 0 4px' }}>Cost and budget</h3>
        <p className="muted small" style={{ marginBottom: 6 }}>This is where the adoption advisor and the owner get involved. Zero is a valid answer, but it must be entered. Include token and subscription costs in the ongoing cost.</p>
        <div className="formgrid">
        {N('costUSD', 'One-time cost (USD)')}{N('ongoingCostUSD', 'Ongoing cost (USD)')}
        <div className="field"><label htmlFor="uf_ongoingBasis">The ongoing cost is</label>
          <select id="uf_ongoingBasis" value={form.ongoingBasis || 'total_year'} onChange={e => set('ongoingBasis', e.target.value)}>
            <option value="total_year">A total, per year</option><option value="per_user_month">Per user, per month</option></select>
          <Help t="A high per-user cost gets extra budget scrutiny from reviewers. It never stops the case." /></div>
        <div className={'field' + (need('budgetSource') ? ' need' : '')}><label htmlFor="uf_budgetSource">Whose budget pays for it?</label>
          <select id="uf_budgetSource" value={budgetValue} onChange={e => set('budgetSource', e.target.value)}>
            {budgetValue && !rowLabels.includes(budgetValue) && <option value={budgetValue}>{budgetValue}</option>}
            {rowsFor().map((u: Dict) => <option key={u.id} value={u.label}>{u.label}</option>)}</select>
          <Help t="Starts as the business unit of the suggestion. If the cost comes out of the IT budget, the owner should be IT." /></div>
        <div className={'field wide' + (need('alternatives') ? ' need' : '')}><label htmlFor="uf_alternatives">Alternatives considered, including doing it another way (optional) <button type="button" className="btn sm" style={{ marginLeft: 8 }} onClick={onExisting}>Existing solutions</button></label>
          <textarea id="uf_alternatives" value={form.alternatives ?? ''} onChange={e => set('alternatives', e.target.value)} /></div>
        {T('costOfNothing', 'Cost and/or risk if not approved (optional)', true, true)}
        {preview?.budgetFlag && <p className="callout warn wide">The ongoing cost is {money(preview.budgetFlag.amount)} per user per month, above the {money(preview.budgetFlag.limit)} limit, so the budget gets extra scrutiny.</p>}
      </div><Nav k="cost" /></div>}

      {show('measures') && <div className="fallsec"><h3 style={{ margin: '0 0 4px' }}>KPIs: how will we know it works, and when should we take a closer look?</h3>
        <p className="muted small" style={{ marginBottom: 6 }}>Propose up to four KPIs (key performance indicators). The approver can edit them. Each needs a pilot target and a warning threshold. If a result passes the warning threshold, the governance lead is alerted and decides what to do. The unit is a label only.</p>
        <MeasuresEditor idPrefix="uf_" rows={form.measures} onChange={r => set('measures', r)} minRows={!c.triage && !c.returned && !c.priorAcceptance && !c.acceptance ? 1 : 0} /><Nav k="measures" /></div>}

      {show('risk') && <div className="fallsec"><h3 style={{ margin: '0 0 4px' }}>Reach and autonomy</h3>
        <div className="formgrid">{S('scope', 'Reach', boot.scopeOpts, false, (boot.scopeOpts.find((o: Dict) => o.id === form.scope) as Dict | undefined)?.help, false)}{S('autonomy', 'How much does it act on its own?', boot.autonomyOpts, false, undefined, false)}</div>
        <h3 style={{ margin: '14px 0 4px' }}>Risk questions</h3>{(R.questions || []).filter((q: Dict) => q.enabled !== false && shownQ.has(q.id)).map((q: Dict) => {
        const opts = boot.questionOptions[q.id] || [];
        const cur = token(q, form.answers[q.id]);
        const missing = showNeed && gaps?.questions.some((x: Dict) => x.id === q.id);
        return <div key={q.id} className={'qa' + (missing ? ' need' : '')}><span>{q.text} <InfoTip text={q.guidance} label={q.short} /></span><span className="yn">
          {q.type === 'multi' ? opts.map(o => <label key={o.id}><input type="checkbox" checked={(form.answers[q.id] || []).includes(o.id)}
            onChange={e => { const list = (form.answers[q.id] || []).filter((x: string) => x !== o.id); setIn('answers', q.id, e.target.checked ? [...list, o.id] : list.length ? list : undefined); }} /> {o.label}</label>)
            : q.type === 'single' ? <select aria-label={q.short || q.text} value={String(cur ?? '')} onChange={e => setIn('answers', q.id, e.target.value ? fromToken(q, e.target.value) : undefined)}>
              <option value="">Choose...</option>{opts.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}</select>
            : opts.map(o => <label key={o.id}><input type="radio" name={'qa_' + q.id} checked={cur === o.id} onChange={() => setIn('answers', q.id, fromToken(q, o.id))} /> {o.label}</label>)}
        </span></div>;
      })}<Nav k="risk" /></div>}

      {show('ready') && <div className="fallsec"><h3 style={{ margin: '0 0 4px' }}>Data readiness: is it feasible?</h3>{(R.readiness || []).filter((r: Dict) => r.enabled !== false).map((r: Dict) => {
        const cur = form.readiness[r.id];
        const missing = showNeed && gaps?.readiness.some((x: Dict) => x.id === r.id);
        return <div key={r.id} className={'qa' + (missing ? ' need' : '')}><span>{r.text} <InfoTip text={r.guidance} label={r.text} /></span><span className="yn">
          {[['yes', true, 'Yes'], ['no', false, 'No'], ['unknown', 'unknown', 'Not known']].map(([k, val, l]) =>
            <label key={String(k)}><input type="radio" name={'rd_' + r.id} checked={cur === val} onChange={() => setIn('readiness', r.id, val)} /> {String(l)}</label>)}
        </span></div>;
      })}<Nav k="ready" /></div>}

      {show('controls') && <div className="fallsec"><h3 style={{ margin: '0 0 6px' }}>Controls in place or planned</h3>
        {naCtl.length > 0 && <div className="callout warn" style={{ marginBottom: 8 }}><b>{naCtl.length === 1 ? 'A control you claimed no longer applies' : naCtl.length + ' controls you claimed no longer apply'} to your answers</b>
          <span className="small">{naCtl.map((k: Dict) => k.short || k.text).join('; ')}. They earn no credit now, but nothing is lost: if you change the answer back they count again, with their evidence and confirmations. You can leave them, or untick them to remove them. A confirmer who was asked will be told their input is no longer needed for that control.</span></div>}
        <p className="muted small" style={{ marginBottom: 6 }}>Your answers decide which controls are <b>required</b> for this use case. Claim each required control before you submit. If you cannot back a claim, work with the owner, the adoption advisor, or the governance lead before you submit. Recommended controls are optional. Controls marked "Needs confirmation" need a named person to confirm them. Evidence you attach also counts as support. On other controls, name a confirmer too: it strengthens your request. Approval is never held up waiting for one. You can send the requests before you submit: the people you name can respond any time before approval.</p>
        <div className="checks" id="ctlbox">{controls.map((k: Dict) => {
          const picked = form.controls.includes(k.id), nd = needs[k.id], req = k.attest === 'required';
          const asked = (c.attestations || []).find((a: Dict) => a.controlId === k.id);
          const attNeed = showNeed && gapFields.has('Someone to confirm: ' + k.text);
          return <div key={k.id} className={'ctl' + (picked && !nd ? ' na' : '') + (nd?.level === 'required' && !picked ? ' reqopen' : '')} data-ctlid={k.id}>
            <label><input type="checkbox" checked={picked}
              onChange={e => set('controls', e.target.checked ? [...form.controls, k.id] : form.controls.filter((x: string) => x !== k.id))} />
              {' '}{k.text} {picked && !nd && <span className="chip">Does not apply to your answers</span>}{' '}
              {req && <span className="chip warn" title="Name a person who can confirm this control. Evidence you add also counts as support.">Needs confirmation</span>}
              {asked && <> <span className={'chip ' + (asked.status === 'confirmed' ? 'ok' : asked.status === 'declined' ? 'bad' : 'warn')}>
                {asked.status === 'pending' ? 'Asked ' + name(asked.personId) + ', no reply yet' : name(asked.personId) + ' ' + asked.status}</span></>}</label>
            <div className="ctlneed small">{nd?.level && <>{nd.level === 'required' ? <span className="chip bad">Required</span> : <span className="chip">Recommended</span>}{' '}
              <span className="muted">because: {(nd.reasons || []).filter((r: Dict) => r.level === nd.level).map((r: Dict) => r.label).join('; ')}</span></>}</div>
            {picked && <div className="attrow" id={'attrow_' + k.id}>
              <div className={'field' + (attNeed ? ' need' : '')}><label htmlFor={'uf_att_' + k.id}>{req ? 'Who can confirm this? (required)' : 'Offer a confirmation to strengthen your request (optional)'}</label>
                <select id={'uf_att_' + k.id} value={form.attesters[k.id] || ''} onChange={e => setIn('attesters', k.id, e.target.value || undefined)}>
                  <option value="">{req ? 'Choose a person...' : 'No one'}</option>
                  {confirmers.map(p => <option key={p.id} value={p.id}>{p.name}, {p.title}</option>)}</select></div>
              <div className="field"><label htmlFor={'uf_ev_' + k.id}>Evidence: a link or reference</label>
                <input type="text" id={'uf_ev_' + k.id} value={form.evidence[k.id] || ''} placeholder="For example: test report TR-1234" onChange={e => setIn('evidence', k.id, e.target.value || undefined)} />
                {(c.evidenceItems || []).filter((e: Dict) => e.controlId === k.id && !e.removed).map((e: Dict) => {
                  const can = d.actions.some(a => a.id === 'remove_evidence' && a.evidenceId === e.id);
                  return <div key={e.id} className="evi">{e.kind === 'link' ? <a href={e.url} target="_blank" rel="noopener noreferrer">{e.name}</a>
                    : <><a href={'/api/files/' + encodeURIComponent(e.fileId)} download={e.name}>{e.name}</a> <span className="muted">({e.size < 1024 ? e.size + ' bytes' : Math.round(e.size / 1024) + ' KB'})</span></>}
                    <div className="muted small">{name(e.by)}, {fdate(e.at)}{e.note ? '. ' + e.note : ''}{can && <> <a href="#" onClick={ev => { ev.preventDefault(); onRemoveEvidence(e.id); }}>Remove</a></>}</div></div>;
                })}
                {canSave && <button type="button" className="btn sm" style={{ marginTop: 6 }} title="Attach a document or a link as evidence" onClick={() => onEvidence(k.id)}>+ Attach a document or link</button>}</div>
            </div>}
          </div>;
        })}</div>
        <div className="reqrow"><button type="button" className="btn primary" title="Ask the people you named to confirm their controls now, before you submit" onClick={onRequest}>Send confirmation requests...</button>
          <span className="small muted">You will see who would be emailed and approve it before anything is sent.</span></div>
        <Nav k="controls" />
      </div>}
    </div>
  );
}

/** What is still missing after a submit was tried, grouped by section, each with a button to that section. Build 27's needBox. */
function NeedBox({ gaps, onTab }: { gaps: Dict; onTab: (k: string) => void }) {
  const { boot } = useApp();
  if (!gaps.count) return <div className="callout ok" style={{ marginTop: 10 }}><b>Everything is answered</b><span>You can submit for triage.</span></div>;
  const COST = ['costUSD', 'ongoingCostUSD', 'budgetSource'];
  const tabOf = (l: string) => { const x = boot.formFields.find(f => f.label === l); return x ? (COST.includes(x.k) ? 'cost' : 'about') : /^At least one KPI/.test(l) ? 'measures' : 'controls'; };
  const g: Record<string, string[]> = { about: [], cost: [], measures: [], risk: [], ready: [], controls: [] };
  gaps.fields.forEach((l: string) => g[tabOf(l)].push(l));
  gaps.questions.forEach((q: Dict) => g.risk.push((boot.rules.questions || []).find((x: Dict) => x.id === q.id)?.short || q.text));
  gaps.readiness.forEach((r: Dict) => g.ready.push(r.text));
  return <div className="callout bad" id="needbox" style={{ marginTop: 10 }}><b>{ALERT} Answer these before submitting ({gaps.count})</b>
    {SECTIONS.filter(([k]) => g[k].length).map(([k]) => <span key={k}><button type="button" className="btn ghost sm" style={{ padding: '0 4px', fontWeight: 700 }} onClick={() => onTab(k)}>{FULL[k]} ({g[k].length}):</button> {g[k].join('; ')}.</span>)}
    <span className="muted small">Unanswered risk questions and readiness checks are highlighted in their sections. Choose "Not known" where it is offered if you truly do not know.</span></div>;
}
