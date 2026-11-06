import React, { useCallback, useEffect, useState } from 'react';
import { CloudRain, ExternalLink, MapPin, Pin, Play, Route } from 'lucide-react';
import { getJSON } from '../../api/LiveData';

export interface PinCard {
  n: number; id: number; category: string; place: string; lat: number; lon: number; severity: number; band: string;
  verification: string; reports: number; summary: string | null; n_sources: number;
  sources: { kind: string; name: string; title: string; url: string | null }[];
  rain: { mm_3h: number; mm_6h: number; level: 'rain' | 'light' | 'none' } | null;
  road: { road: string; ward: string; zone: string; locality: string; exact: boolean; distance_m: number } | null;
  assessment: { level: number | null; label: string; score: number | null; confidence: number; provisional: boolean } | null;
}

export const BAND_COLOUR: Record<string, string> = { Low: '#0F8F47', Medium: '#C77700', High: '#E0540F', Critical: '#D12B1F' };
const VERIF: Record<string, string> = {
  agency_confirmed: 'Confirmed by an agency', corroborated: 'Backed by other sources', unverified: 'Not yet verified',
  conflicting: 'Sources disagree', pending: 'Pending',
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
  if (!pins.length) return null;
  return (
    <div className="absolute top-16 left-3.5 z-[390] w-[330px] max-h-[calc(100%-11rem)] flex flex-col bg-[#FFFFFF]/97 border border-[#DDE2E8] rounded-sm shadow-lg">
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
            return (
              <article key={p.id} className="p-3 space-y-2 text-xs">
                <button onClick={() => onOpen(p)} className="w-full flex items-start gap-2 text-left">
                  <span className="shrink-0 w-6 h-6 rounded-full flex items-center justify-center text-white font-bold" style={{ background: col }}>{p.n}</span>
                  <span className="min-w-0">
                    <span className="block font-bold text-[#14181F] capitalize">{p.category.replace(/_/g, ' ')} · {p.place}</span>
                    <span className="block text-[#5A6472]">
                      <strong style={{ color: col }}>{p.band} {p.severity}</strong> · #{p.id} · {VERIF[p.verification] ?? p.verification} · {p.reports} report{p.reports === 1 ? '' : 's'}
                    </span>
                  </span>
                </button>
                {p.summary && <p className="text-[#14181F] leading-snug">{p.summary}</p>}

                <div>
                  <span className="font-semibold text-[#14181F]">Sources ({p.n_sources})</span>
                  <ul className="mt-1 space-y-1">
                    {p.sources.map((s, i) => (
                      <li key={i} className="flex gap-1.5">
                        {s.kind === 'YouTube' ? <Play className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#D12B1F]" /> : <span className="w-1.5 h-1.5 shrink-0 mt-1.5 rounded-full bg-[#5A6472]" />}
                        <span className="min-w-0">
                          <strong>{s.kind}</strong> · {s.name}
                          <span className="block text-[#5A6472] truncate" title={s.title}>{s.title}</span>
                          {s.url && (
                            <a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 underline text-[#14181F]">
                              Open <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div className="p-2 bg-[#F3F5F8] rounded-sm">
                    <span className="flex items-center gap-1 font-semibold text-[#14181F]"><CloudRain className="w-3.5 h-3.5" />Rain meter</span>
                    {p.rain ? (
                      <>
                        <div className="mt-1 h-1.5 bg-[#DDE2E8] rounded-full overflow-hidden">
                          <div className="h-full bg-[#2B7DE9]" style={{ width: `${Math.min(100, (p.rain.mm_6h / 30) * 100)}%` }} />
                        </div>
                        <span className="text-[#5A6472]">{p.rain.mm_6h} mm in 6 h · {p.rain.level === 'none' ? 'dry' : p.rain.level === 'light' ? 'light rain' : 'rain'}</span>
                      </>
                    ) : <span className="text-[#5A6472] block">Not available</span>}
                  </div>
                  <div className="p-2 bg-[#F3F5F8] rounded-sm">
                    <span className="flex items-center gap-1 font-semibold text-[#14181F]"><Route className="w-3.5 h-3.5" />GPS and road</span>
                    {p.road ? (
                      <span className="text-[#5A6472] block">Ward {p.road.ward}, Zone {p.road.zone}{p.road.exact && <> · {p.road.road}</>}</span>
                    ) : <span className="text-[#5A6472] block">Outside the Greater Chennai road map</span>}
                    <span className="text-[#5A6472] flex items-center gap-1"><MapPin className="w-3 h-3" />{p.lat.toFixed(4)}, {p.lon.toFixed(4)}</span>
                  </div>
                </div>

                {p.assessment && p.assessment.level && (
                  <p className="text-[#5A6472]">
                    Assessment: <strong className="text-[#14181F]">Level {p.assessment.level} {p.assessment.label}</strong> · score {p.assessment.score} · confidence {p.assessment.confidence}
                    {p.assessment.provisional && ' · provisional'}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
