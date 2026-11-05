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
        return 'text-[#1D6FE0] border-[#1D6FE0]/30 bg-[#1D6FE0]/10';
      case 'UNVERIFIED CLAIM':
        return 'text-[#C77700] border-[#C77700]/35 bg-[#C77700]/10';
      default:
        return 'text-[#5A6472] border-[#DDE2E8] bg-[#E8ECF1]';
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
