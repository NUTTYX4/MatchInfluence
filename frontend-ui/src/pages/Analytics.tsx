import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { analyticsAPI, campaignAPI, type AnalyticsData, type Campaign } from '../api/client';
import { GlassButton, GlassSubtle, GlassToolbar, SolidEditorial } from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';
import { DownloadIcon, SearchIcon } from '../components/ui/Icons';
import { formatCurrency } from '../utils/preferences';
import './Analytics.css';

interface AnalyticsProps {
  campaignId: string | null;
}

function escapeCsvCell(val: string | number | null | undefined): string {
  const s = val == null ? '' : String(val);
  // Neutralize spreadsheet formula prefixes
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function Analytics({ campaignId }: AnalyticsProps) {
  const analyticsRequest = useRef(0);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(campaignId);
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [sortField, setSortField] = useState<'rank' | 'composite_score' | 'authenticity_score' | 'cpe'>('rank');
  const [sortAsc, setSortAsc] = useState(true);

  useEffect(() => {
    campaignAPI
      .list()
      .then((list) => {
        setCampaigns(list);
        if (list.length > 0) {
          setSelectedCampaignId((prev) => prev || list[0].id);
        }
      })
      .catch(() => {
        // Non-blocking
      });
  }, []);

  useEffect(() => {
    if (campaignId) setSelectedCampaignId(campaignId);
  }, [campaignId]);

  const loadAnalytics = (id: string) => {
    const request = ++analyticsRequest.current;
    setData(null);
    setLoading(true);
    setError(null);
    analyticsAPI
      .get(id)
      .then((res) => { if (request === analyticsRequest.current) setData(res); })
      .catch((err: unknown) => {
        if (request !== analyticsRequest.current) return;
        setError(err instanceof Error ? err.message : 'Unable to load campaign analytics.');
        setData(null);
      })
      .finally(() => { if (request === analyticsRequest.current) setLoading(false); });
  };

  useEffect(() => {
    if (selectedCampaignId) {
      loadAnalytics(selectedCampaignId);
    }
  }, [selectedCampaignId]);

  const handleSort = (field: typeof sortField) => {
    if (sortField === field) {
      setSortAsc((prev) => !prev);
    } else {
      setSortField(field);
      setSortAsc(field === 'rank' || field === 'cpe');
    }
  };

  const filteredHistory = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return (data?.history_logs ?? [])
      .filter((row) => !q || row.username.toLowerCase().includes(q) || row.platform.toLowerCase().includes(q))
      .sort((a, b) => {
        const dir = sortAsc ? 1 : -1;
        const av = a[sortField];
        const bv = b[sortField];
        if (av == null || bv == null) return Number(av == null) - Number(bv == null);
        return (av - bv) * dir;
      });
  }, [data, searchTerm, sortField, sortAsc]);

  const handleExportCsv = () => {
    if (!data || filteredHistory.length === 0) return;
    const headers = [
      'Rank',
      'Creator',
      'Platform',
      'Match Score',
      'Brief Relevance',
      'Relevance Score',
      'Data Confidence',
      'Confidence Tier',
      'Authenticity Signal',
      'Estimated CPE',
      'CPE Currency',
      'Explanation Source',
      'Ranking Algorithm',
      'Matched At',
    ];
    const rows = filteredHistory.map((r) => [
      r.rank,
      `@${r.username.replace('@', '')}`,
      r.platform,
      r.composite_score.toFixed(1),
      r.semantic_score.toFixed(1),
      r.relevance_score != null ? r.relevance_score.toFixed(1) : '',
      r.data_confidence != null ? r.data_confidence.toFixed(1) : '',
      r.data_confidence_tier ?? '',
      r.authenticity_score?.toFixed(1) ?? '',
      r.cpe != null ? r.cpe.toFixed(4) : '',
      r.cpe != null ? data.currency : '',
      r.explanation_source ?? '',
      data.ranking_algorithm_version ?? '',
      r.created_at || '',
    ]);
    const csv = [headers, ...rows].map((line) => line.map(escapeCsvCell).join(',')).join('\r\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `matchinfluence-analytics-${data.campaign_id.slice(0, 8)}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const totalMatches = data?.history_logs.length ?? 0;
  const avgFit = totalMatches
    ? Math.round((data?.history_logs ?? []).reduce((s, r) => s + r.composite_score, 0) / totalMatches)
    : 0;
  const pricedCpes = (data?.cpe_ranking ?? []).map((r) => r.cpe).filter((v): v is number => v != null && v > 0);
  const bestCpe = pricedCpes.length ? Math.min(...pricedCpes) : null;
  const activeCampaign = campaigns.find((campaign) => campaign.id === selectedCampaignId);
  const audienceSize = (data?.cpe_ranking ?? []).reduce((s, r) => s + r.followers, 0);
  const platforms = ['Instagram', 'YouTube'].map((name) => ({
    name,
    matches: (data?.history_logs ?? []).filter((row) => row.platform.toLowerCase() === name.toLowerCase()).length,
  }));
  const priceCoverage = (data?.cpe_ranking ?? []).filter((row) => row.pricing_available).length;
  const engagementCoverage = (data?.history_logs ?? []).filter((row) => row.engagement_available).length;

  const points = (data?.fit_authenticity_map ?? []).filter((row) => row.x_authenticity != null);
  const scoreBands = [
    { range: '0–39', min: 0, max: 40 },
    { range: '40–59', min: 40, max: 60 },
    { range: '60–79', min: 60, max: 80 },
    { range: '80–100', min: 80, max: 101 },
  ].map(({ range, min, max }) => ({
    range,
    matches: (data?.history_logs ?? []).filter(({ composite_score: score }) => score >= min && score < max).length,
  }));

  return (
    <div className="analytics-page">
      <header className="analytics-header">
        <div>
          <h1 className="text-headline-lg">Campaign Analytics</h1>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
            Compare recommendations from the latest match run. Scores and audience figures are pre-campaign estimates.
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', maxWidth: '100%', minWidth: 0 }}>
          {campaigns.length > 0 && (
            <select
              className="lg-select creators-select"
              aria-label="Select campaign for analytics"
              value={selectedCampaignId ?? ''}
              onChange={(e) => setSelectedCampaignId(e.target.value || null)}
            >
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.niche}
                </option>
              ))}
            </select>
          )}
          <GlassButton
            variant="primary"
            disabled={!data || filteredHistory.length === 0}
            onClick={handleExportCsv}
          >
            <DownloadIcon />
            Export CSV
          </GlassButton>
        </div>
      </header>

      {error && (
        <div className="lg-alert lg-alert-error" role="alert">
          <span>{error}</span>
          {selectedCampaignId && (
            <GlassButton variant="glass" size="sm" onClick={() => loadAnalytics(selectedCampaignId)}>
              Retry
            </GlassButton>
          )}
        </div>
      )}

      {!selectedCampaignId || data?.stale ? (
        <SolidEditorial className="briefs-empty">
          <HairlineIllustration variant="empty" />
          <h2 className="text-headline-md">{data?.stale ? 'Fresh matches needed' : 'Select a campaign to inspect analytics'}</h2>
          <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
            {data?.stale ? 'Campaign requirements changed. Run matching again for updated analytics.' : 'Create a campaign and find matching creators to see relevance and estimated costs.'}
          </p>
        </SolidEditorial>
      ) : loading ? (
        <SolidEditorial style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="lg-skeleton" style={{ height: 120 }} />
          <div className="lg-skeleton" style={{ height: 220 }} />
        </SolidEditorial>
      ) : (
        <>
          {activeCampaign && <p className="analytics-campaign-summary">
            <strong>{activeCampaign.niche}</strong>
            <span>Budget {formatCurrency(activeCampaign.budget, activeCampaign.currency)}</span>
            <span>Target reach {activeCampaign.target_reach.toLocaleString()}</span>
          </p>}
          <section className="analytics-kpi-grid" aria-label="Estimated analytics summary">
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Recommendations</span>
              <span className="creators-kpi-val">{totalMatches}</span>
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Average relevance</span>
              <span className="creators-kpi-val">
                {data?.data_coverage_summary?.avg_relevance_score != null
                  ? `${Math.round(data.data_coverage_summary.avg_relevance_score)}/100`
                  : totalMatches
                    ? `${avgFit}/100`
                    : '—'}
              </span>
              {data?.ranking_algorithm_version && (
                <span className="creators-kpi-note">{data.ranking_algorithm_version}</span>
              )}
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Evidence coverage</span>
              <span className="creators-kpi-val">
                {data?.data_coverage_summary?.avg_data_confidence != null
                  ? `${Math.round(data.data_coverage_summary.avg_data_confidence)}/100`
                  : '—'}
              </span>
              {data?.data_coverage_summary && totalMatches > 0 && (
                <span className="creators-kpi-note">
                  High {data.data_coverage_summary.high_confidence_count} · Med {data.data_coverage_summary.medium_confidence_count} · Low {data.data_coverage_summary.low_confidence_count}
                </span>
              )}
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Combined followers</span>
              <span className="creators-kpi-val">{audienceSize > 0 ? audienceSize.toLocaleString() : '—'}</span>
              <span className="creators-kpi-note">Audiences may overlap</span>
            </GlassSubtle>
          </section>
          {totalMatches > 0 && <p className="text-body-sm text-muted" aria-label="Creator data coverage">
            {platforms.map(({ name, matches }) => name + ': ' + matches).join(' · ')}
            {' · '}{engagementCoverage}/{totalMatches} with sampled engagement
            {' · '}{priceCoverage}/{totalMatches} with known pricing
            {bestCpe != null ? ' · Lowest estimated cost per engagement: ' + formatCurrency(bestCpe, data?.currency)
              : ' · Cost per engagement is unavailable without comparable prices and sampled engagement.'}
          </p>}

          {totalMatches > 0 ? <div className="analytics-charts-grid">
            <SolidEditorial className="analytics-chart-card">
              <div>
                <h2 className="text-headline-sm">Match score distribution</h2>
                <p className="text-body-sm text-muted">Match score uses relevance, audience size, profile signals and comparable pricing.</p>
              </div>
              <div className="analytics-chart-frame">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={scoreBands} margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                    <CartesianGrid stroke="rgba(37, 40, 51, 0.08)" strokeDasharray="3 3" />
                    <XAxis dataKey="range" tick={{ fontSize: 12, fill: '#5d605b' }} />
                    <YAxis width={38} allowDecimals={false} tick={{ fontSize: 12, fill: '#5d605b' }} />
                    <Tooltip />
                    <Bar dataKey="matches" name="Creators" fill="#5a4e6b" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <ul className="analytics-chart-legend" aria-label="Match score distribution counts">
                {scoreBands.map(({ range, matches }) => <li key={range}>{range}: <strong>{matches}</strong></li>)}
              </ul>
            </SolidEditorial>

            <SolidEditorial className="analytics-chart-card">
              <div>
                <h2 className="text-headline-sm">Matches by platform</h2>
                <p className="text-body-sm text-muted">Counts from the latest match run.</p>
              </div>
              <div className="analytics-chart-frame">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={platforms} margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                    <CartesianGrid stroke="rgba(37, 40, 51, 0.08)" strokeDasharray="3 3" />
                    <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#5d605b' }} />
                    <YAxis width={38} allowDecimals={false} tick={{ fontSize: 12, fill: '#5d605b' }} />
                    <Tooltip />
                    <Bar dataKey="matches" name="Creators" fill="#847796" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </SolidEditorial>

            {points.length > 0 && <SolidEditorial className="analytics-chart-card analytics-comparison">
              <div>
                <h2 className="text-headline-sm">Match score and profile signal</h2>
                <p className="text-body-sm text-muted">Only profiles with observed inputs appear here. This signal does not verify audience authenticity.</p>
              </div>
              <div className="analytics-chart-frame">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 12, right: 20, bottom: 18, left: 20 }}>
                    <CartesianGrid stroke="rgba(37, 40, 51, 0.08)" strokeDasharray="3 3" />
                    <XAxis type="number" dataKey="x_authenticity" name="Profile signal" domain={[0, 100]} label={{ value: 'Profile signal / 100', position: 'insideBottom', offset: -10 }} tick={{ fontSize: 12 }} />
                    <YAxis type="number" dataKey="y_composite_fit" name="Match score" domain={[0, 100]} label={{ value: 'Match score / 100', angle: -90, position: 'insideLeft' }} tick={{ fontSize: 12 }} />
                    <Tooltip cursor={{ strokeDasharray: '3 3' }} content={({ active, payload }) => {
                      const creator = payload?.[0]?.payload as typeof points[number] | undefined;
                      return active && creator ? <div className="analytics-chart-tooltip">
                        <strong>{creator.username}</strong>
                        <div>{creator.platform}</div>
                        <div>Match score {creator.y_composite_fit}/100</div>
                        <div>Profile signal {creator.x_authenticity}/100</div>
                      </div> : null;
                    }} />
                    <Scatter name="Creators" data={points} fill="#5a4e6b" isAnimationActive={false} />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </SolidEditorial>}
          </div> : <SolidEditorial className="analytics-chart-card">
            <h2 className="text-headline-sm">No recommendations in this run</h2>
            <p className="text-body-sm text-muted">Find matches in Discover Creators to compare scores and platforms.</p>
          </SolidEditorial>}

          {Boolean(data?.match_runs?.length) && (
            <details className="analytics-run-history">
              <summary>Match run history</summary>
              <ul>{data?.match_runs.slice(0, 5).map((run) => (
                <li key={run.id}>
                  {new Date(run.created_at).toLocaleString()} · {run.matches_found} results · Revision {run.revision}
                </li>
              ))}</ul>
            </details>
          )}

          <GlassToolbar>
            <div className="creators-search-wrap" style={{ maxWidth: 320 }}>
              <SearchIcon />
              <input
                type="search"
                className="lg-input"
                placeholder="Filter match log by creator or platform..."
                aria-label="Filter match log"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            </div>
            <span className="lg-badge lg-badge-oatmeal">Estimated pre-campaign metrics</span>
          </GlassToolbar>

          <SolidEditorial className="briefs-table-wrap">
            <table className="briefs-table" aria-label="Creator results from the latest matching run">
              <thead>
                <tr>
                  <th><button type="button" onClick={() => handleSort('rank')}>Rank</button></th>
                  <th scope="col">Creator</th>
                  <th>Platform</th>
                  <th className="num"><button type="button" onClick={() => handleSort('composite_score')}>Match score</button></th>
                  <th className="num"><button type="button" onClick={() => handleSort('authenticity_score')}>Profile signal</button></th>
                  <th className="num"><button type="button" onClick={() => handleSort('cpe')}>Est. CPE</button></th>
                </tr>
              </thead>
              <tbody>
                {filteredHistory.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: 28 }} className="text-muted">
                      No matching log entries found.
                    </td>
                  </tr>
                ) : (
                  filteredHistory.map((row) => (
                    <tr key={row.match_id}>
                      <td className="mono">#{row.rank}</td>
                      <td style={{ fontWeight: 600 }}>@{row.username.replace('@', '')}</td>
                      <td><span className="lg-badge lg-badge-lavender">{row.platform}</span></td>
                      <td className="num">{Math.round(row.composite_score)}/100</td>
                      <td className="num">{row.authenticity_score == null ? '—' : Math.round(row.authenticity_score) + '/100'}</td>
                      <td className="num">{row.cpe != null ? formatCurrency(row.cpe, data?.currency) : '—'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </SolidEditorial>
        </>
      )}
    </div>
  );
}
