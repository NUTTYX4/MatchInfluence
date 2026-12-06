import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { campaignAPI, type Campaign } from '../api/client';
import { GlassButton, GlassToolbar, SolidEditorial } from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';
import { SearchIcon } from '../components/ui/Icons';
import { formatCurrency } from '../utils/preferences';
import './MyBriefs.css';

interface MyBriefsProps {
  onSelect: (id: string) => void;
}

export function MyBriefs({ onSelect }: MyBriefsProps) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [briefs, setBriefs] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState(() => searchParams.get('q') || '');

  useEffect(() => {
    const qParam = searchParams.get('q');
    if (qParam !== null) setSearchQuery(qParam);
  }, [searchParams]);

  const loadBriefs = () => {
    setLoading(true);
    setError(null);
    campaignAPI
      .list()
      .then((res) => setBriefs(res))
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : 'Failed to load campaign history.');
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadBriefs();
  }, []);

  const filteredBriefs = briefs.filter((b) => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return true;
    return (
      (b.niche ?? '').toLowerCase().includes(q) ||
      (b.audience ?? '').toLowerCase().includes(q) ||
      b.id.toLowerCase().includes(q)
    );
  });

  return (
    <div className="briefs-page">
      <header className="briefs-header">
        <div>
          <h1 className="text-headline-lg">Campaign History</h1>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
            Review saved campaign briefs, jump straight into creator matching, or inspect estimated analytics.
          </p>
        </div>
        <GlassButton variant="primary" onClick={() => navigate('/')}>
          New Campaign Brief
        </GlassButton>
      </header>

      {error && (
        <div className="lg-alert lg-alert-error" role="alert">
          <span>{error}</span>
          <GlassButton variant="glass" size="sm" onClick={loadBriefs}>Retry</GlassButton>
        </div>
      )}

      <GlassToolbar>
        <div className="creators-search-wrap" style={{ maxWidth: 360 }}>
          <SearchIcon />
          <input
            type="search"
            className="lg-input"
            placeholder="Search briefs by niche or audience..."
            aria-label="Search campaign briefs"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>
        <span className="text-body-sm text-muted mono">
          {loading ? 'Loading...' : `${filteredBriefs.length} brief${filteredBriefs.length === 1 ? '' : 's'}`}
        </span>
      </GlassToolbar>

      {loading ? (
        <SolidEditorial style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {[1, 2, 3].map((i) => (
            <div key={i} className="lg-skeleton" style={{ height: 52 }} />
          ))}
        </SolidEditorial>
      ) : filteredBriefs.length === 0 ? (
        <SolidEditorial className="briefs-empty">
          <HairlineIllustration variant="empty" />
          <h2 className="text-headline-md">
            {briefs.length === 0 ? 'No saved campaign briefs yet' : 'No briefs match your search'}
          </h2>
          <p className="text-body-sm text-muted" style={{ maxWidth: 420 }}>
            {briefs.length === 0
              ? 'Create your first campaign brief to rank YouTube and Instagram creators.'
              : 'Clear your search query to see all saved campaigns.'}
          </p>
          {briefs.length === 0 ? (
            <GlassButton variant="primary" onClick={() => navigate('/')}>Shape a Brief</GlassButton>
          ) : (
            <GlassButton variant="lavender" onClick={() => setSearchQuery('')}>Clear Search</GlassButton>
          )}
        </SolidEditorial>
      ) : (
        <SolidEditorial className="briefs-table-wrap">
          <table className="briefs-table">
            <thead>
              <tr>
                <th>Campaign Niche &amp; Audience</th>
                <th>Brief ID</th>
                <th className="num">Budget Ceiling</th>
                <th className="num">Target Reach</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredBriefs.map((brief) => (
                <tr key={brief.id}>
                  <td>
                    <div style={{ fontWeight: 600, color: 'var(--color-tertiary)' }}>{brief.niche}</div>
                    <div className="text-muted" style={{ fontSize: '0.8rem', marginTop: 2 }}>{brief.audience}</div>
                  </td>
                  <td>
                    <span className="lg-badge lg-badge-lavender mono">#{brief.id.slice(0, 8)}</span>
                  </td>
                  <td className="num">{formatCurrency(brief.budget, brief.currency)}</td>
                  <td className="num">{brief.target_reach.toLocaleString()}</td>
                  <td style={{ textAlign: 'right' }}>
                    <div style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                      <GlassButton
                        variant="primary"
                        size="sm"
                        onClick={() => {
                          onSelect(brief.id);
                          navigate('/creators');
                        }}
                      >
                        Matches
                      </GlassButton>
                      <GlassButton variant="glass" size="sm" onClick={() => navigate(`/briefs/${brief.id}/edit`)}>Edit Brief</GlassButton>
                      <GlassButton
                        variant="glass"
                        size="sm"
                        onClick={() => {
                          onSelect(brief.id);
                          navigate('/analytics');
                        }}
                      >
                        Analytics
                      </GlassButton>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </SolidEditorial>
      )}
    </div>
  );
}
