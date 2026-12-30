import React, { useCallback, useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Eye, EyeOff, Pencil, Plus, Trash2, Undo2 } from 'lucide-react';
import { useCategories } from '../api/Categories';
import { getJSON, getReviewer, postChange } from '../api/LiveData';
import { fmtTime } from '../api/adapter';
import { useToast } from '../components/ui/Toast';

interface Keyword { id: number; sub: string; word: string; lang: 'english' | 'tamil' | 'tanglish'; type: 'include' | 'exclude'; enabled: boolean; is_default: boolean }
interface Sub { id: string; label: string; label_ta: string; authority: string; hidden: boolean; is_default: boolean; stored: number; in_use: boolean; keywords: Keyword[] }
interface Main { id: string; label: string; label_ta: string; hidden: boolean; is_default: boolean; subs: Sub[] }
interface Data {
  mains: Main[];
  history: { id: number; at: string; actor: string; what: string; undone: boolean }[];
  searches: { standard: number; keyword: number; limit: number; waiting: string[] };
  agencies: string[];
}
interface Tried { word: string; matches: number; posts: number; warning: string | null; examples: { text: string; source: string; url: string; posted_at: string; now: string; incident_id: number | null }[] }
interface Applied { word: string; matches: number; check: number; read_again: number; left_out: number; ai_requests: number; done: boolean }
type Change = (op: string, body: object) => Promise<boolean>;

const input = 'border border-[#DDE2E8] rounded-sm px-2 py-1.5 text-sm bg-white min-w-0';
const plain = 'px-2.5 py-1.5 rounded-sm border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold text-[#14181F] disabled:opacity-40';
const strong = 'px-2.5 py-1.5 rounded-sm bg-[#14181F] text-white text-xs font-semibold disabled:opacity-40';
const icon = 'p-1.5 rounded-sm text-[#5A6472] hover:text-[#14181F] hover:bg-[#E8ECF1] disabled:opacity-30';
const LANG = { english: 'English', tamil: 'Tamil', tanglish: 'Tanglish' };
const detail = async (r: Response) => (await r.json().catch(() => ({}))).detail ?? 'Could not save.';
const NOWHERE = 'uncategorised';

/** Name in English and Tamil, for a new entry or a rename */
const NameForm: React.FC<{ start?: { label: string; label_ta: string }; button: string; agencies?: string[]; onSave: (v: { label: string; label_ta: string; authority?: string }) => Promise<boolean>; onClose: () => void }> = ({ start, button, agencies, onSave, onClose }) => {
  const [label, setLabel] = useState(start?.label ?? '');
  const [ta, setTa] = useState(start?.label_ta ?? '');
  const [who, setWho] = useState('');
  return (
    <form className="flex flex-wrap items-end gap-2 p-3 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm" onSubmit={async (e) => { e.preventDefault(); if (await onSave({ label, label_ta: ta, ...(agencies ? { authority: who } : {}) })) onClose(); }}>
      <label className="text-xs font-semibold flex flex-col gap-1">Name<input autoFocus required maxLength={60} className={input} value={label} onChange={(e) => setLabel(e.target.value)} /></label>
      <label className="text-xs font-semibold flex flex-col gap-1">Name in Tamil<input maxLength={60} className={input} value={ta} onChange={(e) => setTa(e.target.value)} /></label>
      {agencies && (
        <label className="text-xs font-semibold flex flex-col gap-1">Agency
          <select className={input} value={who} onChange={(e) => setWho(e.target.value)}><option value="">Same as the category</option>{agencies.map((a) => <option key={a}>{a}</option>)}</select>
        </label>
      )}
      <button className={strong}>{button}</button>
      <button type="button" className={plain} onClick={onClose}>Cancel</button>
    </form>
  );
};

/** A new keyword is tried on the stored posts before it can be saved. */
const AddKeyword: React.FC<{ sub: Sub; change: Change }> = ({ sub, change }) => {
  const [word, setWord] = useState('');
  const [lang, setLang] = useState('english');
  const [type, setType] = useState('include');
  const [tried, setTried] = useState<Tried | null>(null);
  const [error, setError] = useState('');
  const tamil = /[஀-௿]/.test(word);
  const test = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(''); setTried(null);
    const r = await postChange('/api/categories/test', { word });
    if (r.ok) setTried(await r.json()); else setError(await detail(r));
  };
  return (
    <div className="space-y-2">
      <form onSubmit={test} className="flex flex-wrap items-end gap-2">
        <label className="text-xs font-semibold flex flex-col gap-1">New keyword<input required maxLength={50} className={input} value={word} placeholder="a word or short phrase" onChange={(e) => { setWord(e.target.value); setTried(null); }} /></label>
        <label className="text-xs font-semibold flex flex-col gap-1">Language
          <select className={input} value={tamil ? 'tamil' : lang} disabled={tamil} onChange={(e) => setLang(e.target.value)}>{Object.entries(LANG).map(([k, v]) => <option key={k} value={k} disabled={k === 'tamil' && !tamil}>{v}</option>)}</select>
        </label>
        <label className="text-xs font-semibold flex flex-col gap-1">Type
          <select className={input} value={type} onChange={(e) => setType(e.target.value)}><option value="include">Include: it is this problem</option><option value="exclude">Exclude: it is not this problem</option></select>
        </label>
        <button className={plain}>Test on stored posts</button>
      </form>
      {error && <p role="alert" className="text-xs text-[#B42318]">{error}</p>}
      {tried && (
        <div className="p-3 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-2 text-xs">
          <p className="text-[#14181F]"><strong>“{tried.word}” matches {tried.matches} of {tried.posts} posts</strong> from the last 7 days.{tried.matches > tried.examples.length && ` The newest ${tried.examples.length}:`}</p>
          {tried.warning && <p className="text-[#8a5a12] bg-[#FFF4E0] px-2 py-1.5">{tried.warning}</p>}
          <ul className="divide-y divide-[#DDE2E8]">
            {tried.examples.map((x, n) => (
              <li key={n} className="py-1.5">
                {x.url ? <a href={x.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]">{x.text}</a> : x.text}
                <span className="block text-[#5A6472]">{x.source}, {fmtTime(x.posted_at)} · now: {x.now}{x.incident_id ? ` (#${x.incident_id})` : ''}</span>
              </li>
            ))}
          </ul>
          <button className={strong} onClick={async () => { if (await change('add_keyword', { sub: sub.id, word, lang, type })) { setWord(''); setTried(null); } }}>Save the keyword</button>
        </div>
      )}
    </div>
  );
};

const Words: React.FC<{ sub: Sub; change: Change }> = ({ sub, change }) => {
  const [count, setCount] = useState<(Applied & { id: number }) | null>(null);
  const [editing, setEditing] = useState<Keyword | null>(null);
  const toast = useToast();
  const apply = async (id: number, confirm: boolean) => {
    const r = await postChange('/api/categories/apply', { id, confirm });
    if (!r.ok) return toast(await detail(r), 'error');
    const got: Applied = await r.json();
    if (got.done) { setCount(null); toast(`Done: ${got.check} to check, ${got.read_again} being read again`); } else setCount({ ...got, id });
  };
  const mine = sub.keywords.filter((k) => !k.is_default);
  const defaults = sub.keywords.filter((k) => k.is_default);
  return (
    <div className="px-3 pb-3 pt-1 space-y-3">
      <div>
        <h4 className="text-xs font-semibold text-[#14181F] mb-1">Default keywords <span className="font-normal text-[#5A6472]">click one to switch it off or on</span></h4>
        <div className="flex flex-wrap gap-1">
          {defaults.map((k) => (
            <button key={k.id} aria-pressed={k.enabled} title={LANG[k.lang]} onClick={() => change('switch_keyword', { id: k.id, enabled: !k.enabled })}
              className={`px-2 py-0.5 text-xs rounded-sm border ${k.enabled ? 'border-[#DDE2E8] bg-white text-[#14181F]' : 'border-dashed border-[#5A6472] bg-[#F3F5F8] text-[#5A6472] line-through'}`}>{k.word}</button>
          ))}
        </div>
      </div>
      {mine.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold text-[#14181F] mb-1">Added by staff</h4>
          <ul className="divide-y divide-[#DDE2E8] border-y border-[#DDE2E8]">
            {mine.map((k) => (
              <li key={k.id} className="py-1.5 text-xs">
                {editing?.id === k.id ? (
                  <form className="flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); if (await change('edit_keyword', { id: k.id, word: editing.word, lang: editing.lang, type: editing.type })) setEditing(null); }}>
                    <input aria-label="Keyword" autoFocus className={input} value={editing.word} onChange={(e) => setEditing({ ...editing, word: e.target.value })} />
                    <select aria-label="Type" className={input} value={editing.type} onChange={(e) => setEditing({ ...editing, type: e.target.value as Keyword['type'] })}><option value="include">Include</option><option value="exclude">Exclude</option></select>
                    <button className={strong}>Save</button><button type="button" className={plain} onClick={() => setEditing(null)}>Cancel</button>
                  </form>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`font-semibold ${k.enabled ? 'text-[#14181F]' : 'text-[#5A6472] line-through'}`}>{k.word}</span>
                    <span className="text-[#5A6472]">{LANG[k.lang]} · {k.type}{k.enabled ? '' : ' · off'}</span>
                    <span className="ml-auto flex items-center gap-1">
                      {k.enabled && <button className={plain} onClick={() => apply(k.id, false)}>Apply to stored posts</button>}
                      <button className={plain} onClick={() => change('switch_keyword', { id: k.id, enabled: !k.enabled })}>{k.enabled ? 'Switch off' : 'Switch on'}</button>
                      <button className={icon} aria-label={`Edit ${k.word}`} title="Edit" onClick={() => setEditing(k)}><Pencil className="w-3.5 h-3.5" /></button>
                      <button className={icon} aria-label={`Delete ${k.word}`} title="Delete" onClick={() => change('delete_keyword', { id: k.id })}><Trash2 className="w-3.5 h-3.5" /></button>
                    </span>
                  </div>
                )}
                {count?.id === k.id && (
                  <div className="mt-2 p-3 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-2">
                    <p>It matches {count.matches} posts of the last 7 days. This would mark <strong>{count.check} incident{count.check === 1 ? '' : 's'}</strong> for a person to check, and send <strong>{count.read_again} unused post{count.read_again === 1 ? '' : 's'}</strong> to the AI again ({count.ai_requests} request{count.ai_requests === 1 ? '' : 's'} of the free daily limit).
                      {count.left_out > 0 && ` ${count.left_out} more would be left out.`} Incidents that a reviewer decided stay as they are. This step cannot be undone here.</p>
                    <button className={strong} disabled={!count.check && !count.read_again} onClick={() => apply(k.id, true)}>Apply now</button>{' '}
                    <button className={plain} onClick={() => setCount(null)}>Cancel</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <AddKeyword sub={sub} change={change} />
    </div>
  );
};

/** Staff arrange the categories and the words that find them. Every change is kept in the history and can be undone. */
export const CategoriesPage: React.FC = () => {
  const { reload } = useCategories();
  const toast = useToast();
  const [data, setData] = useState<Data | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState('');
  const [form, setForm] = useState('');                       // which name form is open: "add", "add:<main>" or "name:<id>"
  const load = useCallback(() => getJSON<Data>('/api/categories').then((d) => { setData(d); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => { load(); }, [load]);

  const change: Change = async (op, body) => {
    const r = await postChange(`/api/categories/${op}`, { ...body, actor: getReviewer() });
    if (!r.ok) { toast(await detail(r), 'error'); return false; }
    const { changed, what } = await r.json();
    if (changed) toast(what);
    await load(); reload();
    return true;
  };

  const tools = (kind: 'main' | 'sub', x: Main | Sub, first: boolean, last: boolean, deletable: boolean) => (
    <span className="flex items-center shrink-0">
      <button className={icon} disabled={first} aria-label={`Move ${x.label} up`} title="Move up" onClick={() => change('move', { kind, id: x.id, by: -1 })}><ArrowUp className="w-3.5 h-3.5" /></button>
      <button className={icon} disabled={last} aria-label={`Move ${x.label} down`} title="Move down" onClick={() => change('move', { kind, id: x.id, by: 1 })}><ArrowDown className="w-3.5 h-3.5" /></button>
      <button className={icon} aria-label={`Rename ${x.label}`} title="Rename" onClick={() => setForm(`name:${x.id}`)}><Pencil className="w-3.5 h-3.5" /></button>
      <button className={icon} aria-label={`${x.hidden ? 'Show' : 'Hide'} ${x.label}`} title={x.hidden ? 'Show again' : 'Hide: it is not offered for new reports'} onClick={() => change('hide', { kind, id: x.id, hidden: !x.hidden })}>{x.hidden ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}</button>
      {deletable && <button className={icon} aria-label={`Delete ${x.label}`} title="Delete" onClick={() => change('delete', { kind, id: x.id })}><Trash2 className="w-3.5 h-3.5" /></button>}
    </span>
  );
  const s = data?.searches;

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1100px] mx-auto w-full">
      <div className="pb-3 border-b border-[#DDE2E8] flex flex-wrap sm:flex-nowrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Categories &amp; keywords</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">The kinds of problem and the words that find them. A new keyword is used from the next fetch. Every change can be undone below.</p>
        </div>
        <div className="flex gap-2 shrink-0">
          <button className={plain} onClick={() => { if (window.confirm('Bring back the default names, order and keywords? What staff added stays.')) change('restore_defaults', {}); }}>Restore defaults</button>
          <button className={`${strong} flex items-center gap-1`} onClick={() => setForm('add')}><Plus className="w-3.5 h-3.5" /> Add category</button>
        </div>
      </div>

      {failed && <p role="alert" className="text-sm text-[#B42318]">Could not load the categories. Is the server running?</p>}
      {!data && !failed && <p className="text-sm text-[#5A6472]">Loading…</p>}
      {form === 'add' && <NameForm button="Add category" onSave={(v) => change('add_main', v)} onClose={() => setForm('')} />}
      {s && (
        <p className="text-xs text-[#5A6472]">Each fetch makes {s.standard} standard news searches and {s.keyword} of at most {s.limit} for keywords added by staff.
          {s.waiting.length > 0 && <strong className="text-[#8a5a12]"> Not searched, because the limit is reached: {s.waiting.join(', ')}. They still sort the posts that arrive.</strong>}</p>
      )}

      {data?.mains.map((m, mi) => {
        const listed = data.mains.filter((x) => x.id !== NOWHERE);
        return (
          <section key={m.id} aria-label={m.label} className={`bg-white border border-[#DDE2E8] rounded-sm ${m.hidden ? 'opacity-70' : ''}`}>
            <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-[#DDE2E8]">
              <h2 className="text-base font-semibold text-[#14181F]">{m.label}</h2>
              <span className="text-xs text-[#5A6472]">{m.label_ta}{m.hidden && ' · hidden'}</span>
              {m.id !== NOWHERE ? (
                <span className="ml-auto flex items-center gap-2">
                  <button className={plain} onClick={() => setForm(`add:${m.id}`)}>Add subcategory</button>
                  {tools('main', m, mi === 0, mi === listed.length - 1, !m.is_default && !m.subs.some((x) => x.in_use))}
                </span>
              ) : <span className="ml-auto text-xs text-[#5A6472]">Problems that fit nowhere else, such as autos and cabs. Nothing is thrown away.</span>}
            </div>
            {form === `name:${m.id}` && <NameForm start={m} button="Save" onSave={(v) => change('rename', { kind: 'main', id: m.id, ...v })} onClose={() => setForm('')} />}
            {form === `add:${m.id}` && <NameForm button="Add subcategory" agencies={data.agencies} onSave={(v) => change('add_sub', { main: m.id, ...v })} onClose={() => setForm('')} />}
            {m.subs.length === 0 && <p className="px-3 py-2 text-xs text-[#5A6472]">No subcategories yet. Reports can only be filed here once there is one.</p>}
            <ul className="divide-y divide-[#DDE2E8]">
              {m.subs.map((x, n) => (
                <li key={x.id}>
                  <div className={`flex items-center gap-2 px-3 py-1 ${x.hidden ? 'opacity-70' : ''}`}>
                    <button aria-expanded={open === x.id} onClick={() => setOpen(open === x.id ? '' : x.id)} className="flex-1 min-w-0 flex items-center gap-1.5 text-left text-sm text-[#14181F] py-1">
                      {open === x.id ? <ChevronDown className="w-4 h-4 shrink-0 text-[#5A6472]" /> : <ChevronRight className="w-4 h-4 shrink-0 text-[#5A6472]" />}
                      <span className="truncate">{x.label}</span>
                      <span className="text-xs text-[#5A6472] truncate hidden md:inline">{x.hidden ? 'hidden · ' : ''}{x.authority} · {x.keywords.filter((k) => k.enabled).length} keywords · {x.stored} stored</span>
                    </button>
                    {m.id !== NOWHERE && tools('sub', x, n === 0, n === m.subs.length - 1, !x.is_default && !x.in_use)}
                  </div>
                  {form === `name:${x.id}` && <NameForm start={x} button="Save" onSave={(v) => change('rename', { kind: 'sub', id: x.id, ...v })} onClose={() => setForm('')} />}
                  {open === x.id && <Words sub={x} change={change} />}
                </li>
              ))}
            </ul>
          </section>
        );
      })}

      {data && (
        <section aria-label="History" className="bg-white border border-[#DDE2E8] rounded-sm">
          <h2 className="text-base font-semibold text-[#14181F] px-3 py-2 border-b border-[#DDE2E8]">History</h2>
          {data.history.length === 0 && <p className="px-3 py-2 text-xs text-[#5A6472]">No changes yet.</p>}
          <ul className="divide-y divide-[#DDE2E8]">
            {data.history.map((h) => (
              <li key={h.id} className="flex items-center gap-3 px-3 py-1.5 text-xs">
                <span className="text-[#5A6472] shrink-0">{fmtTime(h.at)}</span>
                <span className={`flex-1 min-w-0 ${h.undone ? 'line-through text-[#5A6472]' : 'text-[#14181F]'}`}>{h.what}</span>
                <span className="text-[#5A6472] shrink-0">{h.actor}</span>
                {h.undone ? <span className="text-[#5A6472]">Undone</span> : <button className={`${plain} flex items-center gap-1`} onClick={() => change('undo', { id: h.id })}><Undo2 className="w-3 h-3" /> Undo</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};
