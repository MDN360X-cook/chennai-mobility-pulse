import React, { useState } from 'react';
import { Send, X } from 'lucide-react';
import { isTransit, useCategories } from '../../api/Categories';
import { useTransit } from '../../api/transit';
import { useLive } from '../../api/LiveData';
import { useToast } from '../ui/Toast';

const T = {
  en: {
    title: 'Report a problem', about: 'What is it about?', what: 'What is wrong?', choose: 'Choose…', route: 'Bus route, for example 21G', line: 'Line',
    stop: 'Bus stop or area', station: 'Station (optional)', place: 'Place', minutes: 'Minutes waited (optional)', note: 'Short note (optional)', send: 'Send', sending: 'Sending…',
    needWhat: 'Choose what is wrong.', needWhere: 'Write the bus route or the stop.', needPlace: 'Write the place.', needLine: 'Choose the line.',
    sent: 'Thank you. It is stored as one report until another source says the same.', failed: 'Could not send the report. Is the server running?',
    privacy: 'No name, phone number or address is stored. Please do not write any in the note.', close: 'Close',
  },
  ta: {
    title: 'பிரச்சினையைத் தெரிவிக்கவும்', about: 'எதைப் பற்றியது?', what: 'என்ன பிரச்சினை?', choose: 'தேர்வு செய்யவும்…', route: 'பேருந்து எண், எ.கா. 21G', line: 'வழித்தடம்',
    stop: 'பேருந்து நிறுத்தம் அல்லது பகுதி', station: 'நிலையம் (விருப்பம்)', place: 'இடம்', minutes: 'காத்திருந்த நிமிடங்கள் (விருப்பம்)', note: 'சிறு குறிப்பு (விருப்பம்)', send: 'அனுப்பு', sending: 'அனுப்பப்படுகிறது…',
    needWhat: 'என்ன பிரச்சினை என்று தேர்வு செய்யவும்.', needWhere: 'பேருந்து எண் அல்லது நிறுத்தத்தை எழுதவும்.', needPlace: 'இடத்தை எழுதவும்.', needLine: 'வழித்தடத்தைத் தேர்வு செய்யவும்.',
    sent: 'நன்றி. வேறு ஒரு ஆதாரம் உறுதி செய்யும் வரை இது உறுதி செய்யப்படாததாக இருக்கும்.', failed: 'அனுப்ப முடியவில்லை. சர்வர் இயங்குகிறதா?',
    privacy: 'பெயர், தொலைபேசி எண், முகவரி எதுவும் சேமிக்கப்படாது. குறிப்பில் அவற்றை எழுத வேண்டாம்.', close: 'மூடு',
  },
};

const field = 'w-full min-w-0 px-3 py-2 border border-[#DDE2E8] rounded-sm text-sm bg-[#FFFFFF] text-[#14181F] outline-none focus:border-[#FFC20E]';

/** The form behind "Report a problem". The person picks the category, so nothing has to guess it. */
export const ReportProblem: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const [lang, setLang] = useState<'en' | 'ta'>('en');
  const t = T[lang];
  const { mains } = useCategories();
  const transit = useTransit();
  const live = useLive();
  const toast = useToast();
  const [main, setMain] = useState('mtc_bus');
  const [sub, setSub] = useState('');
  const [route, setRoute] = useState('');
  const [line, setLine] = useState('');
  const [stop, setStop] = useState('');
  const [minutes, setMinutes] = useState('');
  const [note, setNote] = useState('');
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  const rail = main === 'metro' || main === 'suburban';
  const lines = (transit?.lines ?? []).filter((l) => l.main === main);
  const chosen = lines.find((l) => l.id === line);
  const name = (x: { label: string; label_ta: string }) => (lang === 'ta' ? x.label_ta : x.label);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const missing = !sub ? t.needWhat : rail ? (!line ? t.needLine : '') : main === 'mtc_bus' ? (!route.trim() && !stop.trim() ? t.needWhere : '') : !stop.trim() ? t.needPlace : '';
    if (missing) return setMsg({ text: missing, ok: false });
    setBusy(true);
    const r = await fetch('/api/problem', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sub_category: sub, route_no: main === 'mtc_bus' ? route : '', line_id: rail ? line : '', stop, minutes: isTransit(main) && minutes ? Number(minutes) : null, note }),
    }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    setBusy(false);
    if (!r || !r.ok) return setMsg({ text: typeof j.detail === 'string' ? j.detail : t.failed, ok: false });
    setMsg({ text: t.sent, ok: true });
    toast(`${j.label}, ${j.place}`);
    setRoute('');
    setStop('');
    setMinutes('');
    setNote('');
    live.refresh();
  };

  return (
    <form onSubmit={submit} onChange={() => msg && setMsg(null)} lang={lang} className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-[#14181F]">{t.title}</h2>
        <div className="flex items-center gap-1">
          {(['en', 'ta'] as const).map((l) => (
            <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l} className={`px-2 py-0.5 text-xs rounded-sm font-medium ${lang === l ? 'bg-[#FFC20E] text-[#14181F]' : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'}`}>
              {l === 'en' ? 'English' : 'தமிழ்'}
            </button>
          ))}
          <button type="button" onClick={onClose} aria-label={t.close} className="p-1 text-[#5A6472] hover:text-[#14181F]">
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div role="group" aria-label={t.about}>
        <span className="text-xs font-semibold text-[#14181F] block mb-1">{t.about}</span>
        <div className="flex flex-wrap gap-1">
          {mains.filter((m) => !m.hidden && m.subs.some((s) => !s.hidden)).map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={main === m.id}
              onClick={() => {
                setMain(m.id);
                setSub('');
                setLine('');
                setStop('');
                setMsg(null);
              }}
              className={`px-2.5 py-1.5 text-xs rounded-sm font-medium ${main === m.id ? 'bg-[#FFC20E] text-[#14181F]' : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'}`}
            >
              {name(m)}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0">
          <span className="block">{t.what}</span>
          <select value={sub} onChange={(e) => setSub(e.target.value)} className={field}>
            <option value="">{t.choose}</option>
            {mains.find((m) => m.id === main)?.subs.filter((s) => !s.hidden).map((s) => (
              <option key={s.id} value={s.id}>
                {name(s)}
              </option>
            ))}
          </select>
        </label>

        {main === 'mtc_bus' && (
          <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0">
            <span className="block">{t.route}</span>
            <input value={route} onChange={(e) => setRoute(e.target.value)} maxLength={8} className={field} />
          </label>
        )}
        {rail && (
          <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0">
            <span className="block">{t.line}</span>
            <select
              value={line}
              onChange={(e) => {
                setLine(e.target.value);
                setStop('');
              }}
              className={field}
            >
              <option value="">{t.choose}</option>
              {lines.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0">
          <span className="block">{rail ? t.station : main === 'mtc_bus' ? t.stop : t.place}</span>
          {rail ? (
            <select value={stop} onChange={(e) => setStop(e.target.value)} disabled={!chosen} className={`${field} disabled:opacity-50`}>
              <option value="">{t.choose}</option>
              {[...new Map([...(chosen?.stations ?? []), ...(chosen?.branch ?? [])].map((s) => [s.en, s])).values()].map((s) => (
                <option key={s.en} value={s.en}>
                  {lang === 'ta' && s.ta ? s.ta : s.en}
                </option>
              ))}
            </select>
          ) : (
            <>
              <input value={stop} onChange={(e) => setStop(e.target.value)} maxLength={60} list="known-places" className={field} />
              <datalist id="known-places">{(transit?.places ?? []).map((p) => <option key={p} value={p} />)}</datalist>
            </>
          )}
        </label>

        {isTransit(main) && (
          <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0">
            <span className="block">{t.minutes}</span>
            <input type="number" inputMode="numeric" min={0} max={600} value={minutes} onChange={(e) => setMinutes(e.target.value)} className={field} />
          </label>
        )}
        <label className="text-xs font-semibold text-[#14181F] block space-y-1 min-w-0 md:col-span-2">
          <span className="block">{t.note}</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} className={field} />
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button disabled={busy} className="px-3.5 py-2 rounded-sm bg-[#FFC20E] hover:bg-[#E5AC00] text-[#14181F] text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60">
          <Send className="w-3.5 h-3.5" /> {busy ? t.sending : t.send}
        </button>
        <p role="status" className={`text-xs ${msg ? (msg.ok ? 'text-[#0F8F47]' : 'text-[#D12B1F]') : 'text-[#5A6472]'}`}>{msg?.text ?? t.privacy}</p>
      </div>
    </form>
  );
};
