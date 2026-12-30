import React, { useCallback, useEffect, useState } from 'react';
import { shortLabel } from '../../api/Categories';
import { createPortal } from 'react-dom';
import { CloudRain, ExternalLink, FileText, MapPin, Pin, Play, Star } from 'lucide-react';
import { getJSON } from '../../api/LiveData';
import { fmtTime } from '../../api/adapter';
import { CaseFile } from './CaseFile';
import type { IncidentFacts, PlannedWork, Reach } from '../../types/mobility';

export interface PinCard {
  n: number; id: number; category: string; sub_category?: string | null; place: string; lat: number | null; lon: number | null; severity: number; band: string;
  verification: string; reports: number; summary: string | null; n_sources: number;
  sources: { kind: string; name: string; title: string; url: string | null }[];
  rain: { mm_3h: number; mm_6h: number; level: 'rain' | 'light' | 'none'; url?: string } | null;
  road: { road: string; ward: string; zone: string; locality: string; exact: boolean; distance_m: number } | null;
  assessment: { level: number | null; label: string; score: number | null; confidence: number; provisional: boolean } | null;
  confidence: number | null;
  publishers: { name: string; url: string | null }[];
  reach?: Reach;
  work_planned?: PlannedWork[];
  facts: IncidentFacts | null;
  best?: boolean;                // the pin with the most real, different-kind evidence behind it
  strength: number;
  claims: { claim: string; claimed: string; status: 'supported' | 'contradicted' | 'unverified'; confidence: number; note: string;
            supporting: { source: string; name?: string | null; text: string; quote?: string; url?: string | null; time?: string | null }[];
            contradicting: { source: string; name?: string | null; text: string; quote?: string; url?: string | null; time?: string | null }[] }[];
  outside: { source: string; name?: string | null; text: string; url?: string | null; time?: string | null }[];
  all_reports: { kind: string; name: string; title: string; time: string; relation: string; url: string | null; demo: boolean }[];
  timeline: { first_seen: string; last_seen: string; status: string | null; status_note: string | null; cause: string | null; verified_at: string | null };
}

export const BAND_COLOUR: Record<string, string> = { Low: '#0F8F47', Medium: '#C77700', High: '#E0540F', Critical: '#D12B1F' };
const VERIF: Record<string, string> = {
  agency_confirmed: 'Confirmed by an agency', corroborated: 'Backed by other sources', unverified: 'Not yet verified',
  conflicting: 'Sources disagree', pending: 'Not checked yet',
};

/** Loads the pinned incidents and keeps them fresh. Pins are permanent: they are not part of the 3-hour active window. */
export const usePins = () => {
  const [pins, setPins] = useState<PinCard[]>([]);
  const load = useCallback(() => {
    getJSON<{ pins: PinCard[] }>('/api/pins').then((r) => setPins(r.pins)).catch(() => {});
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 60000);
    window.addEventListener('pins-changed', load);
    return () => {
      clearInterval(t);
      window.removeEventListener('pins-changed', load);
    };
  }, [load]);
  return pins;
};

/** Always-visible label cards for the pinned incidents: what, where, which source, rain, road, and how severe. Nothing to click. */
export const ReviewPins: React.FC<{ pins: PinCard[]; onOpen: (p: PinCard) => void }> = ({ pins, onOpen }) => {
  const [open, setOpen] = useState(true);
  const [file, setFile] = useState<PinCard | null>(null);
  if (!pins.length) return null;
  return (
    <div className="absolute top-16 left-3.5 z-[390] w-[310px] max-h-[calc(100%-11rem)] flex flex-col bg-[#FFFFFF]/97 border border-[#DDE2E8] rounded-sm shadow-lg">
      <button onClick={() => setOpen((o) => !o)} className="flex items-center justify-between px-3 py-2 border-b border-[#DDE2E8] text-left">
        <span className="flex items-center gap-1.5 text-xs font-bold text-[#14181F]">
          <Pin className="w-3.5 h-3.5 text-[#C77700]" />
          Review pins ({pins.length})
        </span>
        <span className="text-[11px] text-[#5A6472]">{open ? 'Hide' : 'Show'}</span>
      </button>
      {open && (
        <div className="overflow-y-auto divide-y divide-[#EEF1F4]">
          {pins.map((p) => {
            const col = BAND_COLOUR[p.band] ?? '#14181F';
            // the same source repeated (three railway records, two Reddit posts) becomes one chip with a count
            const chips = [...p.sources.reduce((m, s) => {
              const key = s.kind === 'YouTube' || s.kind === 'News' ? `${s.kind} · ${s.name}` : s.kind;
              const c = m.get(key) ?? { label: key, n: 0, url: null as string | null, title: s.title, video: s.kind === 'YouTube' };
              c.n += 1;
              c.url = c.url ?? s.url;
              m.set(key, c);
              return m;
            }, new Map<string, { label: string; n: number; url: string | null; title: string; video: boolean }>()).values()].slice(0, 4);
            return (
              <article key={p.id} className="px-3 py-2.5 text-xs">
                <button onClick={() => onOpen(p)} className="w-full flex items-center gap-2 text-left">
                  <span className="shrink-0 w-6 h-6 rounded-full flex items-center justify-center text-white font-bold" style={{ background: col }}>{p.n}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-bold text-[#14181F] truncate">
                      {shortLabel(p.sub_category ?? p.category)} · {p.place}
                      {p.best && <span className="ml-1.5 inline-flex items-center gap-0.5 align-middle px-1.5 py-0.5 rounded-sm bg-[#FFC20E] text-[10px] font-bold normal-case"><Star className="w-3 h-3" />Best evidence</span>}
                    </span>
                    <span className="block text-[#5A6472] truncate">{VERIF[p.verification] ?? p.verification} · {p.reports} report{p.reports === 1 ? '' : 's'}</span>
                    <span className="block text-[#5A6472] truncate">First reported {fmtTime(p.timeline.first_seen)}</span>
                  </span>
                  <span className="shrink-0 font-bold" style={{ color: col }}>{p.band} {p.severity}</span>
                </button>

                <div className="mt-1.5 pl-8 flex flex-wrap gap-1">
                  {chips.map((c) => {
                    const body = (
                      <>
                        {c.video && <Play className="w-3 h-3 text-[#D12B1F]" />}
                        {c.label}{c.n > 1 && ` ×${c.n}`}
                        {c.url && <ExternalLink className="w-3 h-3 opacity-60" />}
                      </>
                    );
                    const cls = 'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm bg-[#F3F5F8] text-[#14181F]';
                    return c.url ? (
                      <a key={c.label} href={c.url} target="_blank" rel="noreferrer" title={c.title} className={`${cls} hover:bg-[#E8ECF1]`}>{body}</a>
                    ) : (
                      <span key={c.label} title={c.title} className={cls}>{body}</span>
                    );
                  })}
                </div>

                <div className="mt-1.5 pl-8 flex items-center gap-x-3 gap-y-0.5 flex-wrap text-[#5A6472]" title={p.lat != null && p.lon != null ? `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}` : undefined}>
                  {p.rain && (
                    <span className="inline-flex items-center gap-1.5">
                      <CloudRain className="w-3.5 h-3.5" />
                      <span className="inline-block w-12 h-1.5 bg-[#DDE2E8] rounded-full overflow-hidden">
                        <span className="block h-full bg-[#2B7DE9]" style={{ width: `${Math.min(100, (p.rain.mm_6h / 30) * 100)}%` }} />
                      </span>
                      {p.rain.mm_6h} mm
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5" />
                    {p.road ? `Ward ${p.road.ward}${p.road.exact ? ` · ${p.road.road}` : ''}` : 'Outside GCC map'}
                  </span>
                  <button onClick={() => setFile(p)} className="ml-auto inline-flex items-center gap-1 font-semibold text-[#14181F] underline">
                    <FileText className="w-3.5 h-3.5" />Case file
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
      {file && createPortal(<CaseFile pin={file} onClose={() => setFile(null)} onOpenIncident={() => { onOpen(file); setFile(null); }} />, document.body)}
    </div>
  );
};
