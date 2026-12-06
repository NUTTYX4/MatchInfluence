import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { campaignAPI, matchAPI, type Campaign, type MatchResult } from '../api/client';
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

function getShortlistStorageKey(campaignId: string) {
  return `matchinfluence_local_shortlist_${campaignId}`;
}

function loadLocalShortlist(campaignId: string | null): string[] {
  if (!campaignId) return [];
  try {
    const raw = localStorage.getItem(getShortlistStorageKey(campaignId));
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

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
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(campaignId);

  const activeCampaign = campaigns.find((item) => item.id === selectedCampaignId);
  const activeCurrency = activeCampaign?.currency;
  const matchRequest = useRef(0);
  const [creators, setCreators] = useState<MatchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState(() => searchParams.get('q') || '');
  const [platformFilter, setPlatformFilter] = useState<'All' | 'YouTube' | 'Instagram'>('All');
  const [budgetFilter, setBudgetFilter] = useState<'all' | 'fit' | 'unknown' | 'over'>('all');
  const [sortBy, setSortBy] = useState<'fit' | 'followers' | 'cpe' | 'authenticity'>('fit');
  const [layout, setLayout] = useState<'table' | 'grid'>('table');
  const [page, setPage] = useState(1);

  const [selectedCreator, setSelectedCreator] = useState<MatchResult | null>(null);
  const [shortlist, setShortlist] = useState<string[]>(() => loadLocalShortlist(campaignId));
  const [prefs, setPrefs] = useState<UserPreferences>(getPreferences());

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
      .list()
      .then((list) => {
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

  const openCreatorDetail = (creator: MatchResult) => {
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
  };

  useEffect(() => {
    setShortlist(loadLocalShortlist(selectedCampaignId));
  }, [selectedCampaignId]);

  const runMatch = useCallback((id: string) => {
    const request = ++matchRequest.current;
    setCreators([]);
    setSelectedCreator(null);
    setLoading(true);
    setError(null);
    matchAPI
      .run(id, prefs.defaultResults)
      .then((res) => {
        if (request !== matchRequest.current) return;
        setCreators(res.results ?? []);
        setPage(1);
      })
      .catch((err: unknown) => {
        if (request !== matchRequest.current) return;
        setError(err instanceof Error ? err.message : 'Failed to load creator matches.');
        setCreators([]);
      })
      .finally(() => { if (request === matchRequest.current) setLoading(false); });
  }, [prefs.defaultResults]);

  useEffect(() => {
    if (selectedCampaignId) {
      runMatch(selectedCampaignId);
    }
  }, [selectedCampaignId, runMatch]);

  const toggleShortlist = (influencerId: string) => {
    if (!selectedCampaignId) return;
    setShortlist((prev) => {
      const next = prev.includes(influencerId)
        ? prev.filter((id) => id !== influencerId)
        : [...prev, influencerId];
      try {
        localStorage.setItem(getShortlistStorageKey(selectedCampaignId), JSON.stringify(next));
      } catch {
        // ignore quota errors
      }
      return next;
    });
  };

  const filteredCreators = useMemo(() => {
    const q = search.trim().toLowerCase();
    return creators
      .filter((c) => {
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
        if (sortBy === 'followers') return b.follower_count - a.follower_count;
        if (sortBy === 'authenticity') return (b.authenticity_score ?? -1) - (a.authenticity_score ?? -1);
        if (sortBy === 'cpe') return (a.cpe ?? Number.MAX_VALUE) - (b.cpe ?? Number.MAX_VALUE);
        return a.rank - b.rank;
      });
  }, [creators, prefs.prefInstagram, prefs.prefYoutube, platformFilter, budgetFilter, search, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filteredCreators.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedCreators = filteredCreators.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const avgFit = filteredCreators.length
    ? Math.round(filteredCreators.reduce((s, c) => s + c.composite_score, 0) / filteredCreators.length)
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
            Compare recommendations for your campaign and save a shortlist on this device.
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
            disabled={!selectedCampaignId}
            onClick={() => selectedCampaignId && runMatch(selectedCampaignId)}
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
            onClick={() => selectedCampaignId && runMatch(selectedCampaignId)}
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
          {activeCampaign && <p className="creators-campaign-context text-body-sm">
            <strong>{activeCampaign.niche}</strong> · Budget {formatCurrency(activeCampaign.budget, activeCurrency)}
          </p>}
          <dl className="creator-summary" aria-label="Matching summary">
            <div><dt>Matches shown</dt><dd>{filteredCreators.length}</dd></div>
            <div><dt>Average match score</dt><dd>{filteredCreators.length ? `${avgFit}/100` : '—'}</dd></div>
            <div><dt>Combined followers</dt><dd>{combinedAudience ? formatCompactReach(combinedAudience) : '—'}</dd></div>
            <div><dt>Shortlisted here</dt><dd>{shortlist.length}</dd></div>
          </dl>
          {!loading && creators.length > 0 && (
            <p className="text-body-sm text-muted creator-coverage">
              {creators.length < 15 ? 'Catalogue coverage limits the number of recommendations. ' : ''}
              {knownPrices === 0 ? 'Creator rates are unavailable. ' : ''}
              Combined followers can include overlapping audiences.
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
                <option value="followers">Sort: Follower count</option>
                <option value="cpe">Sort: Lowest est. CPE</option>
                <option value="authenticity">Sort: Authenticity signal</option>
              </select>
            </div>

            <div className="creators-toolbar-group">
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
            <span className="text-muted" style={{ fontSize: '0.76rem' }}>
              Shortlist selections are stored locally in this browser.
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
              <h2 className="text-headline-md">{creators.length ? 'No creators match the current filters' : 'No recommendations for this brief'}</h2>
              <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
                {creators.length ? 'Clear the filters to see all recommendations for this brief.' : 'The catalogue has limited evidence for these requirements. Revise your brief and try again.'}
              </p>
              {creators.length > 0 && <GlassButton
                variant="lavender"
                onClick={() => {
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
                Reset Filters
              </GlassButton>}
            </SolidEditorial>
          ) : layout === 'table' ? (
            <SolidEditorial className="creators-table-wrap">
              <table className="creators-table">
                <thead>
                  <tr>
                    <th>Creator</th>
                    <th>Match Score</th>
                    <th className="num">Followers</th>
                    <th className="num">Authenticity signal</th>
                    {showCost && <th className="num">Est. CPE</th>}
                    <th>Budget Fit</th>
                    <th style={{ textAlign: 'right' }}>Shortlist</th>
                  </tr>
                </thead>
                <tbody>
                  {pagedCreators.map((c) => {
                    const isSaved = shortlist.includes(c.influencer_id);
                    const isSelected = selectedCreator?.influencer_id === c.influencer_id;
                    const score = Math.round(c.composite_score);
                    return (
                      <tr
                        key={c.influencer_id}
                        data-selected={isSelected ? 'true' : undefined}
                        onClick={() => openCreatorDetail(c)}
                      >
                        <td>
                          <div className="creator-id-cell">
                            <div className="creator-avatar">{c.username.replace('@', '').slice(0, 2).toUpperCase()}</div>
                            <div>
                              <button className="creator-handle creator-detail-button" type="button" onClick={(event) => { event.stopPropagation(); openCreatorDetail(c); }}>@{c.username.replace('@', '')}</button>
                              <PlatformBadge platform={c.platform} />
                            </div>
                          </div>
                        </td>
                        <td>
                          <span className="score-inline">
                            <span className="score-track">
                              <span className="score-fill" style={{ width: `${Math.min(100, Math.max(0, score))}%` }} />
                            </span>
                            {score}
                          </span>
                        </td>
                        <td className="num">{formatCompactReach(c.follower_count)}</td>
                        <td className="num">{c.authenticity_score == null ? "—" : `${c.authenticity_score}/100`}</td>
                        {showCost && <td className="num">{c.cpe != null ? formatCurrency(c.cpe, activeCurrency) : '—'}</td>}
                        <td><BudgetStatusBadge creator={c} /></td>
                        <td style={{ textAlign: 'right' }}>
                          <GlassButton
                            variant={isSaved ? 'primary' : 'glass'}
                            aria-pressed={isSaved}
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleShortlist(c.influencer_id);
                            }}
                          >
                            {isSaved ? 'Shortlisted' : 'Shortlist'}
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
                const isSaved = shortlist.includes(c.influencer_id);
                const isSelected = selectedCreator?.influencer_id === c.influencer_id;
                const score = Math.round(c.composite_score);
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
                          <button className="creator-handle creator-detail-button" type="button" onClick={(event) => { event.stopPropagation(); openCreatorDetail(c); }}>@{c.username.replace('@', '')}</button>
                          <PlatformBadge platform={c.platform} />
                        </div>
                      </div>
                      <span className="lg-badge lg-badge-lavender mono">{score} fit</span>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <BudgetStatusBadge creator={c} />
                      <GlassButton
                        variant={isSaved ? 'primary' : 'glass'}
                            aria-pressed={isSaved}
                        size="sm"
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleShortlist(c.influencer_id);
                        }}
                      >
                        {isSaved ? 'Shortlisted' : 'Shortlist'}
                      </GlassButton>
                    </div>

                    <div className="creator-card-metrics">
                      <div>
                        <div className="ccm-label">Followers</div>
                        <div className="ccm-val">{formatCompactReach(c.follower_count)}</div>
                      </div>
                      <div>
                        <div className="ccm-label">Authenticity signal</div>
                        <div className="ccm-val">{c.authenticity_score == null ? "—" : `${c.authenticity_score}/100`}</div>
                      </div>
                      {showCost && <div>
                        <div className="ccm-label">Est. CPE</div>
                        <div className="ccm-val">{c.cpe != null ? formatCurrency(c.cpe, activeCurrency) : '—'}</div>
                      </div>}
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
                Saved locally in browser
              </span>
              <GlassButton
                variant={shortlist.includes(selectedCreator.influencer_id) ? 'lavender' : 'primary'}
                onClick={() => toggleShortlist(selectedCreator.influencer_id)}
              >
                {shortlist.includes(selectedCreator.influencer_id) ? 'Remove from Shortlist' : 'Add to Shortlist'}
              </GlassButton>
            </>
          ) : null
        }
      >
        {selectedCreator && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <BudgetStatusBadge creator={selectedCreator} />
              <span className="lg-badge lg-badge-lavender mono">
                Fit score {Math.round(selectedCreator.composite_score)} / 100
              </span>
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
                <div className="ccm-label">Followers</div>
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
              {selectedCreator.cpe != null && <div>
                <div className="ccm-label">Est. CPE</div>
                <div className="ccm-val">
                  {selectedCreator.cpe != null ? formatCurrency(selectedCreator.cpe, activeCurrency) : '—'}
                </div>
              </div>}
            </div>

            <div>
              <h3 className="text-headline-sm" style={{ marginBottom: 12 }}>Score Breakdown</h3>
              <div className="drawer-factor">
                <div className="drawer-factor-top">
                  <span>Composite match score</span>
                  <span className="mono">{Math.round(selectedCreator.composite_score)}%</span>
                </div>
                <div className="drawer-factor-track">
                  <div className="drawer-factor-fill" style={{ width: `${Math.min(100, Math.round(selectedCreator.composite_score))}%` }} />
                </div>
              </div>
              <div className="drawer-factor">
                <div className="drawer-factor-top">
                  <span>Brief relevance</span>
                  <span className="mono">{Math.round(selectedCreator.semantic_score)}%</span>
                </div>
                <div className="drawer-factor-track">
                  <div className="drawer-factor-fill" style={{ width: `${Math.min(100, Math.round(selectedCreator.semantic_score))}%` }} />
                </div>
              </div>
              <div className="drawer-factor">
                <div className="drawer-factor-top">
                  <span>Estimated authenticity signal</span>
                  <span className="mono">{selectedCreator.authenticity_score == null ? 'Unavailable' : `${selectedCreator.authenticity_score}/100`}</span>
                </div>
                <div className="drawer-factor-track">
                  <div className="drawer-factor-fill" style={{ width: `${Math.min(100, Math.round(selectedCreator.authenticity_score ?? 0))}%` }} />
                </div>
              </div>
            </div>

            {selectedCreator.explanation && (
              <div>
                <h3 className="text-headline-sm" style={{ marginBottom: 6 }}>Why this creator matched</h3>
                <p className="text-body-sm text-muted">{selectedCreator.explanation}</p>
                <p className="text-body-sm text-muted">{selectedCreator.explanation_source === 'gemini' ? 'Gemini explanation' : 'Based on catalog and campaign data'}</p>
              </div>
            )}
          </div>
        )}
      </GlassSheet>
    </div>
  );
}
