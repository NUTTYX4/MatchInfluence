import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { campaignAPI, type BriefAnalysis, type Campaign, type Currency, type Platform, type PlatformMode } from '../api/client';
import {
  GlassButton,
  GlassLavenderTint,
  GlassSubtle,
  SolidEditorial,
} from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';
import { SparkIcon } from '../components/ui/Icons';
import { formatCurrency } from '../utils/preferences';
import './ShapeABrief.css';

interface ShapeABriefProps {
  onCampaignCreated: (id: string) => void;
}

export function ShapeABrief({ onCampaignCreated }: ShapeABriefProps) {
  const navigate = useNavigate();
  const { campaignId } = useParams();

  const [recentCampaigns, setRecentCampaigns] = useState<Campaign[]>([]);
  const [loadingRecent, setLoadingRecent] = useState(true);

  const [promptText, setPromptText] = useState('');
  const [analyzing, setAnalyzing] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [analysis, setAnalysis] = useState<BriefAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [niche, setNiche] = useState('');
  const [audience, setAudience] = useState('');
  const [budget, setBudget] = useState('');
  const [targetReach, setTargetReach] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [currency, setCurrency] = useState<Currency | ''>('');
  const [location, setLocation] = useState('');
  const [platformMode, setPlatformMode] = useState<PlatformMode>('any');
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [loadedCampaign, setLoadedCampaign] = useState<string | null>(null);
  const pendingSave = useRef(false);
  const promptVersion = useRef(0);

  const editField = (setter: (value: string) => void, value: string) => {
    setter(value);
    setConfirmed(false);
  };

  useEffect(() => {
    let active = true;
    campaignAPI
      .list()
      .then((items) => {
        if (active) setRecentCampaigns(items);
      })
      .catch(() => {
        // Non-blocking workspace summary
      })
      .finally(() => {
        if (active) setLoadingRecent(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!campaignId) return;
    let active = true;
    campaignAPI.get(campaignId).then((campaign) => {
      if (!active) return;
      setPromptText(campaign.brief_text ?? '');
      setNiche(campaign.niche);
      setAudience(campaign.audience);
      setBudget(String(campaign.budget));
      setCurrency(campaign.currency ?? '');
      setTargetReach(String(campaign.target_reach));
      setPlatformMode(campaign.platform_mode);
      setPlatforms(campaign.platforms);
      setLocation(campaign.location ?? '');
      setConfirmed(false);
      setError(null);
      setLoadedCampaign(campaign.id);
    }).catch((err) => {
      if (active) setError(err instanceof Error ? err.message : 'Could not load this campaign.');
    });
    return () => { active = false; };
  }, [campaignId]);

  const handleAnalyze = async () => {
    const trimmed = promptText.trim();
    if (!trimmed) {
      setError('Describe your product, target audience, and campaign goal before running brief analysis.');
      return;
    }
    setAnalyzing(true);
    setError(null);
    setConfirmed(false);
    const version = promptVersion.current;
    try {
      const res = await campaignAPI.analyze(trimmed);
      if (version !== promptVersion.current) return;
      setAnalysis(res);
      setConfirmed(false);
      setNiche(res.niche ?? '');
      setAudience(res.audience ?? '');
      setBudget(res.budget != null && res.budget > 0 ? String(res.budget) : '');
      setCurrency(res.currency ?? '');
      setTargetReach(res.target_reach != null && res.target_reach > 0 ? String(res.target_reach) : '');
    } catch (err: unknown) {
      if (version !== promptVersion.current) return;
      setError(
        err instanceof Error
          ? `${err.message} You can still complete the structured fields below directly.`
          : 'AI brief extraction is currently unavailable. Complete the structured fields below directly.',
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const handleLaunchCampaign = async (e: FormEvent) => {
    e.preventDefault();
    if (pendingSave.current || analyzing || (campaignId && loadedCampaign !== campaignId)) return;
    setError(null);

    const parsedBudget = Number(budget);
    const parsedReach = Number(targetReach);
    if (!niche.trim()) {
      setError('Please enter a campaign niche or product category.');
      return;
    }
    if (!audience.trim()) {
      setError('Please specify the target audience.');
      return;
    }
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      setError('Budget must be a positive number.');
      return;
    }
    if (!Number.isSafeInteger(parsedReach) || parsedReach <= 0) {
      setError('Target reach must be a positive whole number.');
      return;
    }
    if (!currency || (platformMode !== 'any' && platforms.length === 0)) {
      setError('Choose a budget currency and complete the platform selection.');
      return;
    }
    if (!confirmed) {
      setError('Please confirm the campaign parameters before creating the brief and running matches.');
      return;
    }

    pendingSave.current = true;
    setLaunching(true);
    try {
      const fields = {
        niche: niche.trim(),
        audience: audience.trim(),
        budget: parsedBudget,
        target_reach: parsedReach,
        currency,
        platform_mode: platformMode,
        platforms: platformMode === 'any' ? [] : platforms,
        location: location.trim() || null,
        brief_text: promptText.trim() || null,
      };
      const created = campaignId ? await campaignAPI.update(campaignId, fields) : await campaignAPI.create(fields);
      onCampaignCreated(created.id);
      navigate('/creators', { state: { campaignSaved: campaignId ? 'Campaign updated. Showing a fresh match run.' : 'Campaign created.' } });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to create campaign brief. Please retry.');
    } finally {
      pendingSave.current = false;
      setLaunching(false);
    }
  };

  const budgetUnits = new Set(recentCampaigns.map((c) => c.currency));
  const singleCurrency = budgetUnits.size === 1 ? [...budgetUnits][0] : null;
  const budgetSummary = singleCurrency
    ? formatCurrency(recentCampaigns.reduce((sum, c) => sum + c.budget, 0), singleCurrency)
    : recentCampaigns.length ? 'Separate currencies' : '—';
  const totalGoalReach = recentCampaigns.reduce((sum, c) => sum + (c.target_reach || 0), 0);

  return (
    <div className="brief-page">
      <header className="brief-header">
        <div>
          <h1 className="text-headline-lg">{campaignId ? 'Edit Campaign' : 'Shape a Campaign Brief'}</h1>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
            Describe your campaign in plain language or enter structured targets to match YouTube and Instagram creators.
          </p>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <GlassButton variant="glass" onClick={() => navigate('/briefs')}>
            View Campaign History
          </GlassButton>
          <GlassButton variant="lavender" onClick={() => navigate('/creators')}>
            Open Matching
          </GlassButton>
        </div>
      </header>

      {/* Concise Real Workspace Summary Strip */}
      <section className="workspace-strip" aria-label="Workspace summary">
        <GlassSubtle className="workspace-stat">
          <span className="workspace-stat-label">Saved Campaigns</span>
          <span className="workspace-stat-val">{loadingRecent ? '—' : recentCampaigns.length}</span>
          <span className="workspace-stat-note">Active workspace briefs</span>
        </GlassSubtle>
        <GlassSubtle className="workspace-stat">
          <span className="workspace-stat-label">Planned Budget Total</span>
          <span className="workspace-stat-val">
            {loadingRecent ? '—' : budgetSummary}
          </span>
          <span className="workspace-stat-note">Across saved briefs</span>
        </GlassSubtle>
        <GlassSubtle className="workspace-stat">
          <span className="workspace-stat-label">Combined Reach Target</span>
          <span className="workspace-stat-val">
            {loadingRecent ? '—' : totalGoalReach.toLocaleString()}
          </span>
          <span className="workspace-stat-note">YouTube &amp; Instagram</span>
        </GlassSubtle>
      </section>

      {error && (
        <div className="lg-alert lg-alert-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="lg-btn lg-btn-ghost lg-btn-sm"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="brief-split">
        {/* Left: Natural Language + Editable Structured Form */}
        <SolidEditorial className="brief-panel">
          <div>
            <h2 className="text-headline-md">1. Describe your campaign</h2>
            <p className="text-body-sm text-muted" style={{ marginTop: 3 }}>
              Include product focus, audience, budget ceiling, and reach goal for AI-assisted extraction.
            </p>
          </div>

          <div className="lg-field">
            <label htmlFor="brief-prompt">Campaign narrative</label>
            <textarea
              id="brief-prompt"
              className="lg-textarea"
              placeholder="Example: Launching a minimalist mechanical keyboard for software engineers on YouTube and Instagram with a $4,500 budget targeting 150,000 impressions."
              value={promptText}
              onChange={(e) => {
                promptVersion.current += 1;
                editField(setPromptText, e.target.value);
                setAnalysis(null);
              }}
            />
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
            <GlassButton
              variant="lavender"
              onClick={handleAnalyze}
              isLoading={analyzing}
              disabled={!promptText.trim()}
            >
              <SparkIcon />
              {analyzing ? 'Extracting parameters...' : 'Extract Structured Fields'}
            </GlassButton>
            {analysis && (
              <span className="lg-badge lg-badge-lavender">
                {analysis.source === 'fallback' ? 'Manual entry' : `Gemini draft: ${5 - analysis.missing_fields.length} of 5 fields extracted`}
              </span>
            )}
          </div>

          {analysis?.co_pilot_message && (
            <div className="lg-alert lg-alert-lavender" role="status">
              <span>{analysis.co_pilot_message}</span>
            </div>
          )}

          <hr style={{ border: 'none', borderTop: '1px solid var(--color-border-hairline)' }} />

          <form onSubmit={handleLaunchCampaign} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <h2 className="text-headline-md">2. Review &amp; confirm parameters</h2>

            <div className="lg-field">
              <label htmlFor="brief-niche">Niche / Product Category</label>
              <input
                id="brief-niche"
                type="text"
                className="lg-input"
                placeholder="e.g., Developer hardware & desk setups"
                value={niche}
                onChange={(e) => editField(setNiche, e.target.value)}
                required
              />
              {analysis?.suggestions?.niche && analysis.suggestions.niche.length > 0 && (
                <div className="brief-suggestions">
                  {analysis.suggestions.niche.map((s) => (
                    <button key={s} type="button" className="lg-chip" onClick={() => editField(setNiche, s)}>
                      {s}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="lg-field">
              <label htmlFor="brief-audience">Target Audience</label>
              <input
                id="brief-audience"
                type="text"
                className="lg-input"
                placeholder="e.g., Software engineers and technical creators"
                value={audience}
                onChange={(e) => editField(setAudience, e.target.value)}
                required
              />
              {analysis?.suggestions?.audience && analysis.suggestions.audience.length > 0 && (
                <div className="brief-suggestions">
                  {analysis.suggestions.audience.map((s) => (
                    <button key={s} type="button" className="lg-chip" onClick={() => editField(setAudience, s)}>
                      {s}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="brief-field-row">
              <div className="lg-field">
                <label htmlFor="brief-budget">Budget Ceiling</label>
                <input
                  id="brief-budget"
                  type="number"
                  min="1"
                  step="any"
                  className="lg-input mono"
                  value={budget}
                  onChange={(e) => editField(setBudget, e.target.value)}
                  required
                />
              </div>
              <div className="lg-field">
                <label htmlFor="brief-reach">Target Reach</label>
                <input
                  id="brief-reach"
                  type="number"
                  min="1"
                  step="1"
                  className="lg-input mono"
                  value={targetReach}
                  onChange={(e) => editField(setTargetReach, e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="brief-field-row">
              <div className="lg-field">
                <label htmlFor="brief-currency">Budget currency</label>
                <select id="brief-currency" className="lg-input" required value={currency}
                  onChange={(e) => editField((v) => setCurrency(v as Currency | ''), e.target.value)}>
                  <option value="">Choose currency</option>
                  {['INR', 'USD', 'EUR', 'GBP'].map((code) => <option key={code}>{code}</option>)}
                </select>
              </div>
              <div className="lg-field">
                <label htmlFor="brief-platform-mode">Platform selection</label>
                <select id="brief-platform-mode" className="lg-input" value={platformMode}
                  onChange={(e) => editField((v) => setPlatformMode(v as PlatformMode), e.target.value)}>
                  <option value="any">All supported platforms</option>
                  <option value="preferred">Prefer selected platforms</option>
                  <option value="required">Require selected platforms</option>
                </select>
              </div>
            </div>
            {platformMode !== 'any' && (
              <fieldset className="brief-field-row">
                <legend>Platforms</legend>
                {(['youtube', 'instagram'] as const).map((platform) => (
                  <label key={platform}>
                    <input type="checkbox" checked={platforms.includes(platform)} onChange={(e) => {
                      setPlatforms(platforms.filter((item) => item !== platform).concat(e.target.checked ? [platform] : []));
                      setConfirmed(false);
                    }} /> {platform === 'youtube' ? 'YouTube' : 'Instagram'}
                  </label>
                ))}
              </fieldset>
            )}
            <div className="lg-field">
              <label htmlFor="brief-location">Location note (optional)</label>
              <input id="brief-location" className="lg-input" maxLength={200} value={location}
                onChange={(e) => editField(setLocation, e.target.value)} />
              <span className="text-body-sm text-muted">Creator location and audience geography are unverified. This note does not filter matches.</span>
            </div>

            <label className="brief-confirm-box">
              <input
                type="checkbox"
                checked={confirmed}
                disabled={analyzing || launching}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              <span>
                I confirm these campaign parameters and want to save this brief and rank matching creators.
              </span>
            </label>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
              <GlassButton type="submit" variant="primary" size="lg" isLoading={launching} disabled={analyzing || Boolean(campaignId && loadedCampaign !== campaignId)}>
                {launching ? 'Saving Campaign...' : campaignId ? 'Save Changes & Rematch' : 'Create Brief & Find Creators'}
              </GlassButton>
              <GlassButton
                variant="ghost"
                disabled={launching || Boolean(campaignId)}
                onClick={() => {
                  promptVersion.current += 1;
                  setPromptText('');
                  setNiche('');
                  setAudience('');
                  setBudget('');
                  setTargetReach('');
                  setCurrency('');
                  setPlatformMode('any');
                  setPlatforms([]);
                  setLocation('');
                  setAnalysis(null);
                  setConfirmed(false);
                  setError(null);
                }}
              >
                Reset Form
              </GlassButton>
            </div>
          </form>
        </SolidEditorial>

        {/* Right: Lavender Hairline Processing Stage + Recent Campaigns */}
        <div className="brief-side-col">
          <GlassLavenderTint className="brief-hairline-box">
            <HairlineIllustration variant={analyzing || launching ? 'matching' : 'brief'} />
            <strong style={{ fontFamily: 'var(--font-label)', fontSize: '0.95rem', color: 'var(--color-on-primary-container)' }}>
              {analyzing
                ? 'Analyzing campaign narrative...'
                : launching
                  ? 'Saving brief and preparing matches...'
                  : 'Structured matching criteria'}
            </strong>
            <p className="text-body-sm" style={{ color: 'var(--color-on-primary-container)' }}>
              Creators are ranked across YouTube and Instagram using your confirmed niche, audience, budget ceiling, and reach target.
            </p>
          </GlassLavenderTint>

          <SolidEditorial style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <h2 className="text-headline-sm">Recent Campaigns</h2>
              <GlassButton variant="ghost" size="sm" onClick={() => navigate('/briefs')}>
                All briefs
              </GlassButton>
            </div>

            {loadingRecent ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div className="lg-skeleton" style={{ height: 48 }} />
                <div className="lg-skeleton" style={{ height: 48 }} />
              </div>
            ) : recentCampaigns.length === 0 ? (
              <p className="text-body-sm text-muted">
                No saved campaigns yet. Complete the brief form to create your first campaign.
              </p>
            ) : (
              <div className="recent-list">
                {recentCampaigns.slice(0, 4).map((camp) => (
                  <button
                    key={camp.id}
                    type="button"
                    className="recent-item"
                    onClick={() => {
                      onCampaignCreated(camp.id);
                      navigate('/creators');
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 600, fontSize: '0.875rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {camp.niche}
                      </div>
                      <div className="text-muted" style={{ fontSize: '0.78rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {camp.audience}
                      </div>
                    </div>
                    <span className="mono" style={{ fontSize: '0.8rem', color: 'var(--color-primary-dim)', flexShrink: 0 }}>
                      {formatCurrency(camp.budget, camp.currency)}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </SolidEditorial>
        </div>
      </div>
    </div>
  );
}
