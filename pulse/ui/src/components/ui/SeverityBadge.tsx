import React from 'react';
import { Incident } from '../../types/mobility';
import { SEVERITY_LABEL, SEVERITY_STYLE } from '../../api/adapter';

/** How severe an incident is, in the same colour everywhere (and the same as its marker on the map). */
export const SeverityBadge: React.FC<{ severity: Incident['severity']; children?: React.ReactNode }> = ({ severity, children }) => (
  <span className={`text-xs font-semibold px-2 py-0.5 rounded-sm shrink-0 whitespace-nowrap ${SEVERITY_STYLE[severity]}`}>
    {SEVERITY_LABEL[severity]}{children}
  </span>
);
