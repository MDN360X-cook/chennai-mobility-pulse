import React from 'react';
import { DataOrigin } from '../../types/mobility';

interface DataLabelBadgeProps {
  label: DataOrigin;
  size?: 'sm' | 'md';
}

export const DataLabelBadge: React.FC<DataLabelBadgeProps> = ({ label, size = 'sm' }) => {
  const getStyle = () => {
    switch (label) {
      case 'REAL DATA':
        return 'text-[#278B7A] border-[#278B7A]/30 bg-[#278B7A]/10';
      case 'SIMULATED DATA':
        return 'text-[#21627F] border-[#21627F]/30 bg-[#21627F]/10';
      case 'UNVERIFIED CLAIM':
        return 'text-[#D99535] border-[#D99535]/35 bg-[#D99535]/10';
      default:
        return 'text-[#61758A] border-[#DFE6EA] bg-[#EDF2F5]';
    }
  };

  const sizeClasses = size === 'sm' ? 'text-xs px-2.5 py-0.5' : 'text-sm px-3 py-1';

  return (
    <span
      className={`inline-flex items-center font-medium tracking-normal border rounded-md shrink-0 select-none ${sizeClasses} ${getStyle()}`}
      title={`Data Provenance: ${label}`}
    >
      {label}
    </span>
  );
};
