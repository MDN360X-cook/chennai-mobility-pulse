import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';

/**
 * The card that opens when the mouse rests on a problem on any map. It stays while the mouse is on the pin or on the card, so it can be
 * read and clicked; a click on a pin or column that holds several problems keeps it open until it is closed.
 */
export interface CardItem {
  id: string;
  title: string;
  detail: string;
  severity: string;
  colour: string;
  maps?: { url: string; label: string } | null;
}

/** how long the card waits after the mouse leaves the pin: time enough to reach the card */
const GRACE_MS = 450;

export function useHoverCard<T>() {
  const [card, setCard] = useState<T | null>(null);
  const pinned = useRef(false);
  const timer = useRef(0);
  const keep = useCallback(() => window.clearTimeout(timer.current), []);
  const close = useCallback(() => {
    window.clearTimeout(timer.current);
    pinned.current = false;
    setCard(null);
  }, []);
  const show = useCallback((c: T, pin = false) => {
    window.clearTimeout(timer.current);
    if (pinned.current && !pin) return;                    // a card that was clicked is not replaced by passing over another pin
    pinned.current = pin;
    setCard(c);
  }, []);
  const leave = useCallback(() => {
    window.clearTimeout(timer.current);
    if (!pinned.current) timer.current = window.setTimeout(close, GRACE_MS);
  }, [close]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return { card, show, keep, leave, close };
}

interface Props {
  /** where the pin is, in pixels inside the map's box */
  at: { x: number; y: number };
  box: { w: number; h: number };
  heading?: string;
  items: CardItem[];
  onOpen: (id: string) => void;
  onEnter: () => void;
  onLeave: () => void;
  onClose: () => void;
}

const GAP = 18;

export const HoverCard: React.FC<Props> = ({ at, box, heading, items, onOpen, onEnter, onLeave, onClose }) => {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 280, h: 120 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && (el.offsetWidth !== size.w || el.offsetHeight !== size.h)) setSize({ w: el.offsetWidth, h: el.offsetHeight });
  });
  useEffect(() => {
    const on = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', on);
    return () => window.removeEventListener('keydown', on);
  }, [onClose]);

  if (at.x < 0 || at.y < 0 || at.x > box.w || at.y > box.h) return null;      // the map was moved and the pin is out of sight
  const left = Math.max(8, Math.min(box.w - size.w - 8, at.x - size.w / 2));
  const above = at.y - GAP - size.h >= 8;
  const top = above ? at.y - GAP - size.h : Math.min(at.y + GAP, Math.max(8, box.h - size.h - 8));

  return (
    <div
      ref={ref}
      role="dialog"
      aria-label={heading ?? items[0]?.title}
      data-hover-card
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      style={{ left, top, width: Math.min(280, box.w - 16) }}
      className="absolute z-[450] bg-[#FFFFFF] border border-[#C9D0D9] rounded-sm shadow-lg text-xs text-[#14181F]"
    >
      <div className="flex items-start justify-between gap-2 px-3 pt-2">
        <span className="font-semibold text-[#5A6472]">{heading ?? (items.length > 1 ? `${items.length} problems here` : 'Problem')}</span>
        <button onClick={onClose} aria-label="Close" className="p-0.5 text-[#5A6472] hover:text-[#14181F]">
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
      <ul className="max-h-[230px] overflow-y-auto px-1.5 pb-1.5">
        {items.map((i) => (
          <li key={i.id}>
            <button onClick={() => onOpen(i.id)} className="w-full text-left px-1.5 py-1.5 rounded-sm hover:bg-[#F3F5F8] focus-visible:bg-[#F3F5F8]">
              <span className="flex items-start gap-2">
                <span className="mt-1 w-2.5 h-2.5 rounded-full shrink-0" style={{ background: i.colour }} />
                <span className="min-w-0">
                  <span className="block font-bold leading-snug">{i.title}</span>
                  <span className="block text-[11px] text-[#5A6472] leading-snug">{i.detail}</span>
                  <span className="block mt-0.5 text-[11px]">
                    <span className="font-semibold" style={{ color: i.colour }}>{i.severity}</span>
                    <span className="ml-2 underline font-semibold">View details</span>
                  </span>
                </span>
              </span>
            </button>
            {i.maps && <a href={i.maps.url} target="_blank" rel="noreferrer" className="ml-6 mb-1 inline-block text-[11px] underline">{i.maps.label}</a>}
          </li>
        ))}
      </ul>
    </div>
  );
};
