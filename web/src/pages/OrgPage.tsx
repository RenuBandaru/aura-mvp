// Organization (demo admin): business units and their departments with advisors, the expert for each
// consult area, and the people list. Edits stay in a draft until "Save organization". The API checks
// every save (names, advisors, nothing in use removed) and logs what changed in the audit log.

import { Fragment, useEffect, useState } from 'react';
import { get, post, readText, saveText } from '../api';
import { useApp } from '../state';
import type { Dict } from '../types';
import { ALERT, PageHead, useLoad } from '../components/bits';
import { PeoplePage } from './PeoplePage';

interface Person { id: string; name: string; email: string; role: string; title: string }
interface Dept { id?: string; label: string; atLarge?: boolean; advisorId: string; enabled?: boolean }
interface Unit { id?: string; label: string; enabled?: boolean; depts: Dept[] }
interface Org { units: Unit[]; experts: { areaId: string; personId: string; areaLabel?: string }[] }
interface Page { org: Org; rows: Dict[]; people: Person[]; areas: { id: string; label: string; enabled: boolean }[]; gaps: string[] }
interface NewAdvisor { id: string; name: string; email: string; rows: string[] }

const copy = <T,>(x: T): T => JSON.parse(JSON.stringify(x));

export function OrgPage() {
  const { me, toast, reloadBoot } = useApp();
  const { data, error, reload } = useLoad(() => get<Page>('/org'), [me.id]);
  const [org, setOrg] = useState<Org | null>(null);
  const [dirty, setDirty] = useState(false);
  const [notify, setNotify] = useState<{ list: NewAdvisor[]; pick: Record<string, boolean> } | null>(null);
  useEffect(() => { if (data) { setOrg(copy(data.org)); setDirty(false); } }, [data]);
  if (me.role !== 'admin') return <div className="callout warn">Switch "Viewing as" to the Demo admin to manage the organization.</div>;
  if (error) return <div className="callout bad">{error}</div>;
  if (!data || !org) return <p className="muted">Loading...</p>;

  const people = data.people;
  const email = (pid: string) => people.find(p => p.id === pid)?.email || '';
  const usedRow = (id?: string) => !!id && !!data.rows.find(r => r.id === id && r.used);
  const edit = (f: (o: Org) => void) => { const o = copy(org); f(o); setOrg(o); setDirty(true); };
  const afterSave = (newAdvisors: NewAdvisor[], msg: string) => {
    toast(msg); reload(); reloadBoot();
    if (newAdvisors.length) setNotify({ list: newAdvisors, pick: Object.fromEntries(newAdvisors.map(a => [a.id, true])) });
  };
  const save = async () => {
    try {
      const r = await post<{ changes: string[]; newAdvisors: NewAdvisor[] }>('/org/save', { org });
      afterSave(r.newAdvisors, r.changes.length ? 'Organization saved: ' + r.changes.length + ' change' + (r.changes.length === 1 ? '' : 's') + '.' : 'Saved. Nothing changed.');
    } catch (e: any) { toast(e.message, true); }
  };
  const exportOrg = async () => { const r = await get<{ filename: string; json: string }>('/org/export'); saveText(r.filename, r.json, 'application/json'); };
  const importOrg = async (f?: File) => {
    if (!f) return;
    if (dirty && !window.confirm('Your unsaved changes will be lost. Import anyway?')) return;
    try {
      const r = await post<Dict>('/org/import', { json: await readText(f) });
      afterSave(r.newAdvisors, `Imported: ${r.unitsAdded} unit(s) and ${r.deptsAdded} department(s) added, ${r.advisorsChanged} advisor(s) changed, ${r.peopleAdded} people added, ${r.expertsSet} expert(s) set.`);
    } catch (e: any) { toast(e.message, true); }
  };
  const sendNotices = async () => {
    const ids = Object.entries(notify!.pick).filter(([, v]) => v).map(([k]) => k);
    try { const r = await post<{ sent: number }>('/org/notify', { personIds: ids }); toast(r.sent + ' email' + (r.sent === 1 ? '' : 's') + ' sent.'); setNotify(null); }
    catch (e: any) { toast(e.message, true); }
  };
  const advisorSelect = (value: string, onChange: (v: string) => void, label: string, blank: string) => (
    <span className="row" style={{ gap: 6, flexWrap: 'nowrap' }}>
      <select aria-label={label} value={value} onChange={e => onChange(e.target.value)}>
        <option value="">{blank}</option>{people.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <span className="small muted">{email(value)}</span></span>
  );
  const expertOf = (aid: string) => org.experts.find(x => x.areaId === aid)?.personId || '';
  const setExpert = (aid: string, pid: string) => edit(o => { o.experts = o.experts.filter(x => x.areaId !== aid).concat(pid ? [{ areaId: aid, personId: pid }] : []); });
  const orphans = org.experts.filter(x => !data.areas.some(a => a.id === x.areaId));

  return (
    <>
      <PageHead title="Organization" sub="Business units, departments and their adoption advisors, the expert for each consult area, and the people list.">
        {dirty && <span className="chip warn">Unsaved changes</span>}
        <button className="btn primary" onClick={save} disabled={!dirty}>Save organization</button>
        <button className="btn" onClick={() => { setOrg(copy(data.org)); setDirty(false); }} disabled={!dirty}>Discard changes</button>
        <button className="btn" onClick={exportOrg}>Export organization</button>
        <label className="btn">Import organization<input type="file" accept=".json,application/json" hidden onChange={e => { importOrg(e.target.files?.[0]); e.target.value = ''; }} /></label>
      </PageHead>
      <div className="stack">
        {notify && <div className="card"><h2>Email the new advisors?</h2>
          <p className="muted small">These people now advise a business unit or department. AURA can email each one a link and where to find their use cases. Leave out anyone you have already told.</p>
          {notify.list.map(a => <label key={a.id} className="row" style={{ gap: 8 }}><input type="checkbox" checked={!!notify.pick[a.id]} onChange={e => setNotify({ ...notify, pick: { ...notify.pick, [a.id]: e.target.checked } })} />
            <span><b>{a.name}</b> <span className="muted small">{a.email}</span> <span className="small">for {a.rows.join(', ')}</span></span></label>)}
          <div className="row" style={{ marginTop: 8 }}><button className="btn primary" onClick={sendNotices}>Send emails</button><button className="btn ghost" onClick={() => setNotify(null)}>Not now</button></div></div>}
        {data.gaps.length > 0 && <div className="callout warn"><b>{ALERT} Finish setting these up</b>
          <ul style={{ margin: '4px 0 0 18px' }}>{data.gaps.map(g => <li key={g}>{g}</li>)}</ul></div>}

        <div className="card"><div className="row" style={{ justifyContent: 'space-between' }}><h2>Business units and departments</h2>
          <button className="btn sm" onClick={() => edit(o => o.units.push({ label: 'New business unit', enabled: true, depts: [{ label: 'At large', atLarge: true, advisorId: '', enabled: true }] }))}>Add business unit</button></div>
          <p className="muted small" style={{ margin: '6px 0 8px' }}>Each business unit has an At large row for its advisor. Add departments under a unit when they have their own advisor or need to be picked separately. A department with no advisor uses the unit's. Submitters see each row as "Unit - Department", or just the unit for its At large row. Renaming is always allowed. A row used by a case or a person can be turned off but not removed.</p>
          <div className="tablewrap"><table className="rtab orgtab"><thead><tr><th>Business unit or department</th><th>Adoption advisor</th><th>On</th><th></th></tr></thead><tbody>
            {org.units.map((u, ui) => <Fragment key={u.id || 'new' + ui}>
              <tr className={'orgunit' + (u.enabled === false ? ' off' : '')}>
                <td><input type="text" aria-label="Business unit name" value={u.label} onChange={e => edit(o => { o.units[ui].label = e.target.value; })} /></td>
                <td className="small muted">Set on its At large row</td>
                <td><input type="checkbox" aria-label={'Use ' + u.label} checked={u.enabled !== false} onChange={e => edit(o => { o.units[ui].enabled = e.target.checked; })} /></td>
                <td className="row" style={{ gap: 6 }}><button className="btn sm" onClick={() => edit(o => o.units[ui].depts.push({ label: 'New department', advisorId: '', enabled: true }))}>Add department</button>
                  {!u.depts.some(d => usedRow(d.id)) && <button className="btn sm stop" onClick={() => edit(o => { o.units.splice(ui, 1); })}>Remove</button>}</td></tr>
              {u.depts.map((d, di) => <tr key={'d' + ui + '_' + di} className={d.enabled === false || u.enabled === false ? 'off' : ''}>
                <td style={{ paddingLeft: 28 }}><input type="text" aria-label={'Department in ' + u.label} value={d.label} onChange={e => edit(o => { o.units[ui].depts[di].label = e.target.value; })} />
                  {d.atLarge && <span className="small muted"> the whole unit</span>}</td>
                <td>{advisorSelect(d.advisorId, v => edit(o => { o.units[ui].depts[di].advisorId = v; }), 'Advisor for ' + u.label + ' ' + d.label, d.atLarge ? 'Choose...' : "Unit's advisor")}</td>
                <td><input type="checkbox" aria-label={'Use ' + d.label} checked={d.enabled !== false} onChange={e => edit(o => { o.units[ui].depts[di].enabled = e.target.checked; })} /></td>
                <td>{!d.atLarge && !usedRow(d.id) && <button className="btn sm stop" onClick={() => edit(o => { o.units[ui].depts.splice(di, 1); })}>Remove</button>}
                  {usedRow(d.id) && <span className="muted small">In use</span>}</td></tr>)}
            </Fragment>)}
          </tbody></table></div>
          {!org.units.length && <p className="muted">No business units yet. Add one, or import an organization file.</p>}
        </div>

        <div className="card"><h2>Experts by consult area</h2>
          <p className="muted small" style={{ margin: '6px 0 8px' }}>The consult areas come from the rules. Choose who is asked for each.</p>
          <div className="tablewrap"><table className="rtab"><thead><tr><th>Consult area</th><th>Expert</th></tr></thead><tbody>
            {data.areas.map(a => <tr key={a.id} className={a.enabled ? '' : 'off'}><td>{a.label}{!a.enabled && <span className="muted small"> (off in the rules)</span>}</td>
              <td>{advisorSelect(expertOf(a.id), v => setExpert(a.id, v), 'Expert for ' + a.label, 'Choose...')}</td></tr>)}
            {orphans.map(x => <tr key={x.areaId} className="off"><td>{x.areaLabel || x.areaId} <span className="muted small">(not in the current rules: kept for when they are imported)</span></td>
              <td>{people.find(p => p.id === x.personId)?.name} <button className="btn sm ghost" onClick={() => setExpert(x.areaId, '')}>Remove</button></td></tr>)}
          </tbody></table></div>
        </div>
      </div>
      <div style={{ marginTop: 24 }}><PeoplePage /></div>
    </>
  );
}
