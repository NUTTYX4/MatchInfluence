import { useEffect, useMemo, useState } from 'react';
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
import { formatCurrency, getPreferences } from '../utils/preferences';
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
  const prefs = getPreferences();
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
    setLoading(true);
    setError(null);
    analyticsAPI
      .get(id)
      .then((res) => setData(res))
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : 'Unable to load campaign analytics.');
        setData(null);
      })
      .finally(() => setLoading(false));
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
        const av = a[sortField] ?? Number.POSITIVE_INFINITY;
        const bv = b[sortField] ?? Number.POSITIVE_INFINITY;
        return (av - bv) * dir;
      });
  }, [data, searchTerm, sortField, sortAsc]);

  const handleExportCsv = () => {
    if (!data || filteredHistory.length === 0) return;
    const headers = ['Rank', 'Creator', 'Platform', 'Composite Score', 'Semantic Score', 'Authenticity Score', 'Estimated CPE', 'Matched At'];
    const rows = filteredHistory.map((r) => [
      r.rank,
      `@${r.username.replace('@', '')}`,
      r.platform,
      r.composite_score.toFixed(1),
      r.semantic_score.toFixed(1),
      r.authenticity_score.toFixed(1),
      r.cpe != null ? r.cpe.toFixed(4) : '',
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
  const estimatedReach = (data?.cpe_ranking ?? []).reduce((s, r) => s + r.followers, 0);

  const cpeChartData = (data?.cpe_ranking ?? [])
    .filter((r) => r.cpe != null && r.cpe > 0)
    .slice(0, 8)
    .map((r) => ({
      name: `@${r.username.replace('@', '').slice(0, 14)}`,
      cpe: Number((r.cpe ?? 0).toFixed(3)),
    }));

  return (
    <div className="analytics-page">
      <header className="analytics-header">
        <div>
          <h1 className="text-headline-lg">Campaign Analytics</h1>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
            Estimated pre-campaign matching analytics from your latest run (not post-campaign measured ad delivery).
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
                  {c.niche} ({formatCurrency(c.budget, prefs.currency)})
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

      {!selectedCampaignId ? (
        <SolidEditorial className="briefs-empty">
          <HairlineIllustration variant="empty" />
          <h2 className="text-headline-md">Select a campaign to inspect analytics</h2>
          <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
            Create a brief and run creator matching first to populate fit-vs-authenticity and estimated CPE charts.
          </p>
        </SolidEditorial>
      ) : loading ? (
        <SolidEditorial style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="lg-skeleton" style={{ height: 120 }} />
          <div className="lg-skeleton" style={{ height: 220 }} />
        </SolidEditorial>
      ) : (
        <>
          <section className="analytics-kpi-grid" aria-label="Estimated analytics summary">
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Latest Run Matches</span>
              <span className="creators-kpi-val">{totalMatches}</span>
              <span className="creators-kpi-note">Deduplicated latest run</span>
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Avg Estimated Fit</span>
              <span className="creators-kpi-val">{totalMatches ? `${avgFit}%` : '—'}</span>
              <span className="creators-kpi-note">Composite match score</span>
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Lowest Est. CPE</span>
              <span className="creators-kpi-val">{bestCpe != null ? formatCurrency(bestCpe, prefs.currency) : '—'}</span>
              <span className="creators-kpi-note">Among priced creators</span>
            </GlassSubtle>
            <GlassSubtle className="creators-kpi">
              <span className="creators-kpi-label">Estimated Reach</span>
              <span className="creators-kpi-val">{estimatedReach > 0 ? estimatedReach.toLocaleString() : '—'}</span>
              <span className="creators-kpi-note">Combined audience size</span>
            </GlassSubtle>
          </section>

          <div className="analytics-charts-grid">
            <SolidEditorial className="analytics-chart-card">
              <div>
                <h2 className="text-headline-sm">Estimated Fit vs. Authenticity</h2>
                <p className="text-body-sm text-muted">Top-right creators combine high brief relevance with stronger audience quality.</p>
              </div>
              <div className="analytics-chart-frame">
                {data && data.fit_authenticity_map.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                      <CartesianGrid stroke="rgba(37, 40, 51, 0.08)" strokeDasharray="3 3" />
                      <XAxis type="number" dataKey="x_authenticity" name="Authenticity" unit="%" domain={[0, 100]} tick={{ fontSize: 12, fill: '#5d605b' }} />
                      <YAxis type="number" dataKey="y_composite_fit" name="Fit" unit="%" domain={[0, 100]} tick={{ fontSize: 12, fill: '#5d605b' }} />
                      <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                      <Scatter name="Creators" data={data.fit_authenticity_map} fill="#5a4e6b" />
                    </ScatterChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="text-body-sm text-muted" style={{ height: '100%', display: 'grid', placeItems: 'center' }}>
                    No match run points yet for this campaign.
                  </div>
                )}
              </div>
            </SolidEditorial>

            <SolidEditorial className="analytics-chart-card">
              <div>
                <h2 className="text-headline-sm">Estimated Cost per Engagement (Priced Creators)</h2>
                <p className="text-body-sm text-muted">Unpriced creators are excluded from CPE bars rather than plotted as zero.</p>
              </div>
              <div className="analytics-chart-frame">
                {cpeChartData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={cpeChartData} margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                      <CartesianGrid stroke="rgba(37, 40, 51, 0.08)" strokeDasharray="3 3" />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#5d605b' }} />
                      <YAxis tick={{ fontSize: 12, fill: '#5d605b' }} />
                      <Tooltip />
                      <Bar dataKey="cpe" name="Est. CPE" fill="#847796" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="text-body-sm text-muted" style={{ height: '100%', display: 'grid', placeItems: 'center' }}>
                    No priced creator CPE data available in this run.
                  </div>
                )}
              </div>
            </SolidEditorial>
          </div>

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
            <table className="briefs-table">
              <thead>
                <tr>
                  <th><button type="button" onClick={() => handleSort('rank')}>Rank</button></th>
                  <th>Creator</th>
                  <th>Platform</th>
                  <th className="num"><button type="button" onClick={() => handleSort('composite_score')}>Est. Fit</button></th>
                  <th className="num"><button type="button" onClick={() => handleSort('authenticity_score')}>Authenticity</button></th>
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
                      <td className="num">{Math.round(row.composite_score)}%</td>
                      <td className="num">{Math.round(row.authenticity_score)}%</td>
                      <td className="num">{row.cpe != null ? formatCurrency(row.cpe, prefs.currency) : '—'}</td>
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
