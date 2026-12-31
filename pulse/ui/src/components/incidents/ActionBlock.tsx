import React, { useCallback, useEffect, useState } from 'react';
import type { Incident } from '../../types/mobility';
import { getJSON, getReviewer, postChange } from '../../api/LiveData';
import { fmtTime } from '../../api/adapter';
import { useToast } from '../ui/Toast';

type Field = 'priority' | 'category' | 'place' | 'description' | 'agency' | 'term' | 'nature' | 'spot';
interface Full {
  steps: { step: string; now: boolean; at: string | null; actor: string | null; note: string | null }[];
  history: { field: Field; label: string; original: string | null; value: string | null; actor: string; at: string; reason: string | null }[];
  options: { agencies: string[]; levels: string[]; terms: Record<string, string>; natures: Record<string, string>; categories: { id: string; label: string }[]; places: string[] };
  proof: { id: number; file: string | null; note: string | null; lat: number | null; lon: number | null; point_from: string | null; actor: string; at: string }[];
}

const box = 'w-full px-2.5 py-1.5 border border-[#DDE2E8] rounded-sm text-sm bg-[#FFFFFF] outline-none focus:border-[#FFC20E]';
const yellow = 'px-3 py-1.5 rounded-sm text-xs font-semibold bg-[#FFC20E] text-[#14181F] hover:opacity-90 disabled:opacity-50';
const plain = 'px-2.5 py-1 rounded-sm text-xs font-semibold border border-[#DDE2E8] text-[#14181F] hover:bg-[#F3F5F8] disabled:opacity-50';

const asBase64 = (f: File) =>
  new Promise<string>((ok, bad) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => bad(r.error);
    r.readAsDataURL(f);
  });

/** What the official decides: who should act, quick or long-term, the corrections, how far the work is, and proof from a site visit. */
export const ActionBlock: React.FC<{ incident: Incident; onChanged?: () => void }> = ({ incident, onChanged }) => {
  const id = incident.rawId;
  const toast = useToast();
  const [data, setData] = useState<Full | null>(null);
  const [editing, setEditing] = useState<Field | null>(null);
  const [value, setValue] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [proofOpen, setProofOpen] = useState(false);
  const [note, setNote] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [lat, setLat] = useState('');
  const [lon, setLon] = useState('');

  const load = useCallback(() => getJSON<Full>(`/api/incidents/${id}/action`).then(setData).catch(() => setData(null)), [id]);
  useEffect(() => {
    setData(null); setEditing(null); setProofOpen(false); setNote(''); setFiles([]); setLat(''); setLon('');
    load();
  }, [load]);

  const a = incident.action;
  if (!data || !a) return null;

  const send = async (path: string, body: object, done: string) => {
    if (!getReviewer().trim()) {
      toast('Write your name at the bottom of this panel first.', 'error');
      return false;
    }
    setBusy(true);
    try {
      const r = await postChange(`/api/incidents/${id}/${path}`, { ...body, actor: getReviewer() });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) {
        toast(typeof j.detail === 'string' ? j.detail : 'That could not be saved.', 'error');
        return false;
      }
      setData(j);
      toast(done);
      onChanged?.();
      return true;
    } catch {
      toast('The server did not answer. Nothing was saved.', 'error');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const open = (f: Field, now: string) => { setEditing(f); setValue(now); setReason(''); };
  const save = async () => {
    if (editing && (await send('change', { field: editing, value, reason }, 'Saved. A later fetch will not change it.'))) setEditing(null);
  };
  const takeBack = async (f: Field) => {
    const why = window.prompt('Take this change back? Say why, in a few words.');
    if (why?.trim()) await send('change', { field: f, value: '', reason: why }, 'Taken back.');
  };
  const step = async (s: string) => {
    if (s === 'Closed' && !window.confirm('Close this incident? It will be marked as resolved.')) return;
    await send('step', { step: s }, `Marked "${s}".`);
  };
  const addProof = async () => {
    const photos = await Promise.all(files.map(asBase64));
    const point = lat.trim() && lon.trim() ? { lat: Number(lat), lon: Number(lon) } : {};
    if (await send('proof', { note, photos, ...point }, 'Proof added.')) { setProofOpen(false); setNote(''); setFiles([]); setLat(''); setLon(''); }
  };
  const here = () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => { setLat(p.coords.latitude.toFixed(6)); setLon(p.coords.longitude.toFixed(6)); },
      () => toast('This device did not give its position. Type the two numbers instead.', 'error'),
      { enableHighAccuracy: true, timeout: 15000 },
    );

  const o = data.options;
  const lists: Partial<Record<Field, { id: string; label: string }[]>> = {
    priority: o.levels.map((x) => ({ id: x, label: x })),
    category: o.categories,
    place: o.places.map((x) => ({ id: x, label: x })),
    agency: o.agencies.map((x) => ({ id: x, label: x })),
    term: Object.entries(o.terms).map(([k, v]) => ({ id: k, label: v })),
    nature: Object.entries(o.natures).map(([k, v]) => ({ id: k, label: v })),
  };
  const level = incident.severity[0] + incident.severity.slice(1).toLowerCase();
  const rows: { f: Field; name: string; now: string; id: string; hint?: string }[] = [
    { f: 'agency', name: 'Send to', now: [a.agency, a.agency_note].filter(Boolean).join(', '), id: o.agencies.includes(a.agency) ? a.agency : '', hint: a.agency_set ? `Suggested: ${a.agency_suggested}` : `Suggested. ${a.agency_why}.` },
    { f: 'term', name: 'Kind of work', now: o.terms[a.term], id: a.term, hint: a.term_set ? undefined : `Suggested: ${a.term_why}.` },
    { f: 'nature', name: 'Planned or not', now: o.natures[incident.notice?.nature ?? 'problem'], id: incident.notice?.nature ?? 'problem', hint: incident.notice ? `${incident.notice.why}.` : undefined },
    { f: 'priority', name: 'Priority', now: level, id: level },
    { f: 'category', name: 'Category', now: incident.category, id: incident.subCategory ?? '' },
    { f: 'place', name: 'Place', now: incident.location, id: o.places.includes(incident.location) ? incident.location : '' },
    { f: 'description', name: 'Description', now: '', id: incident.facts?.en ?? incident.aiInterpretation.extractedComplaint },
    ...(a.changes.spot ? [{ f: 'spot' as Field, name: 'Exact spot', now: a.changes.spot.value ?? '', id: '' }] : []),
  ];

  return (
    <section aria-label="Action" className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-3 text-sm">
      <span className="text-sm font-bold text-[#14181F]">Action</span>

      <ol className="grid grid-cols-2 sm:grid-cols-5 gap-2" aria-label="How far the work is">
        {data.steps.map((s) => (
          <li key={s.step} className={`p-2 border rounded-sm min-w-0 ${s.now ? 'border-[#FFC20E] bg-[#FFC20E]/10' : 'border-[#DDE2E8]'}`} aria-current={s.now ? 'step' : undefined}>
            <span className={`text-xs block ${s.at ? 'font-bold text-[#14181F]' : 'text-[#5A6472]'}`}>{s.step}</span>
            {s.at ? (
              <span className="text-[11px] text-[#5A6472] block break-words" title={s.note ?? undefined}>{fmtTime(s.at)}{s.actor ? `, ${s.actor}` : ''}</span>
            ) : s.step === 'New' ? null : (
              <button disabled={busy} onClick={() => step(s.step)} aria-label={`Mark ${s.step}`} className="text-[11px] underline text-[#14181F] disabled:opacity-50">Mark</button>
            )}
          </li>
        ))}
      </ol>

      <dl className="divide-y divide-[#EEF1F4]">
        {rows.map((r) => {
          const c = a.changes[r.f];
          return (
            <div key={r.f} className="py-2">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <dt className="inline font-bold text-[#14181F]">{r.name}{r.now && ': '}</dt>
                  <dd className="inline text-[#14181F] break-words">{r.now}</dd>
                  {r.hint && <span className="block text-xs text-[#5A6472]">{r.hint}</span>}
                  {c && (
                    <span className="block text-xs text-[#5A6472] break-words">
                      Changed by {c.actor}, {fmtTime(c.at)}{c.reason && `: ${c.reason}`}. Was: {c.original || 'not known'}
                    </span>
                  )}
                </div>
                <div className="flex gap-1.5 shrink-0">
                  {c && <button disabled={busy} onClick={() => takeBack(r.f)} className={plain}>Take back</button>}
                  {r.f !== 'spot' && editing !== r.f && <button disabled={busy} onClick={() => open(r.f, r.id)} aria-label={`Change ${r.name}`} className={plain}>Change</button>}
                </div>
              </div>
              {editing === r.f && (
                <div className="mt-2 p-3 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-2">
                  {r.f === 'description' ? (
                    <textarea aria-label="New description" rows={4} maxLength={1000} value={value} onChange={(e) => setValue(e.target.value)} className={box} />
                  ) : (
                    <select aria-label={`New ${r.name}`} value={value} onChange={(e) => setValue(e.target.value)} className={box}>
                      <option value="">Choose…</option>
                      {lists[r.f]?.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
                    </select>
                  )}
                  <input aria-label="Reason" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="Why? (required, kept with the change)" className={box} />
                  <div className="flex gap-2">
                    <button disabled={busy || !value.trim() || !reason.trim()} onClick={save} className={yellow}>Save</button>
                    <button disabled={busy} onClick={() => setEditing(null)} className={plain}>Cancel</button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </dl>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-3">
          <span className="font-bold text-[#14181F]">Proof from a site visit</span>
          {!proofOpen && <button onClick={() => setProofOpen(true)} className={plain}>Add proof</button>}
        </div>
        {data.proof.length === 0 && !proofOpen && <p className="text-xs text-[#5A6472]">None yet.</p>}
        {data.proof.map((x) => (
          <div key={x.id} className="text-xs text-[#5A6472] space-y-1">
            {x.file && <a href={`/api/proof/${x.file}`} target="_blank" rel="noreferrer"><img src={`/api/proof/${x.file}`} alt={`Site visit, ${fmtTime(x.at)}`} loading="lazy" className="max-h-48 rounded-sm border border-[#DDE2E8] object-contain" /></a>}
            {x.note && <p className="text-sm text-[#14181F] break-words">{x.note}</p>}
            <p>{x.actor}, {fmtTime(x.at)}{x.lat != null && ` · Point ${x.lat}, ${x.lon} (${x.point_from === 'photo' ? 'from the photo' : 'entered'})`}</p>
          </div>
        ))}
        {proofOpen && (
          <div className="p-3 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-2">
            <input type="file" aria-label="Photos" accept="image/jpeg,image/png,image/webp" multiple onChange={(e) => setFiles([...(e.target.files ?? [])].slice(0, 5))} className="block w-full text-xs" />
            <textarea aria-label="Note" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What did you see?" className={box} />
            <div className="flex flex-wrap gap-2">
              <input aria-label="Latitude" inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} placeholder="Latitude, 13.0067" className={`${box} flex-1 min-w-[8rem]`} />
              <input aria-label="Longitude" inputMode="decimal" value={lon} onChange={(e) => setLon(e.target.value)} placeholder="Longitude, 80.2570" className={`${box} flex-1 min-w-[8rem]`} />
              <button onClick={here} className={plain}>Use my position</button>
            </div>
            <p className="text-xs text-[#5A6472]">Up to 5 photos. If you give no point, the one stored in the photo is used. It replaces the estimated place on the map. Everything else hidden in the photo is removed, and photos stay on this computer.</p>
            <div className="flex gap-2">
              <button disabled={busy || (!files.length && !note.trim() && !lat.trim())} onClick={addProof} className={yellow}>Save proof</button>
              <button disabled={busy} onClick={() => setProofOpen(false)} className={plain}>Cancel</button>
            </div>
          </div>
        )}
      </div>

      {data.history.length > 0 && (
        <details className="text-xs text-[#5A6472]">
          <summary className="cursor-pointer underline">All changes ({data.history.length})</summary>
          <ul className="mt-1 space-y-1">
            {data.history.map((h, i) => (
              <li key={i} className="break-words">{fmtTime(h.at)}, {h.actor}: {h.label}, {h.value === null ? `"${h.original}" taken back` : `"${h.original || 'not known'}" → "${h.value}"`}{h.reason && ` (${h.reason})`}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
};
