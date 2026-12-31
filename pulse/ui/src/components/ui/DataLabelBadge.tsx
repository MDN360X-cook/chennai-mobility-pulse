import React from 'react';
import { DataOrigin } from '../../types/mobility';

interface DataLabelBadgeProps {
  label: DataOrigin;
  size?: 'sm' | 'md';
}

export const DataLabelBadge: React.FC<DataLabelBadgeProps> = ({ label, size = 'sm' }) => {
  // Real data needs no badge. Simulated data always carries one.
  if (label === 'REAL DATA') return null;
  const getStyle = () => {
    switch (label) {
      case 'UNVERIFIED CLAIM':
        return 'text-[#C77700] border-[#C77700]/35 bg-[#C77700]/10';
      default:
        return 'text-[#5A6472] border-[#EBEBF0] bg-[#EFEFF3]';
    }
  };

  const sizeClasses = size === 'sm' ? 'text-xs px-2.5 py-0.5' : 'text-sm px-3 py-1';

  return (
    <span
      className={`inline-flex items-center font-medium tracking-normal border rounded-sm shrink-0 select-none ${sizeClasses} ${getStyle()}`}
      title={`Data Provenance: ${label}`}
    >
      {label === 'SIMULATED DATA' ? 'Simulated' : label}
    </span>
  );
};
