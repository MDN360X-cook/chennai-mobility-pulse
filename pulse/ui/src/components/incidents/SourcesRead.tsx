import React from 'react';
import { useLive } from '../../api/LiveData';
import { fmtTime } from '../../api/adapter';

/** Which sources the latest fetch read, for a page that has nothing to show. A source that failed is named: silence from it means nothing. */
export const SourcesRead: React.FC = () => {
  const { sourcesRead: s, lastFetch } = useLive();
  if (!s.length) return <p className="text-xs">{lastFetch ? `Last fetch ${fmtTime(lastFetch)}. Which sources were read was not recorded.` : 'No fetch has been recorded yet.'}</p>;
  const good = s.filter((x) => x.state !== 'failed').map((x) => x.name);
  const bad = s.filter((x) => x.state === 'failed').map((x) => x.name);
  return (
    <div className="text-xs space-y-1">
      {good.length > 0 && <p>Read{lastFetch ? ` ${fmtTime(lastFetch)}` : ''}: {good.join(', ')}.</p>}
      {bad.length > 0 && <p className="text-[#C77700]">Could not be read: {bad.join(', ')}.</p>}
    </div>
  );
};
