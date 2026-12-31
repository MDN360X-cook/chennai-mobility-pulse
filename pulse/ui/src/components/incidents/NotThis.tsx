import React, { useEffect, useState } from 'react';
import type { EvidenceRecord, Incident } from '../../types/mobility';
import { getJSON, getReviewer, postChange } from '../../api/LiveData';
import { fmtTime } from '../../api/adapter';
import { useToast } from '../ui/Toast';

type Mode = 'separate' | 'move' | 'not_mobility';
interface Near { id: number; label: string; km: number | null }

const box = 'w-full px-2.5 py-1.5 border border-[#EBEBF0] rounded-sm text-sm bg-[#FFFFFF] outline-none focus:border-[color:var(--brand-ink)]';
const plain = 'px-2.5 py-1 rounded-sm text-xs font-semibold border border-[#EBEBF0] text-[#14181F] hover:bg-[#F5F5F7] disabled:opacity-50';

/** Sends one reviewer decision about a report. It needs a name, like Confirm and Reject. */
function useSend(onChanged?: () => void) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const send = async (url: string, body: object, done: (j: { went_to?: number | null }) => string) => {
    if (!getReviewer().trim()) {
      toast('Write your name at the bottom of this panel first.', 'error');
      return false;
    }
    setBusy(true);
    try {
      const r = await postChange(url, { ...body, actor: getReviewer() });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) {
        toast(typeof j.detail === 'string' ? j.detail : 'That could not be saved.', 'error');
        return false;
      }
      toast(done(j));
      onChanged?.();
      return true;
    } catch {
      toast('The server did not answer. Nothing was saved.', 'error');
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, send };
}

/** "Not this incident", on one report of the Evidence tab. */
export const NotThisIncident: React.FC<{ incident: Incident; report: EvidenceRecord; onFollow?: (id: string) => void }> = ({ incident, report, onFollow }) => {
  const { busy, send } = useSend();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>('separate');
  const [near, setNear] = useState<Near[]>([]);
  const [to, setTo] = useState('');
  const [reason, setReason] = useState('');
  useEffect(() => {
    if (open) getJSON<{ nearby: Near[] }>(`/api/incidents/${incident.rawId}/nearby`).then((j) => setNear(j.nearby)).catch(() => setNear([]));
  }, [open, incident.rawId]);
  if (!report.source || !report.sourceId) return null;
  if (incident.relatedReportCount < 2) return <span className="mr-auto text-[#5A6472]">The only report. If it is wrong, use Reject below.</span>;
  if (!open) return <button onClick={() => setOpen(true)} className={`${plain} mr-auto`}>Not this incident</button>;

  const save = async () => {
    const ok = await send(`/api/incidents/${incident.rawId}/take-out`, { source: report.source, source_id: report.sourceId, mode, to: mode === 'move' ? Number(to) || null : null, reason }, (j) =>
      mode === 'separate' ? `Taken out. It is now incident #${j.went_to}.` : mode === 'move' ? `Moved to #${j.went_to}.` : 'Taken out and set aside.');
    if (ok) {
      setOpen(false);
      onFollow?.(String(incident.rawId));
    }
  };
  const choice = (m: Mode, label: string) => (
    <label className="flex items-center gap-2 text-sm text-[#14181F] cursor-pointer">
      <input type="radio" name={`not-${report.id}`} checked={mode === m} onChange={() => setMode(m)} />
      {label}
    </label>
  );
  return (
    <div className="w-full p-3 bg-[#F5F5F7] border border-[#EBEBF0] rounded-sm space-y-2 text-left">
      <p className="text-sm font-bold text-[#14181F]">This report is about something else. What should happen to it?</p>
      {choice('separate', 'Make it a separate incident')}
      {choice('move', 'Move it to another incident')}
      {mode === 'move' && (
        <div className="flex flex-wrap gap-2 pl-6">
          <select aria-label="Incidents nearby on the same dates" value={near.some((n) => String(n.id) === to) ? to : ''} onChange={(e) => setTo(e.target.value)} className={`${box} flex-1 min-w-[12rem]`}>
            <option value="">Nearby on the same dates…</option>
            {near.map((n) => <option key={n.id} value={n.id}>#{n.id} {n.label}{n.km != null && `, ${n.km} km`}</option>)}
          </select>
          <input aria-label="Incident number" inputMode="numeric" value={to} onChange={(e) => setTo(e.target.value.replace(/\D/g, ''))} placeholder="or its number" className={`${box} !w-32`} />
        </div>
      )}
      {choice('not_mobility', 'Not a mobility problem (set aside)')}
      <input aria-label="Reason" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="Why? (optional)" className={box} />
      <div className="flex gap-2">
        <button disabled={busy || (mode === 'move' && !to)} onClick={save} className="px-3 py-1.5 rounded-sm text-xs font-semibold bg-[#14181F] text-white hover:opacity-90 disabled:opacity-50">Take it out</button>
        <button disabled={busy} onClick={() => setOpen(false)} className={plain}>Cancel</button>
      </div>
    </div>
  );
};

/** Reports that were taken out of this incident or came to it, with Undo. */
export const TakenOut: React.FC<{ incident: Incident; onFollow?: (id: string) => void }> = ({ incident, onFollow }) => {
  const { busy, send } = useSend();
  const list = incident.takenOut.filter((t) => !t.undone_at);
  if (!list.length) return null;
  const id = Number(incident.rawId);
  const undo = async (t: { id: number; was_in: number }) => {
    if (window.confirm('Put this report back where it was?') && (await send(`/api/taken-out/${t.id}/undo`, {}, () => 'Put back.'))) onFollow?.(String(t.was_in));
  };
  const link = (to: number) => <button onClick={() => onFollow?.(String(to))} className="underline text-[#14181F]">#{to}</button>;
  return (
    <section aria-label="Reports taken out" className="p-4 bg-[#F5F5F7] border border-[#EBEBF0] rounded-sm space-y-2 text-sm">
      <span className="font-bold text-[#14181F]">Reports moved by a reviewer</span>
      {list.map((t) => (
        <div key={t.id} className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[#14181F] break-words">“{t.text}”</p>
            <p className="text-xs text-[#5A6472]">
              {t.was_in === id ? (t.went_to ? <>Taken out, now {link(t.went_to)}</> : 'Taken out and set aside') : <>Came from {link(t.was_in)}</>}
              {`, ${t.actor}, ${fmtTime(t.at)}`}{t.reason && `: ${t.reason}`}
            </p>
          </div>
          <button disabled={busy} onClick={() => undo(t)} className={`${plain} shrink-0`}>Undo</button>
        </div>
      ))}
    </section>
  );
};

/** "Doesn't support this", on one outside item of the Verification tab. */
export const NotSupport: React.FC<{ incident: Incident; url?: string | null; name: string; onChanged?: () => void }> = ({ incident, url, name, onChanged }) => {
  const { busy, send } = useSend(onChanged);
  if (!url || incident.evidence.some((e) => e.sourceUrl === url)) return null;
  return (
    <button disabled={busy} className="mt-1 text-[11px] underline text-[#5A6472] hover:text-[#14181F] disabled:opacity-50"
      onClick={() => window.confirm(`"${name}" does not support this incident? It will not be used for it again.`) && send(`/api/incidents/${incident.rawId}/not-support`, { url }, () => 'Not used any more. The level was worked out again.')}>
      Doesn’t support this
    </button>
  );
};
