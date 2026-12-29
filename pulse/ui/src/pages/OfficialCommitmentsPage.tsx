import React, { useCallback, useEffect, useState } from 'react';
import { shortLabel } from '../api/Categories';
import { ClipboardCheck, ExternalLink, Plus } from 'lucide-react';
import { getJSON, getReviewer } from '../api/LiveData';
import { useDay } from '../api/Day';

interface Commitment {
  id: number;
  title: string;
  place: string;
  department: string;
  deadline: string | null;
  announced_at: string;
  source: string;
  url: string;
  origin: 'news' | 'manual';
  state: 'upcoming' | 'no_deadline' | 'overdue_reported' | 'overdue_quiet';
  state_note: string;
  incident_count: number;
  incidents: { id: number; category: string; sub_category?: string | null; place: string; last_seen: string; severity_band: string; summary: string }[];
}

interface Props {
  onNavigateToIncident?: (incidentId: string) => void;
}

const STATE_STYLE: Record<Commitment['state'], string> = {
  upcoming: 'text-[#0B6B3A] bg-[#E6F4EC]',
  no_deadline: 'text-[#5A6472] bg-[#F3F5F8]',
  overdue_reported: 'text-[#B42318] bg-[#FDECEA]',
  overdue_quiet: 'text-[#C77700] bg-[#FFF4E0]',
};

const fmt = (d: string | null) => (d ? new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : 'None stated');

/** Announced projects and deadlines, compared with what people report nearby. Only an official source can mark one complete; we never do. */
export const OfficialCommitmentsPage: React.FC<Props> = ({ onNavigateToIncident }) => {
  const { query: dayQuery } = useDay();
  const [items, setItems] = useState<Commitment[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [form, setForm] = useState({ title: '', place: '', deadline: '', department: '' });
  const [formError, setFormError] = useState('');
  const [open, setOpen] = useState(false);

  const load = useCallback(() => {
    getJSON<{ commitments: Commitment[] }>(`/api/commitments${dayQuery.replace('&', '?')}`)
      .then((r) => { setItems(r.commitments); setFailed(false); })
      .catch(() => setFailed(true));
  }, [dayQuery]);
  useEffect(load, [load]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');
    const r = await fetch('/api/commitments', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...form, actor: getReviewer() }),
    });
    if (!r.ok) { setFormError((await r.json().catch(() => ({}))).detail ?? 'Could not save.'); return; }
    setForm({ title: '', place: '', deadline: '', department: '' });
    setOpen(false);
    load();
  };

  const input = 'w-full border border-[#DDE2E8] rounded-sm px-2 py-1.5 text-sm bg-white';
  const overdue = items?.filter((c) => c.state === 'overdue_reported').length ?? 0;

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1100px] mx-auto w-full">
      <div className="pb-3 border-b border-[#DDE2E8] flex flex-wrap sm:flex-nowrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Official Commitments</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">
            Promises found in news and notices, or added by hand, checked against what people report nearby.
            {items && ` ${items.length} tracked${overdue ? `, ${overdue} past deadline with the problem still reported` : ''}.`}
          </p>
        </div>
        <button onClick={() => setOpen((o) => !o)} className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 text-sm font-semibold bg-[#14181F] text-white rounded-sm">
          <Plus className="w-4 h-4" /> Add commitment
        </button>
      </div>

      {open && (
        <form onSubmit={submit} className="p-4 bg-white border border-[#DDE2E8] rounded-sm grid md:grid-cols-2 gap-3">
          <label className="md:col-span-2 text-xs font-semibold text-[#14181F]">What was promised
            <input required className={input} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="Pothole repair on Velachery Main Road" />
          </label>
          <label className="text-xs font-semibold text-[#14181F]">Place
            <input required className={input} value={form.place} onChange={(e) => setForm({ ...form, place: e.target.value })} placeholder="Velachery" />
          </label>
          <label className="text-xs font-semibold text-[#14181F]">Deadline
            <input type="date" className={input} value={form.deadline} onChange={(e) => setForm({ ...form, deadline: e.target.value })} />
          </label>
          <label className="md:col-span-2 text-xs font-semibold text-[#14181F]">Department (optional)
            <input className={input} value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} placeholder="Greater Chennai Corporation" />
          </label>
          {formError && <p role="alert" className="md:col-span-2 text-sm text-[#B42318]">{formError}</p>}
          <div className="md:col-span-2"><button className="px-3 py-1.5 text-sm font-semibold bg-[#14181F] text-white rounded-sm">Save</button></div>
        </form>
      )}

      {failed && <p role="alert" className="text-sm text-[#B42318]">Could not load commitments. Is the server running?</p>}
      {!items && !failed && <p className="text-sm text-[#5A6472]">Loading…</p>}
      {items?.length === 0 && (
        <div className="p-6 bg-white border border-[#DDE2E8] rounded-sm text-sm text-[#5A6472] flex items-center gap-2">
          <ClipboardCheck className="w-5 h-5 text-[#C77700]" />
          No promises found in recent news yet. Add one with the button above.
        </div>
      )}

      <div className="space-y-3">
        {items?.map((c) => (
          <article key={c.id} className="p-4 bg-white border border-[#DDE2E8] rounded-sm space-y-2">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-[#14181F] leading-snug">{c.title}</h2>
              <span className={`shrink-0 text-[11px] font-semibold px-2 py-0.5 rounded-sm ${STATE_STYLE[c.state]}`}>{c.state_note}</span>
            </div>
            <p className="text-xs text-[#5A6472]">
              {c.place} · {c.department} · Deadline {fmt(c.deadline)} ·{' '}
              {c.origin === 'news' ? 'From news' : c.source}
              {c.origin === 'news' && <> ({c.source}){' '}
                {c.url?.startsWith('http') && <a href={c.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 underline">Open <ExternalLink className="w-3 h-3" /></a>}</>}
            </p>
            <p className="text-xs text-[#14181F]">
              {c.incident_count
                ? `${c.incident_count} incident${c.incident_count === 1 ? '' : 's'} reported near ${c.place} recently:`
                : `Nothing reported near ${c.place} recently.`}
            </p>
            {c.incidents.length > 0 && (
              <ul className="flex flex-wrap gap-2">
                {c.incidents.map((i) => (
                  <li key={i.id}>
                    <button onClick={() => onNavigateToIncident?.(String(i.id))} className="text-xs px-2 py-1 border border-[#DDE2E8] rounded-sm hover:bg-[#F3F5F8]">
                      #{i.id} {shortLabel(i.sub_category ?? i.category)} · {i.severity_band}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </article>
        ))}
      </div>
      <p className="text-xs text-[#5A6472]">
        A deadline passing is not proof the work failed, and reports stopping is not proof it is done. A commitment is only marked complete when an official source says so, and none is connected yet.
      </p>
    </div>
  );
};
