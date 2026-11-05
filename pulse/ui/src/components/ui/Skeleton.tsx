import React from 'react';

/** A grey placeholder shown while data loads, so the page keeps its shape instead of flashing zeros. */
export const Skeleton: React.FC<{ className?: string }> = ({ className = 'h-4 w-24' }) => (
  <span className={`inline-block bg-[#E3E8EE] animate-pulse ${className}`} aria-hidden="true" />
);
