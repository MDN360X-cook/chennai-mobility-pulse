import React, { useState } from 'react';
import { AnalyticsCharts, Range } from '../components/analytics/AnalyticsCharts';
import { CategoryFilter } from '../api/Categories';
import { Incident } from '../types/mobility';

const RANGES: { id: Range; label: string }[] = [
  { id: 7, label: '7 days' },
  { id: 14, label: '14 days' },
  { id: 30, label: '30 days' },
  { id: 90, label: '90 days' },
];

export const MobilityAnalyticsPage: React.FC<{ all: Incident[]; incidents: Incident[] }> = ({ all, incidents }) => {
  const [days, setDays] = useState<Range>(14);

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#DDE2E8]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Analytics</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">Counts from collected reports. Not measured traffic.</p>
        </div>

        <div className="flex items-center p-0.5 bg-[#E8ECF1] rounded-sm text-xs font-medium text-[#5A6472] select-none">
          {RANGES.map((r) => (
            <button
              key={r.id}
              onClick={() => setDays(r.id)}
              className={`px-3 py-1.5 rounded-sm transition-colors ${days === r.id ? 'bg-[#FFFFFF] text-[#14181F] font-semibold' : 'hover:text-[#14181F]'}`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <CategoryFilter items={all} />

      <AnalyticsCharts days={days} incidents={incidents} />
    </div>
  );
};
