import { useDay } from '../../api/Day';
import React, { useEffect, useState } from 'react';

interface Flow {
  currentSpeed: number;
  freeFlowSpeed: number;
  roadClosure?: boolean;
}

/** TomTom's speed at the incident's position at this moment. Read when the panel opens, shown, never stored and not part of any verdict. */
export const RightNow: React.FC<{ id: string | number }> = ({ id }) => (useDay().isToday ? <Now id={id} /> : null);

const Now: React.FC<{ id: string | number }> = ({ id }) => {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [note, setNote] = useState('Checking…');
  const [caption, setCaption] = useState('');
  useEffect(() => {
    let alive = true;
    setFlow(null);
    setNote('Checking…');
    fetch(`/api/incidents/${id}/live`)
      .then(async (r) => {
        const j = await r.json();
        if (!alive) return;
        if (r.ok && j.flowSegmentData) setFlow(j.flowSegmentData);
        else setNote(typeof j.detail === 'string' ? j.detail : 'Not available');
      })
      .catch(() => alive && setNote('Not available'));
    fetch('/api/live/attribution')
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => alive && setCaption(j?.copyrightsCaption ?? ''))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [id]);
  return (
    <div className="px-4 py-3 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm text-sm">
      <span className="font-bold text-[#14181F]">Right now at this spot</span>
      <p className="text-[#14181F]">
        {flow ? (flow.roadClosure ? 'The nearest road is marked closed.' : `${flow.currentSpeed} km/h on the nearest road, normally ${flow.freeFlowSpeed} km/h.`) : note}
      </p>
      <p className="text-[11px] text-[#5A6472]">Live traffic from TomTom, not recorded and not used in the verdict or severity.{caption && ` ${caption}`}</p>
    </div>
  );
};
