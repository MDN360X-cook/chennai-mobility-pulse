import React, { useState } from 'react';
import { AnalyticsCharts, Range } from '../components/analytics/AnalyticsCharts';
import { Incident } from '../types/mobility';

const RANGES: { id: Range; label: string }[] = [
  { id: 7, label: '7 days' },
  { id: 14, label: '14 days' },
  { id: 30, label: '30 days' },
  { id: 90, label: '90 days' },
];

export const MobilityAnalyticsPage: React.FC<{ incidents: Incident[] }> = ({ incidents }) => {
  const [days, setDays] = useState<Range>(14);

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#DFE6EA]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#183247]">Mobility Analytics</h1>
          <p className="text-xs md:text-sm text-[#61758A]">Incident volume, locality comparison and issue mix, counted from the data we collect.</p>
        </div>

        <div className="flex items-center p-0.5 bg-[#EDF2F5] rounded-lg text-xs font-medium text-[#61758A] select-none">
          {RANGES.map((r) => (
            <button
              key={r.id}
              onClick={() => setDays(r.id)}
              className={`px-3 py-1.5 rounded-md transition-colors ${days === r.id ? 'bg-[#FFFFFF] text-[#183247] shadow-xs font-semibold' : 'hover:text-[#183247]'}`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <AnalyticsCharts days={days} incidents={incidents} />
    </div>
  );
};
