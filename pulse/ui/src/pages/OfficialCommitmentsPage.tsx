import React from 'react';
import { ClipboardCheck, Info } from 'lucide-react';

interface OfficialCommitmentsPageProps {
  onNavigateToIncident?: (incidentId: string) => void;
}

/**
 * Placeholder. The design calls for a register of officially announced projects and deadlines, compared with what is reported
 * on the ground. No official announcements feed is connected, and we do not invent records, so this page is empty on purpose.
 */
export const OfficialCommitmentsPage: React.FC<OfficialCommitmentsPageProps> = () => (
  <div className="p-4 lg:p-6 space-y-4 max-w-[1100px] mx-auto w-full">
    <div className="pb-3 border-b border-[#DFE6EA]">
      <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#183247]">Official Commitments</h1>
      <p className="text-xs md:text-sm text-[#61758A]">Publicly announced civic projects and deadlines, compared with what citizens report.</p>
    </div>

    <div className="p-6 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs space-y-3">
      <div className="flex items-center gap-2 text-[#D99535] font-semibold text-sm">
        <ClipboardCheck className="w-5 h-5" />
        Not connected yet
      </div>
      <p className="text-sm text-[#183247] leading-relaxed">
        No official announcements feed is connected to this prototype, so there are no commitments to show. We do not display example or
        made-up records here.
      </p>
      <div className="p-4 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg text-sm text-[#61758A] space-y-1.5">
        <p className="font-semibold text-[#183247] flex items-center gap-1.5">
          <Info className="w-4 h-4 text-[#21627F]" />
          How this would work
        </p>
        <p>1. Collect public notices and press releases from agency websites that allow automated access.</p>
        <p>2. Extract the project, locality, department and stated deadline from each notice.</p>
        <p>3. Link each commitment to incidents reported in the same locality, and show which deadlines have passed with the problem still being reported.</p>
        <p>4. Show a completion as confirmed only when an official source says so. Citizen reports alone would never mark a commitment as completed.</p>
      </div>
    </div>
  </div>
);
