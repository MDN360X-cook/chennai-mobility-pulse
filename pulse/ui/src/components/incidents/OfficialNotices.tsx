import React from 'react';
import type { NoticeFacts } from '../../types/mobility';
import { useLive } from '../../api/LiveData';
import { useDay } from '../../api/Day';
import { useCategories } from '../../api/Categories';
import { StillInForce } from './StillInForce';
import { UpcomingSection } from './Upcoming';

const day = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
const NOT_STATED = 'Not stated in the source';

/** Who ordered it, from when to when, and what to do instead, only as the sources say it. */
export const NoticeDetails: React.FC<{ notice: NoticeFacts; dates?: boolean }> = ({ notice, dates = true }) => (
  <dl className="text-xs text-[#5A6472] mt-0.5 space-y-0.5">
    <div><dt className="inline">Ordered by: </dt><dd className="inline text-[#14181F]">{notice.ordered_by ?? NOT_STATED}</dd></div>
    {dates && (
      <div>
        <dt className="inline">Dates: </dt>
        <dd className="inline text-[#14181F]">
          {notice.start && notice.start === notice.end ? day(notice.start) : `${notice.start ? `from ${day(notice.start)}` : 'start not stated'}, ${notice.end ? `until ${day(notice.end)}` : 'end not stated'}`}
        </dd>
      </div>
    )}
    <div>
      <dt className="inline">Alternatives: </dt>
      <dd className="inline text-[#14181F] break-words">
        {notice.alternatives?.length
          ? notice.alternatives.map((a, i) => (
              <React.Fragment key={a.text}>
                {i > 0 && ' '}“{a.text}”{a.url && <> <a href={a.url} target="_blank" rel="noreferrer" className="underline">source</a></>}
              </React.Fragment>
            ))
          : NOT_STATED}
      </dd>
    </div>
  </dl>
);

/** Planned closures and cancellations, apart from the problems: those reported on this date, those still in force, and those to come. */
export const OfficialNotices: React.FC<{ onOpen?: (id: string, date: string) => void }> = ({ onOpen }) => {
  const live = useLive();
  const { date, isToday } = useDay();
  const { match } = useCategories();
  const shown = live.incidents.filter((i) => i.notice?.nature === 'notice' && !(i.feedOnly && i.longDistance) && match(i));
  return (
    <section className="p-4 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-3" aria-label="Official notices">
      <div>
        <h2 className="text-sm font-bold text-[#14181F]">Official notices</h2>
        <p className="text-[11px] text-[#5A6472]">Closures, diversions and cancellations that somebody planned. A road closed by a flood is a reported problem, not a notice.</p>
      </div>
      <div>
        <h3 className="text-xs font-bold text-[#14181F]">Reported {isToday ? 'today' : 'on this date'} ({shown.length})</h3>
        {live.loaded && shown.length === 0 && <p className="text-sm text-[#5A6472] mt-1">None{isToday ? ' so far' : ''}.</p>}
        {shown.map((i) => (
          <div key={i.id} className="py-2 border-b border-[#DDE2E8] last:border-0">
            <button onClick={() => onOpen?.(i.id, date)} className="text-sm font-bold underline text-left text-[#14181F]">{i.category} · {i.location}</button>
            {i.dayNote && <p className="text-xs text-[#14181F] mt-0.5">{i.dayNote}</p>}
            <NoticeDetails notice={i.notice!} />
          </div>
        ))}
      </div>
      <StillInForce onOpen={onOpen} />
      <UpcomingSection />
    </section>
  );
};
