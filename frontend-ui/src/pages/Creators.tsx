import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
  campaignAPI,
  clearSessionMatchCache,
  getCachedMatchResponse,
  matchAPI,
  setCachedMatchResponse,
  shortlistAPI,
  type Campaign,
  type CreatorComparisonResponse,
  type DataConfidenceTier,
  type FeedbackItem,
  type FeedbackVerdict,
  type MatchResult,
  type ShortlistItem,
  type ShortlistStatus,
} from '../api/client';
import {
  GlassButton,
  GlassSegmentedControl,
  GlassSheet,
  GlassSubtle,
  GlassToolbar,
  SolidEditorial,
} from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';
import { GridIcon, InstagramIcon, SearchIcon, TableIcon, YouTubeIcon } from '../components/ui/Icons';
import { formatCurrency, getPreferences, type UserPreferences } from '../utils/preferences';
import './Creators.css';

interface CreatorsProps {
  campaignId: string | null;
  onSelectCampaign?: (id: string) => void;
}

const PAGE_SIZE = 10;

const FEEDBACK_REASONS = [
  { value: '', label: 'Optional reason...' },
  { value: 'niche_match', label: 'Strong niche alignment' },
  { value: 'audience_fit', label: 'Right audience profile' },
  { value: 'off_topic', label: 'Off-topic content' },
  { value: 'low_evidence', label: 'Insufficient profile evidence' },
  { value: 'wrong_platform', label: 'Platform mismatch' },
];

function formatCompactReach(count: number): string {
  if (count <= 0) return '—';
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${Math.round(count / 1_000)}k`;
  return String(count);
}

function PlatformBadge({ platform }: { platform: string }) {
  const isYt = platform.toLowerCase().includes('youtube');
  return (
    <span className="creator-plat">
      {isYt ? <YouTubeIcon /> : <InstagramIcon />}
      <span>{platform}</span>
    </span>
  );
}

function ConfidenceBadge({ tier, score }: { tier?: DataConfidenceTier | null; score?: number | null }) {
  if (!tier) return <span className="text-muted">—</span>;
  const cls =
    tier === 'High'
      ? 'lg-badge lg-badge-success'
      : tier === 'Medium'
        ? 'lg-badge lg-badge-lavender'
        : 'lg-badge lg-badge-neutral';
  return (
    <span className={cls} title={score != null ? `Evidence coverage: ${Math.round(score)}/100` : undefined}>
      {tier}
    </span>
  );
}

function BudgetStatusBadge({ creator }: { creator: MatchResult }) {
  if (!creator.pricing_available || creator.price_per_post == null) {
    return <span className="text-muted" aria-label="Pricing unavailable">—</span>;
  }
  if (creator.budget_fit === true) {
    return <span className="lg-badge lg-badge-success">Within budget</span>;
  }
  if (creator.budget_fit === false) {
    return <span className="lg-badge lg-badge-error">Over budget</span>;
  }
  return <span className="lg-badge lg-badge-neutral">Unassessed</span>;
}

export function Creators({ campaignId, onSelectCampaign }: CreatorsProps) {
  const navigate = useNavigate();
  const { state } = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [campaignsLoaded, setCampaignsLoaded] = useState(false);
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(campaignId);

  const activeCampaign = campaigns.find((item) => item.id === selectedCampaignId);
  const activeCurrency = activeCampaign?.currency;
  const activeRevision = activeCampaign?.revision;
  const matchRequest = useRef(0);
  const inFlightMatchKeyRef = useRef<string | null>(null);
  const matchingContextVersionRef = useRef<string | null>(null);
  const [creators, setCreators] = useState<MatchResult[]>([]);
  const [latestMatchRunId, setLatestMatchRunId] = useState<string | null>(null);
  const [algorithmVersion, setAlgorithmVersion] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<'all' | 'shortlist'>('all');
  const [search, setSearch] = useState(() => searchParams.get('q') || '');
  const [platformFilter, setPlatformFilter] = useState<'All' | 'YouTube' | 'Instagram'>('All');
  const [budgetFilter, setBudgetFilter] = useState<'all' | 'fit' | 'unknown' | 'over'>('all');
  const [sortBy, setSortBy] = useState<'fit' | 'relevance' | 'followers' | 'cpe' | 'authenticity'>('fit');
  const [layout, setLayout] = useState<'table' | 'grid'>('table');
  const [page, setPage] = useState(1);

  const [selectedCreator, setSelectedCreator] = useState<MatchResult | null>(null);
  const [shortlistItems, setShortlistItems] = useState<ShortlistItem[]>([]);
  const [shortlistBusyId, setShortlistBusyId] = useState<string | null>(null);
  const [drawerNotes, setDrawerNotes] = useState('');
  const [drawerStatus, setDrawerStatus] = useState<ShortlistStatus>('shortlisted');
  const [workflowNotice, setWorkflowNotice] = useState<string | null>(null);

  const [feedbackItems, setFeedbackItems] = useState<FeedbackItem[]>([]);
  const [feedbackReason, setFeedbackReason] = useState('');
  const [feedbackBusy, setFeedbackBusy] = useState(false);

  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareData, setCompareData] = useState<CreatorComparisonResponse | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);

  const [prefs, setPrefs] = useState<UserPreferences>(getPreferences());

  const shortlistByInfluencer = useMemo(() => {
    const map = new Map<string, ShortlistItem>();
    for (const item of shortlistItems) {
      map.set(item.influencer_id, item);
    }
    return map;
  }, [shortlistItems]);

  const feedbackByInfluencer = useMemo(() => {
    const map = new Map<string, FeedbackItem>();
    for (const fb of feedbackItems) {
      if (!map.has(fb.influencer_id)) {
        map.set(fb.influencer_id, fb);
      }
    }
    return map;
  }, [feedbackItems]);

  useEffect(() => {
    const onPref = (e: Event) => {
      const ce = e as CustomEvent<UserPreferences>;
      setPrefs(ce.detail || getPreferences());
    };
    window.addEventListener('preferencesUpdated', onPref);
    return () => window.removeEventListener('preferencesUpdated', onPref);
  }, []);

  useEffect(() => {
    campaignAPI
      .listWithContext()
      .then((payload) => {
        const list = payload.items || [];
        if (payload.matching_context_version !== undefined) {
          const nextCtx = payload.matching_context_version ?? null;
          if (nextCtx && matchingContextVersionRef.current && nextCtx !== matchingContextVersionRef.current) {
            clearSessionMatchCache();
          }
          matchingContextVersionRef.current = nextCtx;
        }
        setCampaigns(list);
        if (list.length > 0) {
          setSelectedCampaignId((prev) => {
            if (prev) return prev;
            onSelectCampaign?.(list[0].id);
            return list[0].id;
          });
        }
      })
      .catch(() => {
        // Handled when running match
      })
      .finally(() => {
        setCampaignsLoaded(true);
      });
  }, [onSelectCampaign]);

  useEffect(() => {
    if (campaignId) {
      setSelectedCampaignId(campaignId);
    }
  }, [campaignId]);

  useEffect(() => {
    const qParam = searchParams.get('q');
    if (qParam !== null) {
      setSearch(qParam);
      setPage(1);
    }
  }, [searchParams]);

  const loadWorkflowState = useCallback((id: string) => {
    setCompareIds([]);
    setCompareData(null);
    setCompareOpen(false);
    Promise.all([shortlistAPI.list(id, 100, 0), shortlistAPI.listFeedback(id, 100, 0)])
      .then(([slRes, fbRes]) => {
        setShortlistItems(slRes.items ?? []);
        setFeedbackItems(fbRes.items ?? []);
      })
      .catch(() => {
        setShortlistItems([]);
        setFeedbackItems([]);
      });
  }, []);

  const runMatch = useCallback((id: string, forceRefresh: boolean = false) => {
    const knownCtx = matchingContextVersionRef.current;
    const hasRevision = activeRevision !== undefined && activeRevision !== null;
    const cacheKey = hasRevision && knownCtx ? `${id}:r${activeRevision}:n${prefs.defaultResults}:ctx=${knownCtx}` : null;
    const requestKey = cacheKey ?? `${id}:uncached:n${prefs.defaultResults}`;
    if (!forceRefresh) {
      if (cacheKey) {
        const cached = getCachedMatchResponse(cacheKey);
        if (cached) {
          // A cached selection supersedes any outstanding request for the previous selection.
          ++matchRequest.current;
          inFlightMatchKeyRef.current = null;
          setSelectedCreator(null);
          setCreators(cached.results ?? []);
          setLatestMatchRunId(cached.match_run_id);
          setAlgorithmVersion(cached.ranking_algorithm_version ?? null);
          setError(null);
          setLoading(false);
          setPage(1);
          return;
        }
      }
      if (inFlightMatchKeyRef.current === requestKey) {
        return;
      }
    }

    inFlightMatchKeyRef.current = requestKey;
    const request = ++matchRequest.current;
    setCreators([]);
    setSelectedCreator(null);
    setLoading(true);
    setError(null);
    matchAPI
      .run(id, prefs.defaultResults)
      .then((res) => {
        // Obsolete responses must not change the active context or repopulate the cache.
        if (request !== matchRequest.current) return;
        const nextCtx = res.matching_context_version ?? null;
        if (nextCtx && matchingContextVersionRef.current && nextCtx !== matchingContextVersionRef.current) {
          clearSessionMatchCache();
        }
        if (nextCtx) {
          matchingContextVersionRef.current = nextCtx;
        }
        const resolvedCtx = nextCtx;
        if (hasRevision && resolvedCtx) {
          setCachedMatchResponse(
            `${id}:r${activeRevision}:n${prefs.defaultResults}:ctx=${resolvedCtx}`,
            res,
          );
        }
        setCreators(res.results ?? []);
        setLatestMatchRunId(res.match_run_id);
        setAlgorithmVersion(res.ranking_algorithm_version ?? null);
        setPage(1);
      })
      .catch((err: unknown) => {
        if (request !== matchRequest.current) return;
        setError(err instanceof Error ? err.message : 'Failed to load creator matches.');
        setCreators([]);
      })
      .finally(() => {
        if (request !== matchRequest.current) return;
        if (inFlightMatchKeyRef.current === requestKey) {
          inFlightMatchKeyRef.current = null;
        }
        setLoading(false);
      });
  }, [activeRevision, prefs.defaultResults]);

  useEffect(() => () => {
    // Ignore responses arriving after navigation or logout.
    ++matchRequest.current;
    inFlightMatchKeyRef.current = null;
  }, []);

  useEffect(() => {
    if (selectedCampaignId && campaignsLoaded) {
      runMatch(selectedCampaignId);
      loadWorkflowState(selectedCampaignId);
    }
  }, [selectedCampaignId, campaignsLoaded, runMatch, loadWorkflowState]);

  const openCreatorDetail = (creator: MatchResult) => {
    const sl = shortlistByInfluencer.get(creator.influencer_id);
    setDrawerNotes(sl?.notes ?? '');
    setDrawerStatus(sl?.status ?? 'shortlisted');
    setFeedbackReason(feedbackByInfluencer.get(creator.influencer_id)?.reason_code ?? '');
    setWorkflowNotice(null);

    const canTransition =
      typeof document !== 'undefined' &&
      'startViewTransition' in document &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches &&
      document.documentElement.dataset.motion !== 'reduced';

    if (canTransition) {
      (document as Document & { startViewTransition: (cb: () => void) => void }).startViewTransition(() => {
        flushSync(() => setSelectedCreator(creator));
      });
    } else {
      setSelectedCreator(creator);
    }
  };

  const closeCreatorDetail = () => {
    setSelectedCreator(null);
    setWorkflowNotice(null);
  };

  const toggleShortlist = async (influencerId: string) => {
    if (!selectedCampaignId) return;
    setShortlistBusyId(influencerId);
    setWorkflowNotice(null);
    try {
      const existing = shortlistByInfluencer.get(influencerId);
      if (existing) {
        await shortlistAPI.remove(selectedCampaignId, existing.id);
        setShortlistItems((prev) => prev.filter((item) => item.id !== existing.id));
        if (selectedCreator?.influencer_id === influencerId) {
          setDrawerNotes('');
          setDrawerStatus('shortlisted');
        }
        setWorkflowNotice('Removed from campaign shortlist.');
      } else {
        const created = await shortlistAPI.add(selectedCampaignId, {
          influencer_id: influencerId,
          status: 'shortlisted',
        });
        setShortlistItems((prev) => [created, ...prev.filter((item) => item.influencer_id !== influencerId)]);
        setWorkflowNotice('Saved to campaign shortlist.');
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to update shortlist.');
    } finally {
      setShortlistBusyId(null);
    }
  };

  const saveShortlistDetails = async (clearNotes: boolean = false) => {
    if (!selectedCampaignId || !selectedCreator) return;
    setShortlistBusyId(selectedCreator.influencer_id);
    setWorkflowNotice(null);
    try {
      const nextNotes = clearNotes ? null : (drawerNotes.trim() || null);
      const existing = shortlistByInfluencer.get(selectedCreator.influencer_id);
      let updated: ShortlistItem;
      if (existing) {
        updated = await shortlistAPI.update(selectedCampaignId, existing.id, {
          status: drawerStatus,
          notes: nextNotes,
        });
      } else {
        updated = await shortlistAPI.add(selectedCampaignId, {
          influencer_id: selectedCreator.influencer_id,
          status: drawerStatus,
          notes: nextNotes,
        });
      }
      setShortlistItems((prev) => [updated, ...prev.filter((item) => item.id !== updated.id)]);
      if (clearNotes) setDrawerNotes('');
      setWorkflowNotice(clearNotes ? 'Shortlist note cleared.' : 'Shortlist status & notes saved.');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to save shortlist note.');
    } finally {
      setShortlistBusyId(null);
    }
  };

  const handleFeedback = async (verdict: FeedbackVerdict) => {
    if (!selectedCampaignId || !selectedCreator) return;
    setFeedbackBusy(true);
    setWorkflowNotice(null);
    try {
      const saved = await shortlistAPI.submitFeedback(selectedCampaignId, {
        influencer_id: selectedCreator.influencer_id,
        match_run_id: latestMatchRunId,
        verdict,
        reason_code: feedbackReason || null,
      });
      setFeedbackItems((prev) => [saved, ...prev]);
      setWorkflowNotice(`Saved feedback: ${verdict === 'relevant' ? 'Relevant' : 'Not a fit'}.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to submit feedback.');
    } finally {
      setFeedbackBusy(false);
    }
  };

  const toggleCompare = (influencerId: string) => {
    setCompareIds((prev) => {
      if (prev.includes(influencerId)) {
        return prev.filter((id) => id !== influencerId);
      }
      if (prev.length >= 4) return prev;
      return [...prev, influencerId];
    });
  };

  const openComparison = async () => {
    if (!selectedCampaignId || compareIds.length < 2) return;
    setSelectedCreator(null);
    setCompareOpen(true);
    setCompareLoading(true);
    setCompareError(null);
    try {
      const res = await shortlistAPI.compare(selectedCampaignId, compareIds);
      setCompareData(res);
    } catch (err: unknown) {
      setCompareError(err instanceof Error ? err.message : 'Unable to load creator comparison.');
      setCompareData(null);
    } finally {
      setCompareLoading(false);
    }
  };

  const filteredCreators = useMemo(() => {
    const q = search.trim().toLowerCase();
    return creators
      .filter((c) => {
        if (viewMode === 'shortlist' && !shortlistByInfluencer.has(c.influencer_id)) return false;
        if (c.platform.toLowerCase() === 'instagram' && !prefs.prefInstagram) return false;
        if (c.platform.toLowerCase() === 'youtube' && !prefs.prefYoutube) return false;
        if (platformFilter !== 'All' && c.platform.toLowerCase() !== platformFilter.toLowerCase()) return false;
        if (budgetFilter === 'fit' && c.budget_fit !== true) return false;
        if (budgetFilter === 'over' && c.budget_fit !== false) return false;
        if (budgetFilter === 'unknown' && c.budget_fit !== null) return false;
        if (q && !c.username.toLowerCase().includes(q) && !c.platform.toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'relevance') return (b.relevance_score ?? b.semantic_score) - (a.relevance_score ?? a.semantic_score);
        if (sortBy === 'followers') return b.follower_count - a.follower_count;
        if (sortBy === 'authenticity') return (b.authenticity_score ?? -1) - (a.authenticity_score ?? -1);
        if (sortBy === 'cpe') return (a.cpe ?? Number.MAX_VALUE) - (b.cpe ?? Number.MAX_VALUE);
        return a.rank - b.rank;
      });
  }, [creators, viewMode, shortlistByInfluencer, prefs.prefInstagram, prefs.prefYoutube, platformFilter, budgetFilter, search, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filteredCreators.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedCreators = filteredCreators.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const avgRelevance = filteredCreators.length
    ? Math.round(
        filteredCreators.reduce((s, c) => s + (c.relevance_score ?? c.semantic_score), 0) / filteredCreators.length,
      )
    : 0;
  const combinedAudience = filteredCreators.reduce((sum, creator) => sum + creator.follower_count, 0);
  const knownPrices = creators.filter((creator) => creator.pricing_available).length;
  const showCost = creators.some((creator) => creator.cpe != null);

  return (
    <div className="creators-page">
      {state?.campaignSaved && <p role="status">{state.campaignSaved}</p>}
      <header className="creators-header">
        <div>
          <h1 className="text-headline-lg">Discover Creators</h1>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
            Evaluate relevance, evidence coverage, persistent campaign shortlists, and side-by-side comparisons.
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', maxWidth: '100%', minWidth: 0 }}>
          {campaigns.length > 0 && (
            <select
              className="lg-select creators-select creators-campaign-select"
              aria-label="Select campaign brief"
              value={selectedCampaignId ?? ''}
              onChange={(e) => {
                const next = e.target.value || null;
                setSelectedCampaignId(next);
                if (next) onSelectCampaign?.(next);
              }}
            >
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.niche}
                </option>
              ))}
            </select>
          )}
          <GlassButton variant="glass" disabled={!selectedCampaignId} onClick={() => navigate(`/briefs/${selectedCampaignId}/edit`)}>
            Edit Brief
          </GlassButton>
          <GlassButton
            variant="primary"
            isLoading={loading}
            disabled={!selectedCampaignId || loading}
            onClick={() => selectedCampaignId && runMatch(selectedCampaignId, true)}
          >
            Refresh Matches
          </GlassButton>
        </div>
      </header>

      {error && (
        <div className="lg-alert lg-alert-error" role="alert">
          <span>{error}</span>
          <GlassButton
            variant="glass"
            size="sm"
            disabled={loading}
            onClick={() => selectedCampaignId && runMatch(selectedCampaignId, true)}
          >
            Retry
          </GlassButton>
        </div>
      )}

      {!selectedCampaignId && !loading ? (
        <SolidEditorial className="creators-empty">
          <HairlineIllustration variant="empty" />
          <h2 className="text-headline-md">No campaign brief selected</h2>
          <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
            Create a campaign brief first so MatchInfluence can rank relevant YouTube and Instagram creators.
          </p>
          <GlassButton variant="primary" onClick={() => navigate('/')}>
            Shape a Brief
          </GlassButton>
        </SolidEditorial>
      ) : (
        <>
          {activeCampaign && (
            <p className="creators-campaign-context text-body-sm">
              <strong>{activeCampaign.niche}</strong> · Rev {activeCampaign.revision} · Budget {formatCurrency(activeCampaign.budget, activeCurrency)}
              {algorithmVersion ? ` · Ranking: ${algorithmVersion}` : ''}
            </p>
          )}
          <dl className="creator-summary" aria-label="Matching summary">
            <div><dt>Matches shown</dt><dd>{filteredCreators.length}</dd></div>
            <div><dt>Average relevance</dt><dd>{filteredCreators.length ? `${avgRelevance}/100` : '—'}</dd></div>
            <div><dt>Audience proxy</dt><dd>{combinedAudience ? formatCompactReach(combinedAudience) : '—'}</dd></div>
            <div><dt>Saved shortlist</dt><dd>{shortlistItems.length}</dd></div>
          </dl>
          {!loading && creators.length > 0 && (
            <p className="text-body-sm text-muted creator-coverage">
              {creators.length < 15 ? 'Catalogue coverage limits the number of qualified recommendations. ' : ''}
              {knownPrices === 0 ? 'Verified commercial rates are unavailable for these creators. ' : ''}
              Audience counts are non-deduplicated follower/subscriber proxies.
            </p>
          )}

          <GlassToolbar>
            <div className="creators-toolbar-group" style={{ flex: '1 1 320px' }}>
              <div className="creators-search-wrap">
                <SearchIcon />
                <input
                  type="search"
                  className="lg-input"
                  placeholder="Search creator handle..."
                  aria-label="Search creators"
                  value={search}
                  onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                />
              </div>
              <select
                className="lg-select creators-select"
                aria-label="Filter by budget status"
                value={budgetFilter}
                onChange={(e) => { setBudgetFilter(e.target.value as typeof budgetFilter); setPage(1); }}
              >
                <option value="all">All budget statuses</option>
                <option value="fit">Within budget</option>
                <option value="unknown">Pricing unavailable</option>
                <option value="over">Over budget</option>
              </select>
              <select
                className="lg-select creators-select"
                aria-label="Sort creators"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              >
                <option value="fit">Sort: Recommended</option>
                <option value="relevance">Sort: Brief relevance</option>
                <option value="followers">Sort: Audience proxy</option>
                <option value="cpe">Sort: Lowest est. CPE</option>
                <option value="authenticity">Sort: Authenticity signal</option>
              </select>
            </div>

            <div className="creators-toolbar-group">
              {compareIds.length >= 2 && (
                <GlassButton variant="primary" size="sm" onClick={openComparison}>
                  Compare ({compareIds.length}/4)
                </GlassButton>
              )}
              <GlassSegmentedControl
                ariaLabel="Switch creator layout"
                value={layout}
                onChange={setLayout}
                options={[
                  { value: 'table', label: 'Table', icon: <TableIcon style={{ width: 14, height: 14 }} /> },
                  { value: 'grid', label: 'Grid', icon: <GridIcon style={{ width: 14, height: 14 }} /> },
                ]}
              />
            </div>
          </GlassToolbar>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <GlassSegmentedControl
                ariaLabel="Filter by shortlist view"
                value={viewMode}
                onChange={(v) => { setViewMode(v); setPage(1); }}
                options={[
                  { value: 'all', label: `All Matches (${creators.length})` },
                  { value: 'shortlist', label: `Shortlisted (${shortlistItems.length})` },
                ]}
              />
              <GlassSegmentedControl
                ariaLabel="Filter by platform"
                value={platformFilter}
                onChange={(plat) => { setPlatformFilter(plat); setPage(1); }}
                options={[
                  { value: 'All', label: 'All platforms' },
                  { value: 'YouTube', label: 'YouTube', icon: <YouTubeIcon style={{ width: 14, height: 14 }} /> },
                  { value: 'Instagram', label: 'Instagram', icon: <InstagramIcon style={{ width: 14, height: 14 }} /> },
                ]}
              />
            </div>
            <span className="text-muted" style={{ fontSize: '0.76rem' }}>
              Shortlists, notes, and feedback are saved to your campaign account.
              {compareIds.length === 1 ? ' Select 1 more creator to compare.' : ''}
            </span>
          </div>

          {loading ? (
            <SolidEditorial style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }} aria-live="polite">
              {[1, 2, 3, 4].map((i) => (
                <div key={i} className="lg-skeleton" style={{ height: 52 }} />
              ))}
            </SolidEditorial>
          ) : pagedCreators.length === 0 ? (
            <SolidEditorial className="creators-empty">
              <HairlineIllustration variant="empty" />
              <h2 className="text-headline-md">
                {viewMode === 'shortlist'
                  ? 'No shortlisted creators yet'
                  : creators.length
                    ? 'No creators match the current filters'
                    : 'No recommendations for this brief'}
              </h2>
              <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
                {viewMode === 'shortlist'
                  ? 'Save creators from All Matches to track notes, approval status, and side-by-side comparisons.'
                  : creators.length
                    ? 'Clear the filters to see all recommendations for this brief.'
                    : 'The catalogue has limited evidence for these requirements. Revise your brief and try again.'}
              </p>
              {(creators.length > 0 || viewMode === 'shortlist') && (
                <GlassButton
                  variant="lavender"
                  onClick={() => {
                    setViewMode('all');
                    setSearch('');
                    setPlatformFilter('All');
                    setBudgetFilter('all');
                    setPage(1);
                    if (searchParams.has('q')) {
                      const next = new URLSearchParams(searchParams);
                      next.delete('q');
                      setSearchParams(next, { replace: true });
                    }
                  }}
                >
                  Show All Matches
                </GlassButton>
              )}
            </SolidEditorial>
          ) : layout === 'table' ? (
            <SolidEditorial className="creators-table-wrap">
              <table className="creators-table">
                <thead>
                  <tr>
                    <th style={{ width: 38 }} aria-label="Compare selection">Cmp</th>
                    <th>Creator</th>
                    <th>Relevance</th>
                    <th>Evidence</th>
                    <th className="num">Followers</th>
                    {showCost && <th className="num">Est. CPE</th>}
                    <th>Budget Fit</th>
                    <th style={{ textAlign: 'right' }}>Shortlist</th>
                  </tr>
                </thead>
                <tbody>
                  {pagedCreators.map((c) => {
                    const slItem = shortlistByInfluencer.get(c.influencer_id);
                    const isSaved = Boolean(slItem);
                    const isSelected = selectedCreator?.influencer_id === c.influencer_id;
                    const isCompared = compareIds.includes(c.influencer_id);
                    const relScore = Math.round(c.relevance_score ?? c.semantic_score);
                    return (
                      <tr
                        key={c.influencer_id}
                        data-selected={isSelected ? 'true' : undefined}
                        onClick={() => openCreatorDetail(c)}
                      >
                        <td onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            className="compare-checkbox"
                            aria-label={`Select @${c.username.replace('@', '')} for comparison`}
                            checked={isCompared}
                            disabled={!isCompared && compareIds.length >= 4}
                            onChange={() => toggleCompare(c.influencer_id)}
                          />
                        </td>
                        <td>
                          <div className="creator-id-cell">
                            <div className="creator-avatar">{c.username.replace('@', '').slice(0, 2).toUpperCase()}</div>
                            <div>
                              <button
                                className="creator-handle creator-detail-button"
                                type="button"
                                onClick={(event) => {
                                  event.stopPropagation();
                                  openCreatorDetail(c);
                                }}
                              >
                                @{c.username.replace('@', '')}
                              </button>
                              <PlatformBadge platform={c.platform} />
                            </div>
                          </div>
                        </td>
                        <td>
                          <span className="score-inline">
                            <span className="score-track">
                              <span className="score-fill" style={{ width: `${Math.min(100, Math.max(0, relScore))}%` }} />
                            </span>
                            {relScore}
                          </span>
                        </td>
                        <td>
                          <ConfidenceBadge tier={c.data_confidence_tier} score={c.data_confidence} />
                        </td>
                        <td className="num">{formatCompactReach(c.follower_count)}</td>
                        {showCost && <td className="num">{c.cpe != null ? formatCurrency(c.cpe, activeCurrency) : '—'}</td>}
                        <td><BudgetStatusBadge creator={c} /></td>
                        <td style={{ textAlign: 'right' }}>
                          <GlassButton
                            variant={isSaved ? 'primary' : 'glass'}
                            aria-pressed={isSaved}
                            size="sm"
                            disabled={shortlistBusyId === c.influencer_id}
                            onClick={(e) => {
                              e.stopPropagation();
                              void toggleShortlist(c.influencer_id);
                            }}
                          >
                            {isSaved ? (slItem?.status === 'approved' ? 'Approved' : 'Shortlisted') : 'Shortlist'}
                          </GlassButton>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </SolidEditorial>
          ) : (
            <div className="creators-grid">
              {pagedCreators.map((c) => {
                const slItem = shortlistByInfluencer.get(c.influencer_id);
                const isSaved = Boolean(slItem);
                const isSelected = selectedCreator?.influencer_id === c.influencer_id;
                const isCompared = compareIds.includes(c.influencer_id);
                const relScore = Math.round(c.relevance_score ?? c.semantic_score);
                return (
                  <SolidEditorial
                    key={c.influencer_id}
                    className="creator-card"
                    data-selected={isSelected ? 'true' : undefined}
                    onClick={() => openCreatorDetail(c)}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                      <div className="creator-id-cell">
                        <div className="creator-avatar">{c.username.replace('@', '').slice(0, 2).toUpperCase()}</div>
                        <div>
                          <button
                            className="creator-handle creator-detail-button"
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation();
                              openCreatorDetail(c);
                            }}
                          >
                            @{c.username.replace('@', '')}
                          </button>
                          <PlatformBadge platform={c.platform} />
                        </div>
                      </div>
                      <span className="lg-badge lg-badge-lavender mono">{relScore} rel</span>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        <ConfidenceBadge tier={c.data_confidence_tier} score={c.data_confidence} />
                        <BudgetStatusBadge creator={c} />
                      </div>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }} onClick={(e) => e.stopPropagation()}>
                        <label className="compare-pill">
                          <input
                            type="checkbox"
                            checked={isCompared}
                            disabled={!isCompared && compareIds.length >= 4}
                            onChange={() => toggleCompare(c.influencer_id)}
                          />
                          <span>Compare</span>
                        </label>
                        <GlassButton
                          variant={isSaved ? 'primary' : 'glass'}
                          aria-pressed={isSaved}
                          size="sm"
                          disabled={shortlistBusyId === c.influencer_id}
                          onClick={() => void toggleShortlist(c.influencer_id)}
                        >
                          {isSaved ? 'Shortlisted' : 'Shortlist'}
                        </GlassButton>
                      </div>
                    </div>

                    <div className="creator-card-metrics">
                      <div>
                        <div className="ccm-label">Followers</div>
                        <div className="ccm-val">{formatCompactReach(c.follower_count)}</div>
                      </div>
                      <div>
                        <div className="ccm-label">Match Score</div>
                        <div className="ccm-val">{Math.round(c.composite_score)}/100</div>
                      </div>
                      {showCost && (
                        <div>
                          <div className="ccm-label">Est. CPE</div>
                          <div className="ccm-val">{c.cpe != null ? formatCurrency(c.cpe, activeCurrency) : '—'}</div>
                        </div>
                      )}
                    </div>
                  </SolidEditorial>
                );
              })}
            </div>
          )}

          {totalPages > 1 && (
            <GlassSubtle className="creators-pagination">
              <span className="text-body-sm text-muted">
                Page {safePage} of {totalPages} ({filteredCreators.length} creators)
              </span>
              <div style={{ display: 'flex', gap: 8 }}>
                <GlassButton
                  variant="glass"
                  size="sm"
                  disabled={safePage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </GlassButton>
                <GlassButton
                  variant="glass"
                  size="sm"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  Next
                </GlassButton>
              </div>
            </GlassSubtle>
          )}
        </>
      )}

      {/* Signature Creator Detail Drawer / Mobile Sheet */}
      <GlassSheet
        open={Boolean(selectedCreator)}
        onClose={closeCreatorDetail}
        title={selectedCreator ? `@${selectedCreator.username.replace('@', '')}` : ''}
        subtitle={selectedCreator ? `${selectedCreator.platform} · Rank #${selectedCreator.rank}` : undefined}
        footer={
          selectedCreator ? (
            <>
              <span className="text-muted" style={{ fontSize: '0.78rem' }}>
                {shortlistByInfluencer.has(selectedCreator.influencer_id)
                  ? `Saved (${shortlistByInfluencer.get(selectedCreator.influencer_id)?.status})`
                  : 'Not yet shortlisted'}
              </span>
              <GlassButton
                variant={shortlistByInfluencer.has(selectedCreator.influencer_id) ? 'lavender' : 'primary'}
                disabled={shortlistBusyId === selectedCreator.influencer_id}
                onClick={() => void toggleShortlist(selectedCreator.influencer_id)}
              >
                {shortlistByInfluencer.has(selectedCreator.influencer_id) ? 'Remove from Shortlist' : 'Add to Shortlist'}
              </GlassButton>
            </>
          ) : null
        }
      >
        {selectedCreator && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {workflowNotice && (
              <div className="lg-alert lg-alert-success" role="status">
                {workflowNotice}
              </div>
            )}

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <BudgetStatusBadge creator={selectedCreator} />
              <span className="lg-badge lg-badge-lavender mono">
                Relevance {Math.round(selectedCreator.relevance_score ?? selectedCreator.semantic_score)} / 100
              </span>
              <ConfidenceBadge tier={selectedCreator.data_confidence_tier} score={selectedCreator.data_confidence} />
              {selectedCreator.pricing_available && selectedCreator.price_per_post != null && (
                <span className="lg-badge lg-badge-oatmeal mono">
                  Rate {formatCurrency(selectedCreator.price_per_post, selectedCreator.price_currency)}
                </span>
              )}
            </div>

            <div
              className="creator-card-metrics"
              style={{
                padding: 14,
                background: 'var(--color-surface-container-low)',
                border: '1px solid var(--color-border-hairline)',
                borderRadius: 'var(--radius-md)',
              }}
            >
              <div>
                <div className="ccm-label">Followers (Proxy)</div>
                <div className="ccm-val">{selectedCreator.follower_count > 0 ? selectedCreator.follower_count.toLocaleString() : '—'}</div>
              </div>
              <div>
                <div className="ccm-label">Engagement Rate</div>
                <div className="ccm-val">
                  {selectedCreator.engagement_available && selectedCreator.engagement_rate != null
                    ? `${selectedCreator.engagement_rate.toFixed(2)}%`
                    : 'Unavailable'}
                </div>
              </div>
              <div>
                <div className="ccm-label">Evidence Score</div>
                <div className="ccm-val">
                  {selectedCreator.data_confidence != null ? `${Math.round(selectedCreator.data_confidence)}/100` : '—'}
                </div>
              </div>
            </div>

            {selectedCreator.recommendation_evidence && selectedCreator.recommendation_evidence.length > 0 && (
              <div>
                <h3 className="text-headline-sm" style={{ marginBottom: 8 }}>Supporting Evidence</h3>
                <ul className="drawer-evidence-list">
                  {selectedCreator.recommendation_evidence.map((ev, i) => (
                    <li key={i} className="text-body-sm">{ev}</li>
                  ))}
                </ul>
              </div>
            )}

            {selectedCreator.data_quality_reasons && selectedCreator.data_quality_reasons.length > 0 && (
              <div>
                <h3 className="text-headline-sm" style={{ marginBottom: 8 }}>Data Coverage Notes</h3>
                <ul className="drawer-evidence-list text-muted">
                  {selectedCreator.data_quality_reasons.map((r, i) => (
                    <li key={i} className="text-body-sm">{r}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* Persistent Campaign Shortlist Status & Notes */}
            <div className="drawer-workflow-card">
              <h3 className="text-headline-sm" style={{ marginBottom: 10 }}>Campaign Shortlist & Notes</h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <label className="text-body-sm" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <span className="text-muted">Shortlist status</span>
                  <select
                    className="lg-select"
                    aria-label="Shortlist status"
                    value={drawerStatus}
                    onChange={(e) => setDrawerStatus(e.target.value as ShortlistStatus)}
                  >
                    <option value="shortlisted">Shortlisted</option>
                    <option value="reviewing">Reviewing</option>
                    <option value="approved">Approved</option>
                    <option value="rejected">Rejected</option>
                  </select>
                </label>
                <label className="text-body-sm" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <span className="text-muted">Campaign note</span>
                  <textarea
                    className="lg-input"
                    rows={3}
                    maxLength={2000}
                    placeholder="Record outreach notes, deliverable fit, or rate negotiation details..."
                    aria-label="Campaign shortlist note"
                    value={drawerNotes}
                    onChange={(e) => setDrawerNotes(e.target.value)}
                  />
                </label>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <GlassButton
                    variant="primary"
                    size="sm"
                    disabled={shortlistBusyId === selectedCreator.influencer_id}
                    onClick={() => void saveShortlistDetails(false)}
                  >
                    Save Note & Status
                  </GlassButton>
                  <GlassButton
                    variant="glass"
                    size="sm"
                    disabled={shortlistBusyId === selectedCreator.influencer_id || !shortlistByInfluencer.get(selectedCreator.influencer_id)?.notes}
                    onClick={() => void saveShortlistDetails(true)}
                  >
                    Clear Note
                  </GlassButton>
                </div>
              </div>
            </div>

            {/* Recommendation Feedback */}
            <div className="drawer-workflow-card">
              <h3 className="text-headline-sm" style={{ marginBottom: 8 }}>Recommendation Feedback</h3>
              {feedbackByInfluencer.has(selectedCreator.influencer_id) && (
                <p className="text-body-sm text-muted" style={{ marginBottom: 8 }}>
                  Last feedback:{' '}
                  <strong>
                    {feedbackByInfluencer.get(selectedCreator.influencer_id)?.verdict === 'relevant'
                      ? 'Relevant'
                      : 'Not a fit'}
                  </strong>
                </p>
              )}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <select
                  className="lg-select"
                  aria-label="Feedback reason"
                  value={feedbackReason}
                  onChange={(e) => setFeedbackReason(e.target.value)}
                >
                  {FEEDBACK_REASONS.map((r) => (
                    <option key={r.value} value={r.value}>{r.label}</option>
                  ))}
                </select>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <GlassButton
                    variant="lavender"
                    size="sm"
                    disabled={feedbackBusy}
                    onClick={() => void handleFeedback('relevant')}
                  >
                    Mark Relevant
                  </GlassButton>
                  <GlassButton
                    variant="glass"
                    size="sm"
                    disabled={feedbackBusy}
                    onClick={() => void handleFeedback('not_a_fit')}
                  >
                    Not a Fit
                  </GlassButton>
                </div>
              </div>
            </div>

            {selectedCreator.explanation && (
              <div>
                <h3 className="text-headline-sm" style={{ marginBottom: 6 }}>Why this creator matched</h3>
                <p className="text-body-sm text-muted">{selectedCreator.explanation}</p>
                <p className="text-body-sm text-muted">
                  {selectedCreator.explanation_source === 'gemini' ? 'Gemini explanation' : 'Based on catalog and campaign data'}
                </p>
              </div>
            )}
          </div>
        )}
      </GlassSheet>

      {/* Side-by-Side Creator Comparison Sheet (2–4 Creators) */}
      <GlassSheet
        open={compareOpen}
        onClose={() => setCompareOpen(false)}
        title="Compare Creators"
        subtitle={
          compareData
            ? `${compareData.compared_count} creators · Campaign Revision ${compareData.campaign_revision}`
            : `Comparing ${compareIds.length} selected creators`
        }
        footer={
          <GlassButton variant="glass" onClick={() => setCompareOpen(false)}>
            Close Comparison
          </GlassButton>
        }
      >
        {compareLoading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} aria-live="polite">
            <div className="lg-skeleton" style={{ height: 48 }} />
            <div className="lg-skeleton" style={{ height: 120 }} />
          </div>
        ) : compareError ? (
          <div className="lg-alert lg-alert-error" role="alert">{compareError}</div>
        ) : compareData ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {!compareData.budget_optimizer_available && compareData.budget_optimizer_disabled_reason && (
              <div className="lg-alert lg-alert-info" role="note">
                <strong>Budget Optimizer Disabled:</strong> {compareData.budget_optimizer_disabled_reason}
              </div>
            )}

            <div className="compare-cards-grid">
              {compareData.creators.map((item) => (
                <SolidEditorial key={item.influencer_id} className="compare-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <strong>@{item.username.replace('@', '')}</strong>
                    <PlatformBadge platform={item.platform} />
                  </div>
                  <dl className="compare-kv">
                    <div>
                      <dt>Content relevance</dt>
                      <dd>
                        {item.score_status === 'current' && item.relevance_score != null
                          ? `${Math.round(item.relevance_score)}/100`
                          : item.score_status === 'outdated'
                            ? 'Outdated (re-run match)'
                            : 'Unavailable'}
                      </dd>
                    </div>
                    <div>
                      <dt>Data confidence</dt>
                      <dd>
                        <ConfidenceBadge tier={item.data_confidence_tier} score={item.data_confidence} />{' '}
                        <span className="mono">{Math.round(item.data_confidence)}/100</span>
                      </dd>
                    </div>
                    <div>
                      <dt>Audience proxy</dt>
                      <dd>{item.follower_count > 0 ? item.follower_count.toLocaleString() : 'Unavailable'}</dd>
                    </div>
                    <div>
                      <dt>Valid engagement</dt>
                      <dd>
                        {item.engagement_available && item.engagement_rate != null
                          ? `${item.engagement_rate.toFixed(2)}%`
                          : 'Unavailable'}
                      </dd>
                    </div>
                    <div>
                      <dt>Verified rate</dt>
                      <dd>
                        {item.verified_rate_available && item.verified_rate_minor_units != null
                          ? formatCurrency(item.verified_rate_minor_units / 100, item.verified_rate_currency)
                          : 'Unverified / Unavailable'}
                      </dd>
                    </div>
                    <div>
                      <dt>Data freshness</dt>
                      <dd>{item.data_freshness ? new Date(item.data_freshness).toLocaleDateString() : 'Unknown'}</dd>
                    </div>
                    {item.shortlist_status && (
                      <div>
                        <dt>Shortlist</dt>
                        <dd>{item.shortlist_status}{item.shortlist_notes ? ` — ${item.shortlist_notes}` : ''}</dd>
                      </div>
                    )}
                  </dl>
                  {item.recommendation_evidence.length > 0 && (
                    <div>
                      <div className="ccm-label">Evidence</div>
                      <ul className="drawer-evidence-list">
                        {item.recommendation_evidence.map((ev, idx) => (
                          <li key={idx} className="text-body-sm">{ev}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {item.missing_information.length > 0 && (
                    <div>
                      <div className="ccm-label">Missing information</div>
                      <ul className="drawer-evidence-list text-muted">
                        {item.missing_information.map((m, idx) => (
                          <li key={idx} className="text-body-sm">{m}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </SolidEditorial>
              ))}
            </div>
          </div>
        ) : null}
      </GlassSheet>
    </div>
  );
}
