import { useEffect, useState, type FormEvent } from 'react';
import { authAPI, type PublicAuthConfig, type UserProfile } from '../api/client';
import { acquireRecaptchaToken, loadRecaptchaV3 } from '../utils/recaptcha';
import './Authentication.css';

interface AuthenticationProps {
  onLogin: (profile?: UserProfile) => void;
}

type AuthMode = 'login' | 'signup' | 'forgot' | 'reset' | 'verify';

const EMAIL_REGEX = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;

const EyeIcon = ({ show }: { show: boolean }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    {show ? (
      <>
        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
        <circle cx="12" cy="12" r="3"></circle>
      </>
    ) : (
      <>
        <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
        <line x1="1" y1="1" x2="23" y2="23"></line>
      </>
    )}
  </svg>
);

export function Authentication({ onLogin }: AuthenticationProps) {
  const [authMode, setAuthMode] = useState<AuthMode>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [recoveryToken, setRecoveryToken] = useState('');
  const [verificationToken, setVerificationToken] = useState('');
  const [fullName, setFullName] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [rememberMe, setRememberMe] = useState(false);
  const [error, setError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [authConfig, setAuthConfig] = useState<PublicAuthConfig>({
    recaptcha_enabled: Boolean(import.meta.env.VITE_RECAPTCHA_SITE_KEY),
    recaptcha_site_key: import.meta.env.VITE_RECAPTCHA_SITE_KEY || null,
    google_oauth_enabled: false,
    microsoft_oauth_enabled: false,
    require_email_verification: false,
  });
  const [captchaReady, setCaptchaReady] = useState(false);
  const [captchaError, setCaptchaError] = useState('');

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get('token');
    const authErr = params.get('auth_error');
    const path = window.location.pathname;
    if (path.includes('reset-password') && token) {
      setRecoveryToken(token);
      setAuthMode('reset');
    } else if (path.includes('verify-email')) {
      if (token) setVerificationToken(token);
      setAuthMode('verify');
    } else if (authErr) {
      setError(
        authErr === 'oauth_cancelled'
          ? 'Single sign-on was cancelled. You can try again or sign in with email.'
          : 'Single sign-on could not be completed. Please try again.',
      );
    }

    let mounted = true;
    authAPI
      .getConfig()
      .then((cfg) => {
        if (!mounted) return;
        const siteKey = cfg.recaptcha_site_key || import.meta.env.VITE_RECAPTCHA_SITE_KEY || null;
        setAuthConfig({ ...cfg, recaptcha_site_key: siteKey });
        if (cfg.recaptcha_enabled && siteKey) {
          loadRecaptchaV3(siteKey)
            .then(() => {
              if (mounted) setCaptchaReady(true);
            })
            .catch((err: unknown) => {
              if (mounted) setCaptchaError(err instanceof Error ? err.message : 'reCAPTCHA failed to load.');
            });
        }
      })
      .catch(() => {
        // Keep safe defaults if /auth/config is unreachable
      });

    return () => {
      mounted = false;
    };
  }, []);

  const switchMode = (mode: AuthMode) => {
    setAuthMode(mode);
    setError('');
    setSuccessMessage('');
  };

  const handleAuthSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccessMessage('');

    const trimmedEmail = email.trim();
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please provide a valid email address (e.g., user@company.com).');
      return;
    }

    if (authMode === 'signup' && password.length < 10) {
      setError('Password must be at least 10 characters and include uppercase, lowercase, and a number.');
      return;
    }

    setLoading(true);
    try {
      let recaptchaToken: string | undefined;
      if (authConfig.recaptcha_enabled) {
        if (!authConfig.recaptcha_site_key) {
          throw new Error('Security verification (reCAPTCHA) is enabled but site key is missing.');
        }
        // Acquire a fresh action-scoped token on every attempt (auto-renews after failure/expiry)
        recaptchaToken = await acquireRecaptchaToken(
          authConfig.recaptcha_site_key,
          authMode === 'signup' ? 'register' : 'login',
        );
      }

      if (authMode === 'signup') {
        if (!fullName.trim()) {
          setError('Full Name is required.');
          setLoading(false);
          return;
        }
        const regRes = await authAPI.register(
          trimmedEmail,
          password,
          fullName.trim(),
          companyName.trim(),
          recaptchaToken,
        );
        if (regRes.verification_required || authConfig.require_email_verification) {
          switchMode('verify');
          setSuccessMessage(regRes.message);
        } else {
          const loginCaptcha = authConfig.recaptcha_enabled && authConfig.recaptcha_site_key
            ? await acquireRecaptchaToken(authConfig.recaptcha_site_key, 'login')
            : undefined;
          const loginRes = await authAPI.login(trimmedEmail, password, rememberMe, loginCaptcha);
          onLogin(loginRes.profile);
        }
      } else {
        const res = await authAPI.login(trimmedEmail, password, rememberMe, recaptchaToken);
        onLogin(res.profile);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Authentication failed. Please check your credentials.');
    } finally {
      setLoading(false);
    }
  };

  const handleForgotSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccessMessage('');

    const trimmedEmail = email.trim();
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please provide a valid email address.');
      return;
    }

    setLoading(true);
    try {
      const res = await authAPI.forgotPassword(trimmedEmail);
      setSuccessMessage(res.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to request password recovery.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccessMessage('');

    if (!recoveryToken.trim()) {
      setError('Please provide your recovery token from your email.');
      return;
    }
    if (newPassword.length < 10) {
      setError('New password must be at least 10 characters with uppercase, lowercase, and a number.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }

    setLoading(true);
    try {
      const res = await authAPI.resetPassword(recoveryToken.trim(), newPassword);
      switchMode('login');
      setSuccessMessage(res.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to reset password. Token may be invalid or expired.');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifySubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccessMessage('');

    if (!verificationToken.trim()) {
      setError('Please enter the verification token from your email.');
      return;
    }

    setLoading(true);
    try {
      const res = await authAPI.verifyEmail(verificationToken.trim());
      switchMode('login');
      setSuccessMessage(res.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Email verification failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleResendVerification = async () => {
    setError('');
    setSuccessMessage('');
    const trimmedEmail = email.trim();
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Enter your registered email address below to resend the verification link.');
      return;
    }
    setLoading(true);
    try {
      const res = await authAPI.resendVerification(trimmedEmail);
      setSuccessMessage(res.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to resend verification email.');
    } finally {
      setLoading(false);
    }
  };

  const startOAuth = (provider: 'google' | 'microsoft') => {
    window.location.assign(authAPI.getOAuthStartUrl(provider));
  };

  return (
    <div className="auth-container">
      <div className="auth-panel-left">
        <div className="brand-overlay">
          <div className="brand-header">
            <span className="brand-logo-icon">◈</span>
            <span className="brand-title">MatchInfluence</span>
          </div>
          <p className="brand-tagline">AI-Powered Influencer Matching Engine</p>

          <div className="social-proof-container">
            <div className="proof-card animate-slide-up">
              <span className="proof-stat">384-D</span>
              <span className="proof-label">Semantic Vector Search</span>
            </div>
            <div className="proof-card animate-slide-up" style={{ animationDelay: '0.15s' }}>
              <span className="proof-stat">Audited</span>
              <span className="proof-label">Deterministic Scoring</span>
            </div>
          </div>
        </div>
        <div className="ambient-background-mesh"></div>
      </div>

      <div className="auth-panel-right">
        <div className="auth-card animate-fade-in">
          {authMode === 'forgot' && (
            <>
              <div className="auth-header">
                <h1 className="text-headline-md">Account Recovery</h1>
                <p className="text-body-sm text-muted">Enter your registered email to receive password recovery instructions.</p>
              </div>

              {error && <div className="auth-error-badge">{error}</div>}
              {successMessage && (
                <div className="badge badge-primary" style={{ padding: '12px', marginBottom: '16px', borderRadius: '8px', width: '100%', background: 'var(--color-primary-container)', color: 'var(--color-on-primary-container)' }}>
                  {successMessage}
                </div>
              )}

              <form className="auth-form" onSubmit={handleForgotSubmit}>
                <div className="input-group">
                  <label htmlFor="email-recovery">Email Address</label>
                  <input
                    id="email-recovery"
                    type="email"
                    className="input-field"
                    placeholder="you@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>

                <button type="submit" className="btn btn-primary btn-lg submit-btn" disabled={loading}>
                  {loading ? <span className="spinner"></span> : 'Send Recovery Link'}
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-lg submit-btn"
                  style={{ marginTop: '8px' }}
                  onClick={() => switchMode('reset')}
                >
                  Have a recovery token? Reset Password
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-lg submit-btn"
                  style={{ marginTop: '8px' }}
                  onClick={() => switchMode('login')}
                >
                  ← Back to Sign In
                </button>
              </form>
            </>
          )}

          {authMode === 'reset' && (
            <>
              <div className="auth-header">
                <h1 className="text-headline-md">Set New Password</h1>
                <p className="text-body-sm text-muted">Enter your single-use recovery token and choose a strong password.</p>
              </div>

              {error && <div className="auth-error-badge">{error}</div>}
              {successMessage && (
                <div className="badge badge-primary" style={{ padding: '12px', marginBottom: '16px', borderRadius: '8px', width: '100%', background: 'var(--color-primary-container)', color: 'var(--color-on-primary-container)' }}>
                  {successMessage}
                </div>
              )}

              <form className="auth-form" onSubmit={handleResetSubmit}>
                <div className="input-group">
                  <label htmlFor="recovery-token">Recovery Token</label>
                  <input
                    id="recovery-token"
                    type="text"
                    className="input-field"
                    placeholder="Paste recovery token from email"
                    value={recoveryToken}
                    onChange={(e) => setRecoveryToken(e.target.value)}
                    required
                  />
                </div>
                <div className="input-group">
                  <label htmlFor="new-password">New Password (10+ chars, upper/lower/number)</label>
                  <div className="password-wrapper">
                    <input
                      id="new-password"
                      type={showPassword ? 'text' : 'password'}
                      className="input-field"
                      placeholder="••••••••••"
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      required
                    />
                    <button type="button" className="password-toggle" onClick={() => setShowPassword(!showPassword)} title={showPassword ? 'Hide password' : 'Show password'}>
                      <EyeIcon show={showPassword} />
                    </button>
                  </div>
                </div>
                <div className="input-group">
                  <label htmlFor="confirm-password">Confirm New Password</label>
                  <div className="password-wrapper">
                    <input
                      id="confirm-password"
                      type={showPassword ? 'text' : 'password'}
                      className="input-field"
                      placeholder="••••••••••"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      required
                    />
                  </div>
                </div>

                <button type="submit" className="btn btn-primary btn-lg submit-btn" disabled={loading}>
                  {loading ? <span className="spinner"></span> : 'Update & Reset Password'}
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-lg submit-btn"
                  style={{ marginTop: '8px' }}
                  onClick={() => switchMode('login')}
                >
                  ← Back to Sign In
                </button>
              </form>
            </>
          )}

          {authMode === 'verify' && (
            <>
              <div className="auth-header">
                <h1 className="text-headline-md">Verify Email</h1>
                <p className="text-body-sm text-muted">Enter the verification token sent to your email address.</p>
              </div>

              {error && <div className="auth-error-badge">{error}</div>}
              {successMessage && (
                <div className="badge badge-primary" style={{ padding: '12px', marginBottom: '16px', borderRadius: '8px', width: '100%', background: 'var(--color-primary-container)', color: 'var(--color-on-primary-container)' }}>
                  {successMessage}
                </div>
              )}

              <form className="auth-form" onSubmit={handleVerifySubmit}>
                <div className="input-group">
                  <label htmlFor="verify-email-addr">Email Address (for resend)</label>
                  <input
                    id="verify-email-addr"
                    type="email"
                    className="input-field"
                    placeholder="you@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="input-group">
                  <label htmlFor="verify-token">Verification Token</label>
                  <input
                    id="verify-token"
                    type="text"
                    className="input-field"
                    placeholder="Paste verification token"
                    value={verificationToken}
                    onChange={(e) => setVerificationToken(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-lg submit-btn" disabled={loading}>
                  {loading ? <span className="spinner"></span> : 'Verify Email'}
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-lg submit-btn"
                  style={{ marginTop: '8px' }}
                  disabled={loading}
                  onClick={handleResendVerification}
                >
                  Resend Verification Email
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-lg submit-btn"
                  style={{ marginTop: '8px' }}
                  onClick={() => switchMode('login')}
                >
                  ← Back to Sign In
                </button>
              </form>
            </>
          )}

          {(authMode === 'login' || authMode === 'signup') && (
            <>
              <div className="auth-header">
                <h1 className="text-headline-md">{authMode === 'signup' ? 'Create Account' : 'Welcome Back'}</h1>
                <p className="text-body-sm text-muted">
                  {authMode === 'signup'
                    ? 'Establish your workspace and profile credentials today.'
                    : 'Sign in to access your campaign workspace.'}
                </p>
              </div>

              <div className="auth-tabs">
                <button
                  type="button"
                  className={`auth-tab ${authMode === 'login' ? 'active' : ''}`}
                  onClick={() => switchMode('login')}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  className={`auth-tab ${authMode === 'signup' ? 'active' : ''}`}
                  onClick={() => switchMode('signup')}
                >
                  Create Account
                </button>
              </div>

              {error && <div className="auth-error-badge">{error}</div>}
              {successMessage && (
                <div className="badge badge-primary" style={{ padding: '12px', marginBottom: '16px', borderRadius: '8px', width: '100%', background: 'var(--color-success)', color: '#fff', textAlign: 'center' }}>
                  ✓ {successMessage}
                </div>
              )}

              <form className="auth-form" onSubmit={handleAuthSubmit}>
                {authMode === 'signup' && (
                  <>
                    <div className="input-group">
                      <label htmlFor="fullName">Full Name</label>
                      <input
                        id="fullName"
                        type="text"
                        className="input-field"
                        placeholder="Jane Doe"
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        required
                      />
                    </div>
                    <div className="input-group">
                      <label htmlFor="companyName">Company / Agency (Optional)</label>
                      <input
                        id="companyName"
                        type="text"
                        className="input-field"
                        placeholder="Acme Marketing"
                        value={companyName}
                        onChange={(e) => setCompanyName(e.target.value)}
                      />
                    </div>
                  </>
                )}

                <div className="input-group">
                  <label htmlFor="email">Email Address</label>
                  <input
                    id="email"
                    type="email"
                    className="input-field"
                    placeholder="you@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>

                <div className="input-group">
                  <label htmlFor="password">Password</label>
                  <div className="password-wrapper">
                    <input
                      id="password"
                      type={showPassword ? 'text' : 'password'}
                      className="input-field"
                      placeholder="••••••••••"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                    <button type="button" className="password-toggle" onClick={() => setShowPassword(!showPassword)} title={showPassword ? 'Hide password' : 'Show password'}>
                      <EyeIcon show={showPassword} />
                    </button>
                  </div>
                </div>

                <div className="auth-options">
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                    />
                    <span className="text-label-sm">Remember this device</span>
                  </label>
                  {authMode === 'login' && (
                    <a
                      href="#forgot"
                      className="text-label-sm forgot-link"
                      onClick={(e) => {
                        e.preventDefault();
                        switchMode('forgot');
                      }}
                    >
                      Forgot password?
                    </a>
                  )}
                </div>

                {captchaError && <div className="auth-error-badge">{captchaError}</div>}
                {authConfig.recaptcha_enabled && !captchaReady && !captchaError && (
                  <p className="text-body-sm text-muted" style={{ marginBottom: '8px' }}>
                    Initializing reCAPTCHA v3 protection…
                  </p>
                )}

                <button type="submit" className="btn btn-primary btn-lg submit-btn" disabled={loading}>
                  {loading ? <span className="spinner"></span> : authMode === 'signup' ? 'Create Account' : 'Sign In'}
                </button>
              </form>

              {(authConfig.google_oauth_enabled || authConfig.microsoft_oauth_enabled) && (
                <>
                  <div className="divider">
                    <span>or continue with</span>
                  </div>

                  <div className="social-login-group">
                    {authConfig.google_oauth_enabled && (
                      <button type="button" className="btn btn-outline social-btn" onClick={() => startOAuth('google')}>
                        <svg width="20" height="20" viewBox="0 0 24 24" style={{ marginRight: '8px' }}>
                          <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                          <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                          <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
                          <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
                        </svg>
                        Google
                      </button>
                    )}
                    {authConfig.microsoft_oauth_enabled && (
                      <button type="button" className="btn btn-outline social-btn" onClick={() => startOAuth('microsoft')}>
                        <svg width="20" height="20" viewBox="0 0 21 21" style={{ marginRight: '8px' }}>
                          <rect x="1" y="1" width="9" height="9" fill="#f25022" />
                          <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
                          <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
                          <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
                        </svg>
                        Microsoft
                      </button>
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
