import React, { useState } from 'react';
import { Incident, ClaimCheck } from '../../types/mobility';
import { DataLabelBadge } from '../ui/DataLabelBadge';
import {
  X,
  MapPin,
  Clock,
  ShieldCheck,
  History,
  ExternalLink,
  ChevronRight,
  Globe,
  Radio,
  Video,
  Newspaper,
  MessageSquare,
  CheckCircle2,
  XCircle,
  HelpCircle,
} from 'lucide-react';
import { getReviewer, reviewAction, setReviewer } from '../../api/LiveData';
import { VERIFICATION_LABEL, VERIFICATION_STYLE, ago, sourceName } from '../../api/adapter';

interface IncidentDetailDrawerProps {
  incident: Incident | null;
  onClose: () => void;
  onSelectRelatedIncident?: (id: string) => void;
  onChanged?: () => void;
}

type Tab = 'overview' | 'verification' | 'ai' | 'evidence' | 'related' | 'timeline';

const CLAIM_NAME: Record<ClaimCheck['claim'], string> = {
  issue: 'Issue',
  location: 'Place',
  time: 'Time',
  cause: 'Cause',
  service_impact: 'Service impact',
};

const CLAIM_STATUS: Record<ClaimCheck['status'], { label: string; cls: string; icon: React.ReactNode }> = {
  supported: { label: 'Supported', cls: 'text-[#278B7A] bg-[#278B7A]/10', icon: <CheckCircle2 className="w-4 h-4" /> },
  contradicted: { label: 'Contradicted', cls: 'text-[#C94F52] bg-[#C94F52]/10', icon: <XCircle className="w-4 h-4" /> },
  unverified: { label: 'Not verified', cls: 'text-[#61758A] bg-[#EDF2F5]', icon: <HelpCircle className="w-4 h-4" /> },
};

const platformIcon = (platform?: string) => {
  switch (platform) {
    case 'Reddit':
      return <MessageSquare className="w-4 h-4 text-[#FF4500]" />;
    case 'YouTube':
      return <Video className="w-4 h-4 text-[#FF0000]" />;
    case 'Google News':
      return <Newspaper className="w-4 h-4 text-[#21627F]" />;
    case 'TomTom':
      return <Radio className="w-4 h-4 text-[#278B7A]" />;
    default:
      return <Globe className="w-4 h-4 text-[#61758A]" />;
  }
};

export const IncidentDetailDrawer: React.FC<IncidentDetailDrawerProps> = ({ incident, onClose, onSelectRelatedIncident, onChanged }) => {
  const [activeTab, setActiveTab] = useState<Tab>('overview');
  const [reviewer, setReviewerState] = useState(getReviewer());
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  if (!incident) return null;
  const isCritical = incident.severity === 'CRITICAL';
  const supported = incident.claims.filter((c) => c.status === 'supported').length;

  const act = async (action: 'confirm' | 'reject' | 'resolve' | 'keep_pending') => {
    let reason = '';
    if (action === 'reject') {
      reason = window.prompt('Why is this incident being rejected? (required, recorded in the audit log)') ?? '';
      if (!reason.trim()) return;
    }
    setReviewer(reviewer);
    setBusy(true);
    const res = await reviewAction(incident.rawId, action, reason);
    setBusy(false);
    setMessage(res.message);
    if (res.ok) onChanged?.();
  };

  const tabs: { id: Tab; label: string }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'verification', label: `Verification (${supported}/${incident.claims.length})` },
    { id: 'ai', label: 'Automated reading' },
    { id: 'evidence', label: `Evidence (${incident.evidence.length})` },
    { id: 'related', label: `Related (${incident.relatedIncidents.length})` },
    { id: 'timeline', label: 'Timeline' },
  ];

  return (
    <div className="fixed inset-y-0 right-0 w-full max-w-2xl bg-[#FFFFFF] border-l border-[#DFE6EA] shadow-2xl z-50 flex flex-col overflow-hidden">
      <div className="p-4 lg:p-5 bg-[#FFFFFF] border-b border-[#DFE6EA] flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5 flex-wrap">
          <span className="font-mono text-sm font-bold text-[#21627F] bg-[#EDF2F5] px-2.5 py-1 rounded-md">#{incident.id}</span>
          <DataLabelBadge label={incident.dataOrigin} size="sm" />
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-md ${isCritical ? 'text-[#C94F52] bg-[#C94F52]/10' : 'text-[#D99535] bg-[#D99535]/10'}`}>
            {incident.severity}
          </span>
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-md ${VERIFICATION_STYLE[incident.verificationStatus]}`}>
            {VERIFICATION_LABEL[incident.verificationStatus]}
          </span>
        </div>
        <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-lg text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8] transition-colors">
          <X className="w-5 h-5" />
        </button>
      </div>

      <div className="p-5 lg:p-6 border-b border-[#DFE6EA] bg-[#FFFFFF] shrink-0">
        <span className="text-xs font-semibold text-[#21627F] uppercase tracking-wider block mb-1">{incident.category}</span>
        <h2 className="text-lg lg:text-xl font-bold text-[#183247] leading-snug">{incident.title}</h2>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2 text-sm text-[#61758A]">
          <span className="flex items-center gap-1.5 text-[#183247] font-semibold">
            <MapPin className="w-4 h-4 text-[#21627F]" />
            {incident.location}
          </span>
          {incident.authority && (
            <>
              <span>·</span>
              <span>{incident.zone}</span>
            </>
          )}
          <span>·</span>
          <span className="flex items-center gap-1">
            <Clock className="w-3.5 h-3.5" />
            First detected {incident.firstDetected} ({ago(incident.firstDetectedAt)})
          </span>
        </div>
      </div>

      <div className="flex items-center px-5 lg:px-6 bg-[#F5F7F8] border-b border-[#DFE6EA] gap-1 overflow-x-auto shrink-0 select-none">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`py-3 px-2.5 text-sm font-medium whitespace-nowrap border-b-2 transition-colors ${
              activeTab === tab.id ? 'text-[#21627F] border-[#21627F] font-bold' : 'text-[#61758A] border-transparent hover:text-[#183247]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto p-5 lg:p-6 space-y-6">
        {activeTab === 'overview' && (
          <div className="space-y-5">
            <div className="grid grid-cols-3 gap-3.5">
              <div className="p-4 bg-[#F5F7F8] border border-[#DFE6EA] rounded-xl">
                <span className="text-xs text-[#61758A] font-medium block">Priority</span>
                <span className="text-2xl font-bold text-[#183247] mt-1 block">
                  {incident.priorityScore}
                  <span className="text-xs font-normal text-[#61758A]">/100</span>
                </span>
              </div>
              <div className="p-4 bg-[#F5F7F8] border border-[#DFE6EA] rounded-xl">
                <span className="text-xs text-[#61758A] font-medium block">Verification confidence</span>
                <span className="text-2xl font-bold text-[#278B7A] mt-1 block">{incident.confidenceScore}%</span>
              </div>
              <div className="p-4 bg-[#F5F7F8] border border-[#DFE6EA] rounded-xl">
                <span className="text-xs text-[#61758A] font-medium block">Reports</span>
                <span className="text-2xl font-bold text-[#21627F] mt-1 block">{incident.relatedReportCount}</span>
                <span className="text-[11px] text-[#61758A]">{incident.independentCount} independent</span>
              </div>
            </div>

            <div className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl space-y-2 shadow-xs">
              <span className="text-sm font-bold text-[#183247]">Summary</span>
              <p className="text-sm md:text-base text-[#183247] leading-relaxed">{incident.aiInterpretation.extractedComplaint}</p>
            </div>

            <div className="p-4 lg:p-5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-xl space-y-2 text-sm">
              <span className="text-sm font-bold text-[#183247]">Why this status</span>
              <p className="text-[#183247]">{incident.verifyReason || 'Checking other sources…'}</p>
              <p className="text-xs text-[#61758A]">
                {incident.relatedReportCount} report{incident.relatedReportCount === 1 ? '' : 's'} from {incident.authorCount} author{incident.authorCount === 1 ? '' : 's'};
                {' '}{incident.independentCount} counted as independent. Copies and reposts are not counted as extra confirmation.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="p-3.5 border border-[#DFE6EA] rounded-xl">
                <span className="text-xs text-[#61758A] block">Current status</span>
                <strong className="text-[#183247] capitalize">{incident.statusLabel.replace('_', ' ')}</strong>
                {incident.freshness && <span className="text-xs text-[#61758A] block">{incident.freshness.label}, last report {ago(incident.lastSeenAt)}</span>}
              </div>
              <div className="p-3.5 border border-[#DFE6EA] rounded-xl">
                <span className="text-xs text-[#61758A] block">Impact</span>
                <strong className="text-[#183247] capitalize">{incident.impact?.level ?? 'not assessed'}</strong>
                {incident.impact && incident.impact.factors.length > 0 && <span className="text-xs text-[#61758A] block">{incident.impact.factors.join(', ')}</span>}
              </div>
              {incident.direction && (
                <div className="p-3.5 border border-[#DFE6EA] rounded-xl">
                  <span className="text-xs text-[#61758A] block">Direction</span>
                  <strong className="text-[#183247]">{incident.direction}</strong>
                </div>
              )}
              {incident.cause && (
                <div className="p-3.5 border border-[#DFE6EA] rounded-xl">
                  <span className="text-xs text-[#61758A] block">Stated cause</span>
                  <strong className="text-[#183247]">{incident.cause}</strong>
                </div>
              )}
              {incident.trendLabel && (
                <div className="p-3.5 border border-[#DFE6EA] rounded-xl">
                  <span className="text-xs text-[#61758A] block">Trend</span>
                  <strong className="text-[#183247] capitalize">{incident.trendLabel}</strong>
                </div>
              )}
              {incident.escalation && (
                <div className="p-3.5 border border-[#C94F52]/40 rounded-xl">
                  <span className="text-xs text-[#C94F52] block">Escalation</span>
                  <strong className="text-[#183247]">{incident.escalation}</strong>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'verification' && (
          <div className="space-y-4 text-sm">
            <p className="text-xs md:text-sm text-[#61758A]">
              The incident is split into claims. Each one is checked against the other sources. A post never supports its own claim.
              {incident.completeness != null && <> Evidence completeness: <strong className="text-[#183247]">{Math.round(incident.completeness * 100)}%</strong>.</>}
            </p>
            {incident.claims.length === 0 && <p className="p-5 text-center bg-[#F5F7F8] border border-[#DFE6EA] rounded-xl text-[#61758A]">Claim checks have not run yet for this incident.</p>}
            {incident.claims.map((c) => {
              const st = CLAIM_STATUS[c.status];
              return (
                <div key={c.claim} className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl space-y-2 shadow-xs">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-bold text-[#183247]">{CLAIM_NAME[c.claim]}</span>
                    <span className={`flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-md ${st.cls}`}>
                      {st.icon}
                      {st.label} · {Math.round(c.confidence * 100)}%
                    </span>
                  </div>
                  <p className="text-xs text-[#61758A] break-words">Claimed: “{c.claimed}”</p>
                  <p className="text-sm text-[#183247]">{c.note}</p>
                  {c.supporting.map((q, i) => (
                    <p key={`s${i}`} className="text-xs bg-[#278B7A]/5 border border-[#278B7A]/20 rounded-md p-2 text-[#183247]">
                      <strong className="text-[#278B7A]">Supported by {sourceName(q.source)}:</strong> “{q.quote || q.text.slice(0, 140)}”
                    </p>
                  ))}
                  {c.contradicting.map((q, i) => (
                    <p key={`c${i}`} className="text-xs bg-[#C94F52]/5 border border-[#C94F52]/20 rounded-md p-2 text-[#183247]">
                      <strong className="text-[#C94F52]">Contradicted by {sourceName(q.source)}:</strong> “{q.quote || q.text.slice(0, 140)}”
                    </p>
                  ))}
                </div>
              );
            })}
          </div>
        )}

        {activeTab === 'ai' && (
          <div className="space-y-5 text-sm">
            <div className="p-5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl space-y-4 shadow-xs">
              <div>
                <span className="text-sm font-bold text-[#183247] block mb-1">Report as received</span>
                <p className="text-sm md:text-base text-[#183247] bg-[#F5F7F8] p-4 rounded-lg leading-relaxed border border-[#DFE6EA]">
                  “{incident.evidence[0]?.sourceText ?? incident.aiInterpretation.extractedComplaint}”
                </p>
              </div>
              <div className="grid grid-cols-2 gap-4 pt-2">
                <div>
                  <span className="text-xs text-[#61758A] block">Detected language</span>
                  <span className="text-sm font-semibold text-[#183247]">{incident.aiInterpretation.detectedLanguage}</span>
                </div>
                <div>
                  <span className="text-xs text-[#61758A] block">Sentiment</span>
                  <span className="text-sm font-semibold text-[#183247]">{incident.aiInterpretation.infrastructureSentiment}</span>
                </div>
                <div>
                  <span className="text-xs text-[#61758A] block">Classification</span>
                  <span className="text-sm font-semibold text-[#183247]">{incident.aiInterpretation.classification}</span>
                </div>
                <div>
                  <span className="text-xs text-[#61758A] block">Location extracted</span>
                  <span className="text-sm font-semibold text-[#183247]">{incident.aiInterpretation.locationExtraction}</span>
                </div>
                <div className="col-span-2">
                  <span className="text-xs text-[#61758A] block">Duplicates merged</span>
                  <span className="text-sm font-semibold text-[#21627F]">
                    {incident.aiInterpretation.duplicateDetectionCount} copied or reposted post{incident.aiInterpretation.duplicateDetectionCount === 1 ? '' : 's'} merged into this record
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'evidence' && (
          <div className="space-y-4 text-sm">
            <p className="text-xs md:text-sm text-[#61758A]">Every post and feed record behind this incident, with a link to the original.</p>
            {incident.evidence.map((ev) => (
              <div key={ev.id} className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl space-y-3 shadow-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    {platformIcon(ev.sourcePlatform)}
                    <span className="font-bold text-sm text-[#183247] truncate">{ev.sourceName}</span>
                    <DataLabelBadge label={ev.dataOrigin} size="sm" />
                  </div>
                  <span className="text-xs text-[#61758A] shrink-0">{ev.publishedAt}</span>
                </div>
                <p className="text-sm text-[#183247] bg-[#F5F7F8] p-3.5 rounded-lg leading-relaxed italic border border-[#DFE6EA] break-words">“{ev.sourceText}”</p>
                {ev.imageUrl && <img src={ev.imageUrl} alt="Attached to the post" className="max-h-64 rounded-lg border border-[#DFE6EA] object-contain" loading="lazy" />}
                <div className="flex items-center justify-between text-xs pt-1 border-t border-[#DFE6EA] gap-2">
                  <span className="text-[#278B7A] font-semibold flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    {ev.verificationStatus}
                  </span>
                  {ev.sourceUrl && (
                    <a href={ev.sourceUrl} target="_blank" rel="noreferrer" className="text-[#21627F] hover:underline font-semibold flex items-center gap-1 shrink-0">
                      <span>Open original</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'related' && (
          <div className="space-y-3 text-sm">
            <p className="text-xs md:text-sm text-[#61758A]">Other active incidents within 1.5 km:</p>
            {incident.relatedIncidents.length > 0 ? (
              incident.relatedIncidents.map((rel) => (
                <div
                  key={rel.id}
                  onClick={() => onSelectRelatedIncident?.(rel.id)}
                  className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl hover:border-[#21627F] transition-all cursor-pointer flex items-center justify-between shadow-xs"
                >
                  <div>
                    <span className="font-mono text-xs text-[#21627F] font-bold">#{rel.id}</span>
                    <h3 className="font-bold text-sm md:text-base text-[#183247] mt-0.5">{rel.title}</h3>
                    <span className="text-xs text-[#61758A] mt-1 block">
                      {rel.locality} · ~{rel.distanceMeters} m away
                    </span>
                  </div>
                  <ChevronRight className="w-5 h-5 text-[#61758A]" />
                </div>
              ))
            ) : (
              <p className="text-sm text-[#61758A] p-6 text-center bg-[#F5F7F8] rounded-xl border border-[#DFE6EA]">No other active incidents nearby.</p>
            )}
          </div>
        )}

        {activeTab === 'timeline' && (
          <div className="space-y-5 text-sm">
            <h3 className="font-bold text-sm md:text-base text-[#183247] flex items-center gap-2">
              <History className="w-4 h-4 text-[#21627F]" />
              What happened, in order
            </h3>
            <div className="relative pl-6 space-y-6 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-[#DFE6EA]">
              {incident.timeline.map((item, idx) => (
                <div key={idx} className="relative">
                  <div className="absolute -left-6 top-1 w-3 h-3 rounded-full bg-[#21627F] ring-4 ring-[#FFFFFF]" />
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-[#183247]">{item.timestamp}</span>
                      <span className="text-xs text-[#61758A]">· {item.actor}</span>
                    </div>
                    <p className="text-sm text-[#61758A] mt-1 leading-relaxed break-words">{item.event}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Reviewer decision: the AI proposes, a person decides. Same endpoint and audit log as the classic review page. */}
      <div className="p-4 bg-[#FFFFFF] border-t border-[#DFE6EA] shrink-0 space-y-2">
        <div className="flex items-center justify-between gap-3 text-xs text-[#61758A]">
          <span>
            Review: <strong className="text-[#183247] capitalize">{incident.reviewStatus}</strong>
            {incident.reviewedBy ? ` by ${incident.reviewedBy}` : ''}
          </span>
          <input
            value={reviewer}
            onChange={(e) => setReviewerState(e.target.value)}
            onBlur={() => setReviewer(reviewer)}
            placeholder="Your name (required)"
            className="px-2.5 py-1.5 border border-[#DFE6EA] rounded-md text-xs w-44 outline-none focus:border-[#21627F]"
          />
        </div>
        <div className="flex items-center gap-2">
          <button disabled={busy} onClick={() => act('confirm')} className="flex-1 px-3 py-2 rounded-lg text-xs font-semibold bg-[#278B7A] text-white hover:opacity-90 disabled:opacity-50">
            Confirm
          </button>
          <button disabled={busy} onClick={() => act('resolve')} className="flex-1 px-3 py-2 rounded-lg text-xs font-semibold bg-[#21627F] text-white hover:opacity-90 disabled:opacity-50">
            Mark resolved
          </button>
          <button disabled={busy} onClick={() => act('keep_pending')} className="flex-1 px-3 py-2 rounded-lg text-xs font-semibold border border-[#DFE6EA] text-[#183247] hover:bg-[#F5F7F8] disabled:opacity-50">
            Keep pending
          </button>
          <button disabled={busy} onClick={() => act('reject')} className="flex-1 px-3 py-2 rounded-lg text-xs font-semibold bg-[#C94F52] text-white hover:opacity-90 disabled:opacity-50">
            Reject
          </button>
        </div>
        {message && <p className="text-xs text-[#61758A]">{message}</p>}
      </div>
    </div>
  );
};
