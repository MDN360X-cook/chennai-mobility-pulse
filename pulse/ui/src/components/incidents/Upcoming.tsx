import React from 'react';
import { PlannedEvent, useLive } from '../../api/LiveData';
import { dmy, useDay } from '../../api/Day';
import { pairLabel, useCategories } from '../../api/Categories';
import { fmtTime } from '../../api/adapter';
import { NoticeDetails } from './OfficialNotices';

const weekday = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString('en-IN', { weekday: 'short', timeZone: 'UTC' });
const when = (e: PlannedEvent) =>
  e.end_date === e.start_date ? `${weekday(e.start_date)} ${dmy(e.start_date)}` : e.end_date ? `${dmy(e.start_date)} to ${dmy(e.end_date)}` : `From ${dmy(e.start_date)}, end not stated`;
/** Google News puts the paper's name after the last dash of a headline */
const outlet = (s: PlannedEvent['sources'][number]) =>
  s.source === 'railway' ? 'RailRadar' : s.source === 'news' && s.text?.includes(' - ') ? s.text.trim().split(' - ').pop()!.replace(/[.\s]+$/, '').slice(0, 40) : s.source;

/** Closures and cancellations that were announced but have not been reported as happening. They are plans: no incident count includes them. */
export const UpcomingSection: React.FC = () => {
  const { upcoming } = useLive();
  const { date, isToday } = useDay();
  const { match, picked } = useCategories();
  const all = upcoming?.events ?? [];
  const shown = all.filter((e) => match({ sub: e.sub_category }));
  const waiting = upcoming?.waiting_for_review ?? 0;

  return (
    <section className="pt-3 border-t border-[#DDE2E8]" aria-label="Upcoming">
      <h3 className="text-xs font-bold text-[#14181F]">Upcoming ({shown.length})</h3>
      <p className="text-[11px] text-[#5A6472] mb-2">
        Announced closures and cancellations{isToday ? '' : `, as known on ${dmy(date)}`}. Not counted as incidents until a report or an official notice says they happened.
      </p>
      {upcoming && shown.length === 0 && (
        <p className="text-sm text-[#5A6472]">{picked.length > 0 && all.length > 0 ? `None in the chosen categories (${all.length} in others).` : 'No upcoming closures or cancellations found in the sources read.'}</p>
      )}
      {shown.map((e) => {
        const links = e.sources.filter((s, i, a) => s.url && a.findIndex((x) => x.url === s.url) === i);
        return (
          <div key={e.id} className="py-2 border-b border-[#DDE2E8] last:border-0">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <span className="text-sm text-[#14181F]">
                <strong>{when(e)}</strong> · {pairLabel(e.sub_category)} · {e.place}
              </span>
              <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-sm ${e.status === 'cancelled' ? 'bg-[#E8ECF1] text-[#5A6472]' : 'bg-[#C77700]/10 text-[#C77700]'}`}>{e.label}</span>
            </div>
            <p className="text-xs text-[#5A6472] mt-0.5">
              {links.length > 0 ? 'Source: ' : `${e.sources.length} source${e.sources.length === 1 ? '' : 's'}, no link recorded`}
              {links.slice(0, 3).map((s, i) => (
                <React.Fragment key={s.url}>
                  {i > 0 && ', '}
                  <a href={s.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]" title={s.text ?? undefined}>{outlet(s)}</a>
                </React.Fragment>
              ))}
              {links.length > 3 && ` and ${links.length - 3} more`}
              {e.sources[0] && ` · first announced ${fmtTime(e.sources[0].posted_at)}`}
            </p>
            {e.notice && <NoticeDetails notice={e.notice} dates={false} />}
            {e.note && <p className="text-xs text-[#C77700] mt-0.5">{e.note}.</p>}
            {e.history.length > 1 && <p className="text-xs text-[#5A6472] mt-0.5">History: {e.history.map((h) => h.what).join(' → ')}</p>}
          </div>
        );
      })}
      {waiting > 0 && isToday && (
        <p className="text-xs text-[#5A6472] mt-2">
          {waiting} more notice{waiting === 1 ? '' : 's'} with no clear date: <a href="/review" target="_blank" rel="noreferrer" className="underline text-[#14181F]">waiting for a reviewer</a>
        </p>
      )}
    </section>
  );
};
