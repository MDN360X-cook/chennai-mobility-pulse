import React from 'react';
import { DataOrigin } from '../../types/mobility';

interface DataLabelBadgeProps {
  label: DataOrigin;
  size?: 'sm' | 'md';
}

export const DataLabelBadge: React.FC<DataLabelBadgeProps> = ({ label, size = 'sm' }) => {
  // Real data is the default and needs no label on every card. Anything simulated (or unverified) is tagged, and the legend says so.
  if (label === 'REAL DATA') return null;
  const getStyle = () => {
    switch (label) {
      case 'SIMULATED DATA':
        return 'text-[#1C1F24] border-[#1C1F24]/30 bg-[#1C1F24]/10';
      case 'UNVERIFIED CLAIM':
        return 'text-[#BF7A0A] border-[#BF7A0A]/35 bg-[#BF7A0A]/10';
      default:
        return 'text-[#666257] border-[#D8D3C7] bg-[#ECE8DE]';
    }
  };

  const sizeClasses = size === 'sm' ? 'text-xs px-2.5 py-0.5' : 'text-sm px-3 py-1';

  return (
    <span
      className={`inline-flex items-center font-medium tracking-normal border rounded-sm shrink-0 select-none ${sizeClasses} ${getStyle()}`}
      title={`Data Provenance: ${label}`}
    >
      {label}
    </span>
  );
};
