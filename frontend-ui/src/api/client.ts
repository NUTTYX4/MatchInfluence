const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  skipAuthRefresh?: boolean;
}

let refreshInFlight: Promise<boolean> | null = null;
let sessionExpiredHandler: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null) {
  sessionExpiredHandler = handler;
}

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

async function performSingleFlightRefresh(): Promise<boolean> {
  const csrf = getCookie('csrf_token');
  if (!csrf) {
    return false;
  }
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'X-CSRF-Token': csrf },
        });
        return res.ok;
      } catch {
        return false;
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

  let response = await fetch(`${API_BASE}${endpoint}`, buildConfig());

  if (
    response.status === 401 &&
    !skipAuthRefresh &&
    !endpoint.startsWith('/auth/login') &&
    !endpoint.startsWith('/auth/register') &&
    !endpoint.startsWith('/auth/refresh')
  ) {
    const refreshed = await performSingleFlightRefresh();
    if (refreshed) {
      response = await fetch(`${API_BASE}${endpoint}`, buildConfig());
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
    throw new Error(detail);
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

  login: (email: string, password: string, remember_me: boolean = false, recaptcha_token?: string) =>
    request<{ status: string; message: string; profile?: UserProfile }>('/auth/login', {
      method: 'POST',
      skipAuthRefresh: true,
      body: { email, password, remember_me, recaptcha_token },
    }),

  getOAuthStartUrl: (provider: 'google' | 'microsoft') => `${API_BASE}/auth/oauth/${provider}/start`,

  refresh: () => performSingleFlightRefresh(),

  logout: () =>
    request<{ status: string; message: string }>('/auth/logout', {
      method: 'POST',
      skipAuthRefresh: true,
    }),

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

export const campaignAPI = {
  create: (data: CampaignInput) =>
    request<Campaign>('/campaigns', { method: 'POST', body: data }),

  get: (id: string) => request<Campaign>(`/campaigns/${encodeURIComponent(id)}`),
  update: (id: string, data: CampaignInput) => request<Campaign>(
    `/campaigns/${encodeURIComponent(id)}`, { method: 'PUT', body: { ...data, confirmed: true } },
  ),
  list: async (): Promise<Campaign[]> => {
    const res = await request<{ items: Campaign[]; total: number }>('/campaigns');
    return res.items || [];
  },

  analyze: (prompt: string) =>
    request<BriefAnalysis>('/campaigns/analyze', { method: 'POST', body: { prompt } }),

  generate: (prompt: string, confirmed: boolean = false) =>
    request<Campaign>('/campaigns/generate', { method: 'POST', body: { prompt, confirmed } }),
};

// Matching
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

// Analytics
export interface AnalyticsData {
  campaign_id: string;
  latest_match_run_id?: string | null;
  currency: Currency | null;
  stale: boolean;
  match_runs: Array<{ id: string; revision: number; matches_found: number; created_at: string }>;
  fit_authenticity_map: Array<{
    username: string;
    platform: string;
    x_authenticity: number | null;
    y_composite_fit: number;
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
    cpe: number | null;
    created_at: string | null;
  }>;
}

export const analyticsAPI = {
  get: (campaignId: string) =>
    request<AnalyticsData>(`/campaigns/${campaignId}/analytics`),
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
