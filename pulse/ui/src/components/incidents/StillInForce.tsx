import React from 'react';
import { useLive } from '../../api/LiveData';
import { useDay } from '../../api/Day';
import { pairLabel, useCategories } from '../../api/Categories';
import { NoticeDetails } from './OfficialNotices';

const short = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });

/** Official dated notices that are still valid but were not reported again on this date. Closed at first; the main numbers do not include them. */
export const StillInForce: React.FC<{ onOpen?: (id: string, date: string) => void }> = ({ onOpen }) => {
  const { inForce } = useLive();
  const { isToday } = useDay();
  const { match } = useCategories();
  const shown = inForce.filter((e) => match({ sub: e.sub_category }));
  if (shown.length === 0) return null;
  return (
    <details className="pt-3 border-t border-[#DDE2E8]">
      <summary className="text-xs font-bold text-[#14181F] cursor-pointer">Still in force ({shown.length})</summary>
      <p className="text-[11px] text-[#5A6472] mt-1 mb-2">
        Notices that {isToday ? 'are' : 'were'} still valid, but were not reported again on this day. Not counted in the numbers of the day.
      </p>
      {shown.map((e) => (
        <div key={e.id} className="py-2 border-b border-[#DDE2E8] last:border-0">
          <p className="text-sm text-[#14181F]">
            {onOpen ? (
              <button onClick={() => onOpen(String(e.id), e.last_reported)} className="font-bold underline text-left">{pairLabel(e.sub_category)} · {e.place}</button>
            ) : (
              <strong>{pairLabel(e.sub_category)} · {e.place}</strong>
            )}
          </p>
          <p className="text-xs text-[#5A6472] mt-0.5">
            {e.valid_till ? `Valid till ${short(e.valid_till)}` : 'No end date given'}, last reported {short(e.last_reported)}
          </p>
          {e.notice && <NoticeDetails notice={e.notice} dates={false} />}
          <p className="text-xs text-[#5A6472] mt-0.5 break-words">
            {e.url ? <a href={e.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]">{e.title}</a> : e.title}
          </p>
        </div>
      ))}
    </details>
  );
};
