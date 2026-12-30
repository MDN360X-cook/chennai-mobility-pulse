import React, { useCallback, useEffect, useRef, useState } from 'react';
import { DownloadCloud } from 'lucide-react';
import { useToast } from '../ui/Toast';
import { useDay } from '../../api/Day';

interface SyncState {
  state: 'idle' | 'running' | 'reading' | 'done';
  kind: 'sync' | 'daily' | null;
  sources: { name: string; state: string }[];
  new_posts: number;
  waiting: number;
  message: string;
  available_at: string | null;
  left_today: number;
  needs_key: boolean;
  detail?: string;
}
const at = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' });
const WORD: Record<string, string> = { waiting: 'waiting', reading: 'reading…', ok: 'read', partly: 'partly read', failed: 'failed' };

/** Fetches new data from the sources (the button beside it only reloads this page). Shows each source as it is read, then the real result. */
export const SyncButton: React.FC<{ onDone: () => void }> = ({ onDone }) => {
  const toast = useToast();
  const { today, setDate } = useDay();
  const [s, setS] = useState<SyncState | null>(null);
  const [open, setOpen] = useState(false);
  const mine = useRef(false);
  const done = useRef(onDone);
  done.current = onDone;

  const look = useCallback(async () => {
    try {
      const r = await fetch('/api/sync');
      if (r.ok) setS(await r.json());
    } catch { /* the page already says when the server cannot be reached */ }
  }, []);
  useEffect(() => { look(); }, [look]);

  const busy = s?.state === 'running' || s?.state === 'reading';
  useEffect(() => {
    if (busy) {
      const t = setInterval(look, 2000);
      return () => clearInterval(t);
    }
  }, [busy, look]);

  // the page updates when the sources have been read, and again when the posts have
  const prev = useRef<string | undefined>(undefined);
  useEffect(() => {
    const was = prev.current;
    prev.current = s?.state;
    if (!s || !was || was === s.state) return;
    if (s.state === 'done' || (was === 'running' && s.state === 'reading')) done.current();
    if (s.state === 'done' && mine.current) {
      mine.current = false;
      toast(`Sync finished: ${s.message}.`);
    }
  }, [s, toast]);

  const start = async () => {
    setOpen(true);
    if (busy) return;
    let key = sessionStorage.getItem('cmp_sync_key') ?? '';
    if (s?.needs_key && !key) key = window.prompt('This server asks for a sync key.') ?? '';
    try {
      const r = await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key }) });
      const j = await r.json();
      if (r.status === 403) {
        sessionStorage.removeItem('cmp_sync_key');
        toast(j.detail, 'error');
        return;
      }
      if (key) sessionStorage.setItem('cmp_sync_key', key);
      setS(j);
      if (r.ok) {
        mine.current = true;
        setDate(today);                    // what it brings belongs to today's partial report
      }
    } catch {
      toast('Cannot reach the server.', 'error');
    }
  };

  const read = s?.sources.filter((x) => !['waiting', 'reading'].includes(x.state)).length ?? 0;
  return (
    <div className="relative">
      <button
        onClick={start}
        aria-busy={busy}
        title="Fetch what was posted since 6 AM today. It goes into today's report, which is final tomorrow at 9 AM"
        className="px-2.5 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-[#14181F] text-xs font-medium transition-colors flex items-center gap-1.5"
      >
        <DownloadCloud className={`w-3.5 h-3.5 text-[#5A6472] ${busy ? 'animate-pulse' : ''}`} />
        {s?.state === 'running' ? `Syncing ${read}/${s.sources.length}` : s?.state === 'reading' ? 'Reading posts' : 'Sync now'}
      </button>
      {open && s && (
        <div role="status" className="absolute right-0 mt-2 w-72 max-w-[calc(100vw-1.5rem)] bg-[#FFFFFF] border border-[#DDE2E8] shadow-lg p-3 z-50 text-xs space-y-1.5">
          <div className="flex items-center justify-between font-semibold text-[#14181F]">
            <span>{busy ? (s.kind === 'daily' ? 'Daily fetch is running' : 'Fetching from the sources') : s.detail ? 'Not started' : 'Last fetch'}</span>
            <button onClick={() => setOpen(false)} className="underline font-medium">Close</button>
          </div>
          {s.detail && !busy && <p className="text-[#C77700]">{s.detail}</p>}
          {(busy || !s.detail) && s.sources.map((x) => (
            <div key={x.name} className="flex justify-between gap-3">
              <span className="text-[#14181F]">{x.name}</span>
              <span className={x.state === 'failed' ? 'text-[#D12B1F]' : 'text-[#5A6472]'}>{WORD[x.state] ?? x.state}</span>
            </div>
          ))}
          {s.state === 'reading' && <p className="text-[#5A6472]">{s.new_posts} new post{s.new_posts === 1 ? '' : 's'}, {s.waiting} still to be read.</p>}
          {s.state === 'done' && !s.detail && <p className="font-semibold text-[#14181F]">{s.message}.</p>}
          {!busy && s.available_at && !s.detail && <p className="text-[#5A6472]">Next sync possible at {at(s.available_at)}.</p>}
        </div>
      )}
    </div>
  );
};
