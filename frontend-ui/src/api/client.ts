const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export class ApiError extends Error {
  status: number;
  isTransient: boolean;

  constructor(message: string, status: number, isTransient: boolean = false) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.isTransient = isTransient;
  }
}

const TRANSIENT_STATUSES = new Set([408, 429, 502, 503, 504]);

export type RefreshOutcome = 'refreshed' | 'expired' | 'transient';

function isTransientRefreshStatus(status: number): boolean {
  return status === 0 || status === 408 || status === 429 || status >= 500;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  skipAuthRefresh?: boolean;
}

let refreshInFlight: Promise<RefreshOutcome> | null = null;
let sessionExpiredHandler: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null) {
  sessionExpiredHandler = handler;
}

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

async function performSingleFlightRefresh(): Promise<RefreshOutcome> {
  const csrf = getCookie('csrf_token');
  if (!csrf) {
    return 'expired';
  }
  if (!refreshInFlight) {
    refreshInFlight = (async (): Promise<RefreshOutcome> => {
      const attemptRefresh = async (): Promise<RefreshOutcome> => {
        try {
          const res = await fetch(`${API_BASE}/auth/refresh`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'X-CSRF-Token': csrf },
          });
          if (res.ok) {
            return 'refreshed';
          }
          if (isTransientRefreshStatus(res.status)) {
            return 'transient';
          }
          return 'expired';
        } catch {
          return 'transient';
        }
      };

      try {
        let outcome = await attemptRefresh();
        if (outcome === 'transient') {
          await new Promise((resolve) => setTimeout(resolve, 800));
          outcome = await attemptRefresh();
        }
        return outcome;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

async function request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, headers = {}, skipAuthRefresh = false } = options;

  const buildConfig = (): RequestInit => {
    const reqHeaders: Record<string, string> = {
      'Content-Type': 'application/json',
      ...headers,
    };
    if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
      const csrf = getCookie('csrf_token');
      if (csrf) {
        reqHeaders['X-CSRF-Token'] = csrf;
      }
    }
    const config: RequestInit = {
      method,
      credentials: 'include',
      headers: reqHeaders,
    };
    if (body !== undefined) {
      config.body = JSON.stringify(body);
    }
    return config;
  };

  const executeFetch = async (): Promise<Response> => {
    try {
      return await fetch(`${API_BASE}${endpoint}`, buildConfig());
    } catch {
      throw new ApiError(
        'Unable to reach workspace. The service may be waking from idle.',
        0,
        true,
      );
    }
  };

  let response = await executeFetch();

  if (method === 'GET' && TRANSIENT_STATUSES.has(response.status)) {
    await new Promise((resolve) => setTimeout(resolve, 800));
    response = await executeFetch();
  }

  if (
    response.status === 401 &&
    !skipAuthRefresh &&
    !endpoint.startsWith('/auth/login') &&
    !endpoint.startsWith('/auth/register') &&
    !endpoint.startsWith('/auth/refresh')
  ) {
    const outcome = await performSingleFlightRefresh();
    if (outcome === 'refreshed') {
      response = await executeFetch();
    } else if (outcome === 'transient') {
      throw new ApiError(
        'Workspace temporarily unavailable while refreshing session. Please retry.',
        503,
        true,
      );
    } else if (sessionExpiredHandler) {
      sessionExpiredHandler();
    }
  }

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Network error' }));
    const detail =
      typeof error.detail === 'string'
        ? error.detail
        : error.detail?.message || `HTTP ${response.status}`;
    throw new ApiError(detail, response.status, TRANSIENT_STATUSES.has(response.status));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json();
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  company_or_agency?: string | null;
  avatar_url?: string | null;
  is_email_verified?: boolean;
  role?: string;
}

export interface PublicAuthConfig {
  recaptcha_enabled: boolean;
  recaptcha_site_key?: string | null;
  google_oauth_enabled: boolean;
  microsoft_oauth_enabled: boolean;
  require_email_verification: boolean;
}

export const authAPI = {
  getConfig: () =>
    request<PublicAuthConfig>('/auth/config', {
      method: 'GET',
      skipAuthRefresh: true,
    }),

  register: (
    email: string,
    password: string,
    full_name?: string,
    company_or_agency?: string,
    recaptcha_token?: string,
  ) =>
    request<{ status: string; message: string; user_id: string; verification_required?: boolean }>(
      '/auth/register',
      {
        method: 'POST',
        skipAuthRefresh: true,
        body: { email, password, full_name, company_or_agency, recaptcha_token },
      },
    ),

  login: async (email: string, password: string, remember_me: boolean = false, recaptcha_token?: string) => {
    clearSessionMatchCache();
    return request<{ status: string; message: string; profile?: UserProfile }>('/auth/login', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { email, password, remember_me, recaptcha_token },
    });
  },

  getOAuthStartUrl: (provider: 'google' | 'microsoft') => `${API_BASE}/auth/oauth/${provider}/start`,

  refresh: async () => (await performSingleFlightRefresh()) === 'refreshed',

  logout: async () => {
    try {
      return await request<{ status: string; message: string }>('/auth/logout', {
        method: 'POST',
        skipAuthRefresh: true,
      });
    } finally {
      clearSessionMatchCache();
    }
  },

  getProfile: () => request<UserProfile>('/auth/me'),

  updateProfile: (data: { full_name?: string; company_or_agency?: string; avatar_url?: string }) =>
    request<UserProfile>('/auth/me', {
      method: 'PUT',
      body: data,
    }),

  verifyEmail: (token: string) =>
    request<{ status: string; message: string }>('/auth/verify-email', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { token },
    }),

  resendVerification: (email: string) =>
    request<{ status: string; message: string }>('/auth/resend-verification', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { email },
    }),

  forgotPassword: (email: string) =>
    request<{ status: string; message: string }>('/auth/forgot-password', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { email },
    }),

  resetPassword: (token: string, new_password: string) =>
    request<{ status: string; message: string }>('/auth/reset-password', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { token, new_password },
    }),
};

// Campaigns / Briefs
export type Currency = 'INR' | 'USD' | 'EUR' | 'GBP';
export type Platform = 'youtube' | 'instagram';
export type PlatformMode = 'any' | 'preferred' | 'required';

export interface Campaign {
  id: string;
  niche: string;
  audience: string;
  budget: number;
  currency: Currency | null;
  platforms: Platform[];
  platform_mode: PlatformMode;
  location: string | null;
  revision: number;
  target_reach: number;
  brief_text: string | null;
}

export type CampaignInput = Omit<Campaign, 'id' | 'revision' | 'currency'> & { currency: Currency };

export interface BriefAnalysis {
  niche: string | null;
  audience: string | null;
  budget: number | null;
  target_reach: number | null;
  currency?: Currency | null;
  source?: 'gemini' | 'fallback';
  missing_fields: string[];
  suggestions: Record<string, string[]>;
  is_complete: boolean;
  co_pilot_message: string;
}

export interface CampaignListPayload {
  items: Campaign[];
  total: number;
  limit?: number;
  offset?: number;
  matching_context_version?: string | null;
}

export const campaignAPI = {
  create: async (data: CampaignInput) => {
    const created = await request<Campaign>('/campaigns', { method: 'POST', body: data });
    invalidateCampaignMatchCache(created.id);
    return created;
  },

  get: (id: string) => request<Campaign>(`/campaigns/${encodeURIComponent(id)}`),
  update: async (id: string, data: CampaignInput) => {
    invalidateCampaignMatchCache(id);
    const updated = await request<Campaign>(
      `/campaigns/${encodeURIComponent(id)}`, { method: 'PUT', body: { ...data, confirmed: true } },
    );
    invalidateCampaignMatchCache(updated.id);
    return updated;
  },
  listWithContext: () => request<CampaignListPayload>('/campaigns'),
  list: async (): Promise<Campaign[]> => {
    const res = await campaignAPI.listWithContext();
    return res.items || [];
  },

  analyze: (prompt: string) =>
    request<BriefAnalysis>('/campaigns/analyze', { method: 'POST', body: { prompt } }),

  generate: async (prompt: string, confirmed: boolean = false) => {
    const generated = await request<Campaign>('/campaigns/generate', { method: 'POST', body: { prompt, confirmed } });
    if (generated?.id) {
      invalidateCampaignMatchCache(generated.id);
    } else {
      clearSessionMatchCache();
    }
    return generated;
  },
};

// Matching
export type DataConfidenceTier = 'High' | 'Medium' | 'Low';

export interface MatchResult {
  rank: number;
  influencer_id: string;
  username: string;
  platform: string;
  follower_count: number;
  engagement_rate: number | null;
  composite_score: number;
  semantic_score: number;
  authenticity_score: number | null;
  relevance_score?: number | null;
  data_confidence?: number | null;
  data_confidence_tier?: DataConfidenceTier | null;
  data_quality_reasons?: string[];
  recommendation_evidence?: string[];
  cpe: number | null;
  price_per_post: number | null;
  price_currency: Currency | null;
  budget_fit: boolean | null;
  reach_fit: boolean | null;
  pricing_available: boolean;
  engagement_available: boolean;
  explanation: string | null;
  explanation_source?: 'deterministic' | 'gemini' | null;
}

export interface MatchResponse {
  match_run_id: string;
  campaign_id: string;
  ranking_algorithm_version?: string | null;
  matching_context_version?: string | null;
  matches_found: number;
  results: MatchResult[];
}

export const matchAPI = {
  run: (campaignId: string, numResults: number = 10, idempotencyKey?: string) =>
    request<MatchResponse>('/match', {
      method: 'POST',
      body: {
        campaign_id: campaignId,
        num_results: numResults,
        idempotency_key: idempotencyKey,
        include_explanations: false,
      },
    }),
};

const SESSION_MATCH_CACHE_TTL_MS = 60_000;
const SESSION_MATCH_CACHE_MAX_ENTRIES = 32;

interface SessionMatchCacheEntry {
  value: MatchResponse;
  expiresAt: number;
  campaignId: string;
}

const _sessionMatchCache = new Map<string, SessionMatchCacheEntry>();

export function getCachedMatchResponse(key: string, now: number = Date.now()): MatchResponse | undefined {
  const entry = _sessionMatchCache.get(key);
  if (!entry) {
    return undefined;
  }
  if (entry.expiresAt <= now) {
    _sessionMatchCache.delete(key);
    return undefined;
  }
  return entry.value;
}

export function setCachedMatchResponse(
  key: string,
  value: MatchResponse,
  ttlMs: number = SESSION_MATCH_CACHE_TTL_MS,
): void {
  if (_sessionMatchCache.size >= SESSION_MATCH_CACHE_MAX_ENTRIES) {
    const oldest = _sessionMatchCache.keys().next().value;
    if (oldest !== undefined) _sessionMatchCache.delete(oldest);
  }
  _sessionMatchCache.set(key, {
    value,
    expiresAt: Date.now() + Math.max(0, ttlMs),
    campaignId: value.campaign_id,
  });
}

export function invalidateCampaignMatchCache(campaignId: string): void {
  for (const [key, entry] of _sessionMatchCache.entries()) {
    if (entry.campaignId === campaignId || key.startsWith(`${campaignId}:`)) {
      _sessionMatchCache.delete(key);
    }
  }
}

export function clearSessionMatchCache(): void {
  _sessionMatchCache.clear();
}

// Analytics
export interface DataCoverageSummary {
  total_matched: number;
  high_confidence_count: number;
  medium_confidence_count: number;
  low_confidence_count: number;
  avg_relevance_score: number | null;
  avg_data_confidence: number | null;
  engagement_available_count: number;
  pricing_available_count: number;
}

export interface AnalyticsData {
  campaign_id: string;
  latest_match_run_id?: string | null;
  ranking_algorithm_version?: string | null;
  currency: Currency | null;
  stale: boolean;
  data_coverage_summary?: DataCoverageSummary;
  match_runs: Array<{
    id: string;
    revision: number;
    ranking_algorithm_version?: string | null;
    matches_found: number;
    created_at: string;
  }>;
  fit_authenticity_map: Array<{
    username: string;
    platform: string;
    x_authenticity: number | null;
    y_composite_fit: number;
    relevance_score?: number | null;
    data_confidence?: number | null;
    data_confidence_tier?: DataConfidenceTier | null;
    z_reach: number;
  }>;
  cpe_ranking: Array<{
    username: string;
    platform: string;
    cpe: number | null;
    pricing_available?: boolean;
    followers: number;
  }>;
  history_logs: Array<{
    engagement_available: boolean;
    match_id: string;
    username: string;
    platform: string;
    rank: number;
    composite_score: number;
    authenticity_score: number | null;
    semantic_score: number;
    relevance_score?: number | null;
    data_confidence?: number | null;
    data_confidence_tier?: DataConfidenceTier | null;
    data_quality_reasons?: string[];
    recommendation_evidence?: string[];
    explanation_source?: string | null;
    cpe: number | null;
    created_at: string | null;
  }>;
}

export const analyticsAPI = {
  get: (campaignId: string) =>
    request<AnalyticsData>(`/campaigns/${campaignId}/analytics`),
};

// Persistent Shortlists, Comparison & Feedback (CP-13B)
export type ShortlistStatus = 'shortlisted' | 'reviewing' | 'approved' | 'rejected';
export type FeedbackVerdict = 'relevant' | 'not_a_fit' | 'shortlisted';

export interface ShortlistItem {
  id: string;
  campaign_id: string;
  influencer_id: string;
  status: ShortlistStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
  username?: string | null;
  full_name?: string | null;
  platform?: string | null;
  follower_count?: number | null;
  engagement_rate?: number | null;
  price_per_post?: number | null;
  price_currency?: string | null;
}

export interface ShortlistListResponse {
  campaign_id: string;
  total: number;
  limit: number;
  offset: number;
  items: ShortlistItem[];
}

export interface ComparisonCreator {
  influencer_id: string;
  username: string;
  full_name: string | null;
  platform: string;
  niche_tags: string[];
  follower_count: number;
  engagement_rate: number | null;
  engagement_available: boolean;
  price_per_post: number | null;
  price_currency: string | null;
  pricing_available: boolean;
  verified_rate_available: boolean;
  verified_rate_minor_units: number | null;
  verified_rate_currency: string | null;
  score_status: 'current' | 'outdated' | 'unavailable';
  score_status_note: string | null;
  relevance_score: number | null;
  overall_score: number | null;
  data_confidence: number;
  data_confidence_tier: DataConfidenceTier;
  data_quality_reasons: string[];
  recommendation_evidence: string[];
  data_freshness: string | null;
  missing_information: string[];
  shortlist_status: ShortlistStatus | null;
  shortlist_notes: string | null;
}

export interface CreatorComparisonResponse {
  campaign_id: string;
  campaign_revision: number;
  compared_count: number;
  budget_optimizer_available: boolean;
  budget_optimizer_disabled_reason: string | null;
  creators: ComparisonCreator[];
}

export interface FeedbackItem {
  id: string;
  campaign_id: string;
  match_run_id: string | null;
  influencer_id: string;
  verdict: FeedbackVerdict;
  reason_code: string | null;
  notes: string | null;
  created_at: string;
}

export interface FeedbackListResponse {
  campaign_id: string;
  total: number;
  limit: number;
  offset: number;
  items: FeedbackItem[];
}

export const shortlistAPI = {
  list: (campaignId: string, limit = 50, offset = 0) =>
    request<ShortlistListResponse>(
      `/campaigns/${encodeURIComponent(campaignId)}/shortlist?limit=${limit}&offset=${offset}`,
    ),

  add: (
    campaignId: string,
    payload: { influencer_id: string; status?: ShortlistStatus; notes?: string | null },
  ) =>
    request<ShortlistItem>(`/campaigns/${encodeURIComponent(campaignId)}/shortlist`, {
      method: 'POST',
      body: payload,
    }),

  update: (
    campaignId: string,
    itemId: string,
    payload: { status?: ShortlistStatus; notes?: string | null },
  ) =>
    request<ShortlistItem>(
      `/campaigns/${encodeURIComponent(campaignId)}/shortlist/${encodeURIComponent(itemId)}`,
      {
        method: 'PATCH',
        body: payload,
      },
    ),

  remove: (campaignId: string, itemId: string) =>
    request<void>(
      `/campaigns/${encodeURIComponent(campaignId)}/shortlist/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' },
    ),

  compare: (campaignId: string, influencerIds: string[]) => {
    const qs = influencerIds.map((id) => `influencer_ids=${encodeURIComponent(id)}`).join('&');
    return request<CreatorComparisonResponse>(
      `/campaigns/${encodeURIComponent(campaignId)}/compare?${qs}`,
    );
  },

  submitFeedback: (
    campaignId: string,
    payload: {
      influencer_id: string;
      match_run_id?: string | null;
      verdict: FeedbackVerdict;
      reason_code?: string | null;
      notes?: string | null;
    },
  ) =>
    request<FeedbackItem>(`/campaigns/${encodeURIComponent(campaignId)}/feedback`, {
      method: 'POST',
      body: payload,
    }),

  listFeedback: (campaignId: string, limit = 50, offset = 0) =>
    request<FeedbackListResponse>(
      `/campaigns/${encodeURIComponent(campaignId)}/feedback?limit=${limit}&offset=${offset}`,
    ),
};

// Influencers
export const influencerAPI = {
  list: async (): Promise<unknown[]> => {
    const res = await request<{ items: unknown[]; total: number }>('/influencers');
    return res.items || [];
  },
  ingest: (targetId: string, platform: string) =>
    request('/influencers/ingest', {
      method: 'POST',
      body: { target_id: targetId, platform },
    }),
};

export const healthAPI = {
  ready: () =>
    request<{ status: string }>('/health/ready', {
      method: 'GET',
      skipAuthRefresh: true,
    }),
};
