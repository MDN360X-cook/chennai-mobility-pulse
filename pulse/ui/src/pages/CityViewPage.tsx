import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import cityUrl from '../data/city.json?url';
import { Incident } from '../types/mobility';
import { getJSON, LocalityStat, useLive } from '../api/LiveData';
import { dmy, shift, useDay } from '../api/Day';
import { useCategories } from '../api/Categories';
import { SEVERITY_LABEL, VERIFICATION_LABEL } from '../api/adapter';
import { CopyButton, messageOf } from '../components/incidents/Facts';
import './city.css';

interface Props {
  incidents: Incident[];
  onOpen: (id: string) => void;
  /** an incident that may belong to another date */
  onOpenOther: (id: string, date: string) => void;
  onSeeAll: () => void;
}
interface Repeated { where: string; label: string; days: number; last: string; listed?: string | null; ids: number[] }
/** one name in the sea, joined to its place by a line */
interface Item { key: string; name: string; note: string; lat: number; lon: number; size: 0 | 1 | 2 | 3; crit: boolean; done: boolean; incident?: Incident; group?: Repeated }
interface Spot extends Item { x0: number; y0: number; x: number; y: number; my: number; h: number }
type Pt = [number, number];
interface Geo { major: Path2D; minor: Path2D; rail: Path2D; coast: Pt[] }
interface Cam { s: number; x: number; y: number }

const NAMED = 12;                                            // more names than this cannot be read at one glance; the rest are dots, and "See all" lists them
const KX = Math.cos((13 * Math.PI) / 180), COAST = 80.2738;  // the shore at 13.0 N
const SEA_LABEL: Record<string, string> = { GCTP: 'Greater Chennai Traffic Police', GCC: 'Greater Chennai Corporation', MTC: 'MTC', CMRL: 'Chennai Metro Rail' };
const world = (lat: number, lon: number): Pt => [(lon - 80) * KX, -(lat - 13)];
const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// ---------------------------------------------------------------- the city: named roads and coast from OpenStreetMap, rail lines from transit_lines.json
let city: Promise<Geo> | null = null;
const walk = (e: number[], to: (x: number, y: number, i: number) => void) => {
  let x = 0, y = 0;
  for (let i = 0; i < e.length; i += 2) to(((x += e[i]) / 20000) * KX, -(y += e[i + 1]) / 20000, i);
};
const loadCity = () => (city ??= getJSON<{ k: string; w: number[][] }[]>(cityUrl).then((parts) => {
  const of = (k: string) => parts.find((p) => p.k === k)!.w;
  const path = (k: string) => {
    const p = new Path2D();
    of(k).forEach((e) => walk(e, (x, y, i) => (i ? p.lineTo(x, y) : p.moveTo(x, y))));
    return p;
  };
  const coast: Pt[] = [];
  walk(of('coast')[0], (x, y) => coast.push([x, y]));
  return { major: path('major'), minor: path('minor'), rail: path('rail'), coast };
}).catch((e) => { city = null; throw e; }));

/** the map on the canvas. It knows nothing about incidents: only where the camera is and how far the water has come in */
class Scene {
  W = 0; H = 0; cam: Cam | null = null; home: Cam = { s: 1, x: 0, y: 0 }; tide = 0; rest: Pt[] = []; anim = 0;
  private c: Record<string, string> = {};
  constructor(private cv: HTMLCanvasElement, private g: Geo, private clear: () => HTMLElement[], private moved: () => void) {
    const s = getComputedStyle(cv);
    for (const k of ['land', 'sea', 'shal', 'sand', 'road', 'major', 'rail']) this.c[k] = s.getPropertyValue(`--${k}`).trim();
  }
  get phone() { return this.W < 640; }
  size(W: number, H: number) {
    this.W = W; this.H = H;
    const d = Math.min(2, window.devicePixelRatio || 1);
    this.cv.width = W * d; this.cv.height = H * d;
  }
  /** the widest view that shows every named place, never closer than the city itself */
  frame(places: { lat: number; lon: number }[]) {
    const { W, H, phone } = this, f = phone ? 0.45 : W < 900 ? 0.47 : 0.54;
    const south = Math.min(12.915, ...places.map((p) => p.lat)), north = Math.max(13.09, ...places.map((p) => p.lat)), west = Math.min(80.102, ...places.map((p) => p.lon));
    const s = Math.min((W * f - (phone ? 18 : 46)) / ((COAST - west) * KX), (H - (phone ? 330 : 320)) / (north - south), 3900);
    this.home = { s, x: W * f - (COAST - 80) * KX * s, y: H * 0.5 + ((north + south) / 2 - 13.0025) * s };
    const h = this.home;
    this.rest = this.g.coast.map(([x, y]) => [x * h.s + h.x, y * h.s + h.y]);
    this.rest.unshift([this.rest[0][0] + 40, -4000]);
    this.rest.push([this.rest[this.rest.length - 1][0] - 60, H + 4000]);
  }
  coastAt(y: number) {
    const r = this.rest;
    for (let i = 1; i < r.length; i++) {
      const [a, b] = [r[i - 1], r[i]];
      if ((a[1] - y) * (b[1] - y) <= 0 && a[1] !== b[1]) return a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0]);
    }
    return this.W * 0.5;
  }
  /** where the water stops when one problem is open, so that its text has room */
  edge() {
    let far = 0, near = 1e9;
    for (let y = 0; y <= this.H; y += 12) { const x = this.coastAt(y); far = Math.max(far, x); near = Math.min(near, x); }
    const shiftBy = Math.max(0, far + 30 - (this.W - Math.min(480, this.W * 0.46)));
    return { by: shiftBy, left: far + 30 - shiftBy, near: near - shiftBy };
  }
  close(lat: number, lon: number): Cam {
    const [a, b] = world(lat, lon), s = this.phone ? 9000 : 13000;
    return { s, x: (this.phone ? this.W / 2 : this.edge().near * 0.52) - a * s, y: (this.phone ? Math.min(this.H * 0.17, 130) : Math.min(this.H, window.innerHeight) * 0.5) - b * s };
  }
  private water(line: Pt[], ends: Pt[]) {
    const { ctx, c } = this, along = () => { ctx.beginPath(); line.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); };
    ctx.save();
    along(); ends.forEach(([x, y]) => ctx.lineTo(x, y)); ctx.closePath();
    ctx.fillStyle = c.sea; ctx.fill(); ctx.clip();
    ctx.lineJoin = 'round'; along();
    const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)), a = rgb(c.sea), b = rgb(c.shal), n = 48, w = this.W * 0.55;
    for (let i = 1; i <= n; i++) {                           // shallow at the beach, deeper further out
      const u = Math.pow(i / n, 1.25);
      ctx.strokeStyle = `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * u)).join()})`;
      ctx.lineWidth = w * (1 - (i - 1) / n); ctx.stroke();
    }
    ctx.restore();
    along(); ctx.lineJoin = 'round'; ctx.strokeStyle = c.sand; ctx.lineWidth = this.phone ? 3 : 4.5; ctx.stroke();
  }
  private get ctx() { return this.cv.getContext('2d')!; }
  draw() {
    if (!this.cam || !this.W) return;
    const { ctx, W, H, c, g, tide, phone } = this, { s, x, y } = this.cam, d = this.cv.width / W, px = 1 / s, z = Math.min(3, Math.max(0.6, s / 3300));
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.fillStyle = c.land; ctx.fillRect(0, 0, W, H);
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s); ctx.lineCap = ctx.lineJoin = 'round';
    ctx.strokeStyle = c.road; ctx.lineWidth = px * 0.75 * z; ctx.stroke(g.minor);
    ctx.strokeStyle = c.major; ctx.lineWidth = px * 2.1 * z; ctx.stroke(g.major);
    ctx.strokeStyle = c.rail; ctx.lineWidth = px * 1.1 * z; ctx.setLineDash([px * 5 * z, px * 3 * z]); ctx.stroke(g.rail);
    ctx.restore();
    if (tide < 1) {                                          // clear ground under the headline and the day bars; dots and sea stay on top
      ctx.save(); ctx.globalAlpha = 1 - tide; ctx.fillStyle = ctx.shadowColor = c.land; ctx.shadowBlur = (phone ? 22 : 46) * d; ctx.shadowOffsetX = 5000 * d;
      this.clear().forEach((e, i) => { for (let k = 0; k < 2; k++) ctx.fillRect(e.offsetLeft - 5060, e.offsetTop - (i ? 0 : 60), e.offsetWidth + 60, e.offsetHeight + 60); });
      ctx.restore();
    }
    const real: Pt[] = g.coast.map(([a, b]) => [a * s + x, b * s + y]);
    real.unshift([real[0][0], -1e5]); real.push([real[real.length - 1][0], 1e5]);
    const e = phone || !tide ? null : this.edge(), mid = real.reduce((a, b) => (Math.abs(b[1] - H / 2) < Math.abs(a[1] - H / 2) ? b : a))[0], over = !!e && mid < e.near;
    const sea = () => this.water(real, [[1e5, 1e5], [1e5, -1e5]]);
    if (!over) sea();
    if (tide > 0 && phone) {
      const top = H - (H - Math.min(H * 0.32, 250)) * tide, l: Pt[] = [];
      for (let i = -20; i <= W + 20; i += 6) l.push([i, top + Math.sin(i / 46) * 7 + Math.sin(i / 19) * 2.5]);
      this.water(l, [[W + 20, H + 80], [-20, H + 80]]);
    } else if (e) {
      const away = (1 - tide) * (W - e.near + 80);
      this.water(this.rest.map(([a, b]) => [a - e.by + away, b]), [[W + 3000, H + 4000], [W + 3000, -4000]]);
    }
    if (over) sea();
  }
  set(cam: Cam, tide: number) { cancelAnimationFrame(this.anim); this.cam = cam; this.tide = tide; this.draw(); this.moved(); }
  fly(to: Cam, tide: number, done?: () => void) {
    cancelAnimationFrame(this.anim);
    const from = this.cam ?? to, t1 = this.tide, { W, H } = this, t0 = performance.now(), ms = 1150;
    if (calm()) { this.set(to, tide); done?.(); return; }
    const at = (u: number): Cam => {
      const s = from.s * Math.pow(to.s / from.s, u), k = Math.abs(to.s - from.s) < 1 ? u : ((s - from.s) / (to.s - from.s)) * (to.s / s);
      const f = [(W / 2 - from.x) / from.s, (H / 2 - from.y) / from.s], g = [(W / 2 - to.x) / to.s, (H / 2 - to.y) / to.s];
      return { s, x: W / 2 - (f[0] + (g[0] - f[0]) * k) * s, y: H / 2 - (f[1] + (g[1] - f[1]) * k) * s };
    };
    const step = (now: number) => {
      const r = Math.min(1, (now - t0) / ms), u = r < 0.5 ? 4 * r ** 3 : 1 - Math.pow(-2 * r + 2, 3) / 2;
      this.cam = r === 1 ? to : at(u); this.tide = t1 + (tide - t1) * u; this.draw(); this.moved();
      if (r < 1) this.anim = requestAnimationFrame(step); else done?.();
    };
    this.anim = requestAnimationFrame(step);
  }
}

/** The whole city on one screen: what needs action on the chosen date, and which places keep coming back. */
const CityViewPage: React.FC<Props> = ({ incidents, onOpen, onOpenOther, onSeeAll }) => {
  const live = useLive();
  const day = useDay();
  const { picked, clear } = useCategories();
  const [view, setView] = useState<'day' | 'back'>('day');
  const [who, setWho] = useState('');
  const [open, setOpen] = useState<Item | null>(null);
  const [hot, setHot] = useState<string | null>(null);
  const [geo, setGeo] = useState<Geo | null | 'failed'>(null);
  const [groups, setGroups] = useState<Repeated[] | null>(null);
  const [where, setWhere] = useState<LocalityStat[]>([]);   // the last 30 days up to now, like the groups, whatever day is chosen
  const [spots, setSpots] = useState<Spot[]>([]);
  const [still, setStill] = useState(true);                  // the camera is at rest over the city
  const [height, setHeight] = useState(0);
  const [size, setSize] = useState<Pt>([0, 0]);
  const [pin, setPin] = useState<Pt | null>(null);
  const box = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), top = useRef<HTMLDivElement>(null), foot = useRef<HTMLDivElement>(null), list = useRef<HTMLUListElement>(null), panel = useRef<HTMLHeadingElement>(null);
  const scene = useRef<Scene | null>(null);
  const opened = useRef<Item | null>(null);
  opened.current = open;

  useEffect(() => { let on = true; loadCity().then((g) => on && setGeo(g), () => on && setGeo('failed')); return () => { on = false; }; }, []);
  useEffect(() => {
    if (view !== 'back') return;
    let on = true;
    getJSON<{ groups: Repeated[] }>('/api/repeated').then((r) => on && setGroups(r.groups), () => on && setGroups((g) => g ?? []));
    getJSON<{ localities: LocalityStat[] }>('/api/analytics/localities?days=30').then((r) => on && setWhere(r.localities), () => undefined);
    return () => { on = false; };
  }, [view, day.date]);

  // ---------------------------------------------------------------- what is shown
  const counted = useMemo(() => incidents.filter((i) => !(i.feedOnly && i.longDistance)), [incidents]);
  const agencies = useMemo(() => [...new Set(counted.map((i) => i.authority).filter((a): a is string => !!a && a !== 'Not known yet'))].sort(), [counted]);
  const mine = useMemo(() => counted.filter((i) => !who || i.authority === who), [counted, who]);
  useEffect(() => { if (who && !agencies.includes(who)) setWho(''); }, [agencies, who]);
  const cleared = (i: Incident) => i.dayState === 'cleared' || i.dayState === 'resolved';
  const { items, rest, nowhere } = useMemo(() => {
    if (view === 'back') {
      const seen = new Set<string>(), at = new Map([...live.localities, ...where].map((l) => [l.place, l]));
      const often = (groups ?? []).filter((g) => g.days >= 3).sort((a, b) => b.days - a.days).filter((g) => !seen.has(g.where) && seen.add(g.where));
      const placed = often.filter((g) => at.has(g.where));
      return {
        items: placed.slice(0, NAMED).map((g): Item => ({ key: `g${g.where}`, name: g.where, note: `${g.days} days: ${g.label.toLowerCase()}`, lat: at.get(g.where)!.lat, lon: at.get(g.where)!.lon, size: g.days >= 8 ? 3 : g.days >= 6 ? 2 : g.days >= 4 ? 1 : 0, crit: false, done: false, group: g })),
        rest: [] as Incident[], nowhere: often.length - placed.length,
      };
    }
    const sized = { CRITICAL: 3, HIGH: 2, MEDIUM: 1, LOW: 0 } as const;
    const pinned = mine.filter((i) => i.coordinates && i.scope === 'point' && !i.facts?.unplaced)
      .sort((a, b) => +cleared(a) - +cleared(b) || sized[b.severity] - sized[a.severity] || b.priorityScore - a.priorityScore);
    return {
      items: pinned.slice(0, NAMED).map((i): Item => {
        const kind = i.category.split(' › ').pop()!;
        return { key: i.id, name: i.locality, note: cleared(i) ? `${kind}, cleared` : kind, lat: i.coordinates![0], lon: i.coordinates![1], size: sized[i.severity], crit: i.severity === 'CRITICAL' && !cleared(i), done: cleared(i), incident: i };
      }),
      rest: pinned.slice(NAMED), nowhere: mine.length - pinned.length,
    };
  }, [view, groups, mine, live.localities, where]);

  const first = items.find((i) => !i.done);
  const total = mine.length;
  const on = day.isToday ? '' : ` on ${dmy(day.date)}`;
  const [title, sub] = view === 'back'
    ? groups === null ? ['Looking for places that keep coming back…', '']
      : first ? [`${first.name} had the same trouble on ${first.group!.days} days.`, 'Places with one problem on three days or more in the last 30 days. These need a lasting fix.'] : ['No place keeps coming back.', 'Nothing was reported at one place on three days or more in the last 30 days.']
    : !live.loaded ? ['Loading the city…', '']
      : live.failed && !total ? ['The server cannot be reached.', 'It is not known what was reported. This page keeps trying.']
      : !total ? [day.unknown() ?? `Nothing reported${on}.`, day.unknown() ? 'Nothing was read for this date, so this is not a real zero.' : 'No report matches this choice.']
        : [`${total} problem${total === 1 ? '' : 's'}${on}. ${first ? `Start with ${first.name}.` : items.length ? 'All cleared.' : ''}`, first ? first.incident!.aiInterpretation.extractedComplaint : 'None of them has an exact place on the map.'];
  const bars = useMemo(() => {
    const have = new Map(day.days.map((d) => [d.date, d]));
    return Array.from({ length: 14 }, (_, i) => shift(day.today, i - 13)).map((d) => ({ d, r: have.get(d) }));
  }, [day.days, day.today]);
  const tallest = Math.max(1, ...bars.map((b) => (b.r?.recorded ? b.r.total : 0)));

  // ---------------------------------------------------------------- the canvas and its size
  useLayoutEffect(() => {
    const el = box.current!, page = el.parentElement!.parentElement!;
    const read = () => { setSize([el.clientWidth, el.clientHeight]); setHeight(room()); };
    // never more than the window: on a phone the page itself scrolls, so its height follows this one
    const room = () => { const phone = window.innerWidth < 768; return Math.max(560, Math.min(page.clientHeight, window.innerHeight - (phone ? 54 : 0)) - (phone ? 0 : 24)); };
    const ro = new ResizeObserver(read);
    ro.observe(el); ro.observe(page); read();
    return () => ro.disconnect();
  }, []);
  const ready = !!geo && geo !== 'failed';
  // a layout effect, so that the map exists before the names are placed on it
  useLayoutEffect(() => {
    if (!geo || geo === 'failed') return;
    const s = new Scene(canvas.current!, geo, () => [top.current!, foot.current!], () => {
      const o = opened.current;
      if (!o || !s.cam) return setPin(null);
      const [a, b] = world(o.lat, o.lon);
      setPin([a * s.cam.s + s.cam.x, b * s.cam.s + s.cam.y]);
    });
    scene.current = s;
    return () => { cancelAnimationFrame(s.anim); scene.current = null; };
  }, [geo]);

  /** names go where the sea is: beside their place, never over each other, and the lines do not cross */
  const [need, setNeed] = useState(0);
  const place = useCallback(() => {
    const s = scene.current, ul = list.current;
    if (!s || !ul || !size[0]) return;
    const ph = size[0] < 640, W = size[0], H = size[1];
    if (s.W !== W || s.H !== H) s.size(W, H);
    s.frame([...items, ...rest.map((i) => ({ lat: i.coordinates![0], lon: i.coordinates![1] }))]);
    const lis = [...ul.querySelectorAll<HTMLLIElement>('li[data-name]')], extra = ul.querySelector<HTMLLIElement>('li[data-all]');
    const topY = ph ? top.current!.offsetHeight + 10 : Math.max(16, H * 0.03), footTop = H - (box.current!.clientHeight - foot.current!.offsetTop);   // from the size being laid out, which can be one step behind the page
    const botY = (ph ? footTop - 12 : W < 1000 ? footTop + 14 : H - 34) - (extra ? 34 : 0), space = botY - topY;
    const base = ph ? [17, 19, 22, 28] : W < 900 ? [19, 23, 30, 46] : W < 1200 ? [21, 27, 38, 64] : [23, 30, 44, 84];
    const hs: number[] = [];
    let k = 1, sum = 0;
    const measure = () => {
      sum = 0;
      items.forEach((it, i) => {
        const li = lis[i], b = li.querySelector('b')!, bt = li.firstElementChild as HTMLElement;
        li.className = `${ph || it.size > 1 || view === 'back' ? 'two' : 'one'}${it.done ? ' done' : ''}`;
        b.style.fontSize = `${Math.max(16, base[it.size] * k)}px`;
        bt.style.whiteSpace = ph ? 'normal' : ''; bt.style.width = ph ? 'max-content' : ''; bt.style.maxWidth = ph ? `${W * 0.5 - 54}px` : '';
        hs[i] = li.offsetHeight; sum += hs[i];
      });
    };
    measure();
    for (let t = 0; t < (ph ? 0 : 7) && sum > space; t++) { k *= 0.93; measure(); }
    setNeed(Math.ceil(H - space + sum));
    const h = s.home;
    const sp = items.map((it, i): Spot => { const [a, b] = world(it.lat, it.lon); return { ...it, x0: a * h.s + h.x, y0: b * h.s + h.y, x: 0, y: 0, my: 0, h: hs[i] }; });
    const ord = [...sp].sort((a, b) => a.y0 - b.y0 || b.x0 - a.x0), gap = Math.max(0, Math.min(ph ? 6 : 16, (space - sum) / Math.max(1, items.length)));
    const put = () => {
      let y = topY;
      for (const it of ord) { it.y = Math.max(y, it.y0 - it.h / 2); y = it.y + it.h + gap; }
      y = botY;
      for (const it of [...ord].reverse()) { it.y = Math.min(it.y, y - it.h); y = it.y - gap; }
      y = topY;
      for (const it of ord) {
        it.y = Math.max(it.y, y); y = it.y + it.h; it.my = it.y + Math.min(it.h / 2, ph ? 14 : it.h / 2);
        it.x = Math.min(W - 150, Math.max(s.coastAt(it.my), s.coastAt(it.y), s.coastAt(it.y + it.h)) + (ph ? 16 : 34));
      }
    };
    put();
    const side = (p: Pt, q: Pt, r: Pt) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
    const cross = (a: Spot, b: Spot) => {
      const A: Pt = [a.x0, a.y0], B: Pt = [a.x, a.my], C: Pt = [b.x0, b.y0], D: Pt = [b.x, b.my];
      return side(A, B, C) * side(A, B, D) < 0 && side(C, D, A) * side(C, D, B) < 0;
    };
    for (let r = 0, sw = true; r < 12 && sw; r++) {
      sw = false;
      for (let i = 1; i < ord.length; i++) if (cross(ord[i - 1], ord[i])) { [ord[i - 1], ord[i]] = [ord[i], ord[i - 1]]; put(); sw = true; }
    }
    sp.forEach((it, i) => {
      if (!ph) { const w = W - it.x - 8, bt = lis[i].firstElementChild as HTMLElement; bt.style.whiteSpace = lis[i].offsetWidth > w ? 'normal' : ''; bt.style.maxWidth = `${w}px`; }
      lis[i].style.transform = `translate(${it.x}px, ${it.y}px)`;
    });
    if (extra) { const y = botY + 4; extra.style.transform = `translate(${Math.min(W - 170, s.coastAt(y + 14) + (ph ? 16 : 34))}px, ${y}px)`; }
    setSpots(sp);
    if (!opened.current) s.set(s.home, 0);
    else s.set(s.close(opened.current.lat, opened.current.lon), 1);
  }, [items, size, view, rest]);
  useLayoutEffect(place, [place, ready]);
  useEffect(() => { document.fonts?.ready.then(() => !opened.current && place()); }, [place]);

  // ---------------------------------------------------------------- open and close one place
  const show = (it: Item) => { opened.current = it; setOpen(it); setStill(false); setHot(null); box.current?.parentElement?.parentElement?.scrollTo(0, 0); };
  const back = useCallback(() => { opened.current = null; setOpen(null); }, []);
  const was = useRef<Item | null>(null);
  useEffect(() => {
    const s = scene.current;
    if (!s) return;
    if (open) { s.fly(s.close(open.lat, open.lon), 1); panel.current?.focus({ preventScroll: true }); }
    else if (was.current) s.fly(s.home, 0, () => setStill(true));
    was.current = open;
  }, [open]);
  useEffect(() => { back(); setStill(true); }, [day.date, view, back]);
  // a refresh can take an open problem away, or change it
  const current = open && (items.find((i) => i.key === open.key) ?? open);
  const next = () => { const i = items.findIndex((x) => x.key === open?.key); show(items[(i + 1) % items.length]); };
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (window.location.hash.startsWith('#/incident/')) return;       // the panel of the incident is on top
      if (e.key === 'Escape') back();
      if (e.key === 'ArrowRight' && items.length > 1) next();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });

  const s = scene.current, inc = current?.incident, voices = inc ? [...new Map(inc.evidence.filter((e) => e.sourceText).map((e) => [e.sourceText, e])).values()].slice(0, 3) : [];
  const trouble = current && live.localities.find((l) => l.place === current.name);
  const gone = open ? 'gone' : '';
  const tall = open ? height : Math.max(height, need);
  return (
    <div className="p-0 md:p-3 min-h-full">
      <div ref={box} className="city" style={{ height: tall || '100%' }}>
        <canvas ref={canvas} aria-hidden="true" />
        <svg className="lines" aria-hidden="true">
          {!open && still && s && rest.map((i) => { const [a, b] = world(...i.coordinates!); return <g key={i.id} className="more"><circle cx={a * s.home.s + s.home.x} cy={b * s.home.s + s.home.y} r="3.5" /></g>; })}
          {!open && still && spots.map((p) => (
            <g key={p.key} className={`${p.crit ? 'crit ' : ''}${p.done ? 'done ' : ''}${hot === p.key ? 'hot' : hot ? 'dim' : ''}`}>
              <path d={`M${p.x0} ${p.y0}L${p.x - 7} ${p.my}`} />
              {p.crit && <circle className="ring" cx={p.x0} cy={p.y0} r="8" />}
              <circle cx={p.x0} cy={p.y0} r={[4, 5, 6.5, 8][p.size]} />
            </g>
          ))}
          {current && pin && <g className={current.crit ? 'crit' : ''}>{current.crit && <circle className="ring" cx={pin[0]} cy={pin[1]} r="13" />}<circle cx={pin[0]} cy={pin[1]} r="11" /></g>}
        </svg>

        <div ref={top} className={`top ${gone}`}>
          <div className="views" role="group" aria-label="View">
            <button onClick={() => { setView('day'); if (view === 'day' && !day.isToday) day.setDate(day.today); }} aria-pressed={view === 'day'}>{day.isToday ? 'Today' : dmy(day.date)}</button>
            <button onClick={() => setView('back')} aria-pressed={view === 'back'}>Keeps coming back</button>
          </div>
          <h1>{title}</h1>
          <p className="sub">{geo === 'failed' ? 'The map could not be loaded. Open the page again to retry.' : sub && upper(sub) + (/[.!?…]$/.test(sub) ? '' : '.')}</p>
          {picked.length > 0 && view === 'day' && <button className="chip" onClick={clear}>Only the chosen category. Show all</button>}
        </div>

        <ul ref={list} className="names" aria-label={view === 'day' ? 'Problems' : 'Places that keep coming back'}>
          {items.map((it) => (
            <li key={it.key} data-name className={gone || !still ? 'gone' : ''}>
              <button onClick={() => show(it)} onPointerEnter={() => setHot(it.key)} onPointerLeave={() => setHot(null)} onFocus={() => setHot(it.key)} onBlur={() => setHot(null)}
                className={gone || !still ? 'gone' : ''}><b>{it.name}</b><span>{it.note}</span></button>
            </li>
          ))}
          {rest.length > 0 && <li data-all><button className={`all ${gone || !still ? 'gone' : ''}`} onClick={onSeeAll}>See all {total} in the list</button></li>}
        </ul>

        <div ref={foot} className={`foot ${gone}`}>
          <div className="days" role="group" aria-label="Choose a day">
            {bars.map(({ d, r }) => (
              <button key={d} onClick={() => { setView('day'); day.setDate(d === day.today ? '' : d); }} aria-pressed={view === 'day' && d === day.date}
                aria-label={`${dmy(d)}, ${r?.recorded ? `${r.total} in the record` : 'not recorded'}`} title={r?.recorded ? `${r.total} in the record` : 'Not recorded'}>
                <i style={{ height: r?.recorded && r.total ? Math.max(4, (r.total / tallest) * (size[0] < 640 ? 36 : 56)) : 1 }} />{r?.recorded ? +d.slice(8) : <span style={{ opacity: 0.5 }}>{+d.slice(8)}</span>}
              </button>
            ))}
          </div>
          <div className="meta">
            {view === 'day' ? (
              <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="Show problems for">
                <option value="">For everyone</option>
                {agencies.map((a) => <option key={a} value={a}>For {SEA_LABEL[a] ?? a}</option>)}
              </select>
            ) : <span />}
            <span>
              {nowhere > 0 && <><button onClick={onSeeAll}>{nowhere} without an exact place</button><br /></>}
              {live.demoData && <>Includes sample data<br /></>}Map data © OpenStreetMap
            </span>
          </div>
        </div>

        {current && s && (
          <section className="case" aria-label={current.name} style={s.phone ? { top: Math.min(size[1] * 0.35, 270) } : { left: s.edge().left }}>
            <div className="bar"><button onClick={back}>Back to the city</button>{items.length > 1 && <button onClick={next}>Next {view === 'day' ? 'problem' : 'place'}</button>}</div>
            <h2 ref={panel} tabIndex={-1} style={{ outline: 'none' }}>{current.name}</h2>
            {inc ? (
              <>
                <p className="what">{current.note}, {SEVERITY_LABEL[inc.severity].toLowerCase()}</p>
                {inc.dayNote && <p>{inc.dayNote}</p>}
                {voices.length > 0 && <h3>What people said</h3>}
                {voices.map((e) => <blockquote key={e.id}>{upper(e.sourceText.slice(0, 280))}{e.sourceText.length > 280 && '…'}<small>{e.sourceName}</small></blockquote>)}
                <h3>What we know</h3>
                <p>{VERIFICATION_LABEL[inc.verificationStatus]}{inc.verifyReason && `: ${inc.verifyReason.replace(/\.$/, '')}`}.{!!inc.facts?.missing.length && ` Still missing: ${inc.facts.missing.map((m) => m.toLowerCase()).join('; ')}.`}</p>
                {!!trouble && trouble.days_seen > 1 && <><h3>Has it happened here before?</h3><p>Problems were reported here on {trouble.days_seen} of the last 30 days.</p></>}
                <h3>Who should act</h3>
                <p>{inc.facts?.agency ?? inc.authority ?? 'Not known yet'}</p>
                <div className="acts"><button onClick={() => onOpen(inc.id)}>All details and actions</button><CopyButton label="Copy message" text={() => messageOf(inc)} /></div>
              </>
            ) : current.group && (
              <>
                <p className="what">{current.group.label}, on {current.group.days} days</p>
                <h3>What this means</h3>
                <p>The same problem was reported here on {current.group.days} different days in the last 30 days, last on {dmy(current.group.last)}.</p>
                <div className="acts"><button onClick={() => onOpenOther(String(current.group!.ids[0]), current.group!.listed ?? current.group!.last)}>Open the last report</button></div>
              </>
            )}
          </section>
        )}
      </div>
    </div>
  );
};
export default CityViewPage;
