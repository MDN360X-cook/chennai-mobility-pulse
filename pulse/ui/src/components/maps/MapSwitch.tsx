import React from 'react';
import { Box, MapPin } from 'lucide-react';

/** The two views of the Live map, at the same place in both: pins, or 3D columns that show where most is happening. */
export const MapSwitch: React.FC<{ view: 'pins' | 'heat'; onPins?: () => void; onHeat?: () => void }> = ({ view, onPins, onHeat }) => (
  <div role="group" aria-label="Map view" className="flex w-fit p-0.5 gap-0.5 rounded-sm border border-[#EBEBF0] bg-[#FFFFFF] text-xs md:text-sm font-semibold whitespace-nowrap">
    {([['pins', 'Pins', MapPin, onPins], ['heat', '3D heat map', Box, onHeat]] as const).map(([id, label, Icon, go]) => (
      <button key={id} onClick={view === id ? undefined : go} aria-pressed={view === id}
        className={`flex items-center gap-1.5 px-2.5 py-1 rounded-[4px] transition-colors ${view === id ? 'bg-[#14181F] text-white' : 'text-[#5A6472] hover:bg-[#F5F5F7] hover:text-[#14181F]'}`}>
        <Icon className="w-3.5 h-3.5" /> {label}
      </button>
    ))}
  </div>
);
