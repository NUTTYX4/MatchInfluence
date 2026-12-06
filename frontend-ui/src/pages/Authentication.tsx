import { useEffect, useState, type FormEvent } from 'react';
import { authAPI, type PublicAuthConfig, type UserProfile } from '../api/client';
import {
  GlassButton,
  GlassElevated,
  GlassLavenderTint,
  GlassSegmentedControl,
  GlassSubtle,
} from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';
import { BrandMarkIcon, EyeToggleIcon } from '../components/ui/Icons';
import { acquireRecaptchaToken, loadRecaptchaV3 } from '../utils/recaptcha';
import './Authentication.css';

interface AuthenticationProps {
  onLogin: (profile?: UserProfile) => void;
}

type AuthMode = 'login' | 'signup' | 'forgot' | 'reset' | 'verify';

const EMAIL_REGEX = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;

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
        // Keep safe defaults when /auth/config is unreachable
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
      setError('Please enter a valid work email address (for example, name@company.com).');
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
          throw new Error('Security verification (reCAPTCHA) is enabled but its site key is missing.');
        }
        recaptchaToken = await acquireRecaptchaToken(
          authConfig.recaptcha_site_key,
          authMode === 'signup' ? 'register' : 'login',
        );
      }

      if (authMode === 'signup') {
        if (!fullName.trim()) {
          setError('Full name is required.');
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
          const loginCaptcha =
            authConfig.recaptcha_enabled && authConfig.recaptcha_site_key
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
      setError('Please enter a valid email address.');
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
      setError('Please enter the recovery token from your email.');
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

  const showAnyOAuth = authConfig.google_oauth_enabled || authConfig.microsoft_oauth_enabled;

  return (
    <main className="auth-shell">
      <section className="auth-hero" aria-label="MatchInfluence overview">
        <div className="auth-brand">
          <BrandMarkIcon style={{ width: 34, height: 34 }} />
          <span className="auth-brand-title">MatchInfluence</span>
        </div>

        <h1 className="auth-headline">Creator discovery built for calm, decisive brand teams.</h1>
        <p className="auth-subcopy">
          Turn natural-language campaign briefs into ranked YouTube and Instagram creator shortlists with transparent budget fit and audience quality signals.
        </p>

        <div className="auth-feature-strip">
          <GlassSubtle className="auth-feature-tile">
            <strong>Brief-to-shortlist clarity</strong>
            <span>Confirm extracted budget and reach goals before running matches.</span>
          </GlassSubtle>
          <GlassSubtle className="auth-feature-tile">
            <strong>Honest creator metrics</strong>
            <span>Missing rate cards and engagement figures are shown clearly, never guessed.</span>
          </GlassSubtle>
        </div>

        <GlassLavenderTint className="auth-hairline-stage">
          <HairlineIllustration variant="auth" />
          <div>
            <strong style={{ display: 'block', fontFamily: 'var(--font-label)', fontSize: '0.9rem', color: 'var(--color-on-primary-container)' }}>
              Serene Logic workspace
            </strong>
            <p className="text-body-sm" style={{ color: 'var(--color-on-primary-container)', marginTop: 4 }}>
              Server-side session security, scoped campaign workspaces, and deterministic match ranking.
            </p>
          </div>
        </GlassLavenderTint>
      </section>

      <div className="auth-ambient-stage">
        <div className="auth-ambient-orb-lavender" aria-hidden="true" />
        <div className="auth-ambient-orb-oatmeal" aria-hidden="true" />
        <GlassElevated className="auth-card lg-refract-surface">
          {(authMode === 'login' || authMode === 'signup') && (
            <GlassSegmentedControl
              ariaLabel="Authentication mode"
              value={authMode}
              onChange={(m) => switchMode(m)}
              options={[
                { value: 'login', label: 'Sign In' },
                { value: 'signup', label: 'Create Account' },
              ]}
            />
          )}

          <div className="auth-mode-body" key={authMode}>
            <div className="auth-card-head">
          <h2 className="text-headline-md">
            {authMode === 'login' && 'Sign in to your workspace'}
            {authMode === 'signup' && 'Create your workspace account'}
            {authMode === 'forgot' && 'Account recovery'}
            {authMode === 'reset' && 'Set a new password'}
            {authMode === 'verify' && 'Verify your email'}
          </h2>
          <p className="text-body-sm text-muted">
            {authMode === 'login' && 'Use your work email or an enabled organization provider.'}
            {authMode === 'signup' && 'Start shaping campaign briefs and comparing matched creators.'}
            {authMode === 'forgot' && 'Enter your registered email to receive recovery instructions.'}
            {authMode === 'reset' && 'Paste your single-use recovery token and choose a strong password.'}
            {authMode === 'verify' && 'Enter the verification token sent to your inbox.'}
          </p>
        </div>

        {error && (
          <div className="lg-alert lg-alert-error" role="alert">
            <span>{error}</span>
          </div>
        )}
        {captchaError && (
          <div className="lg-alert lg-alert-error" role="alert">
            <span>{captchaError}</span>
          </div>
        )}
        {successMessage && (
          <div className="lg-alert lg-alert-lavender" role="status">
            <span>{successMessage}</span>
          </div>
        )}

        {(authMode === 'login' || authMode === 'signup') && (
          <>
            {showAnyOAuth && (
              <>
                <div className="auth-sso-grid">
                  {authConfig.google_oauth_enabled && (
                    <GlassButton variant="glass" onClick={() => startOAuth('google')} disabled={loading}>
                      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
                        <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.5 5.5 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.8z" />
                        <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.2 0-5.9-2.1-6.8-5H1.2v3.1A12 12 0 0 0 12 24z" />
                        <path fill="#FBBC05" d="M5.2 14.3a7.2 7.2 0 0 1 0-4.6V6.6H1.2a12 12 0 0 0 0 10.8l4-3.1z" />
                        <path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.2 6.6l4 3.1c.9-2.9 3.6-4.9 6.8-4.9z" />
                      </svg>
                      Google
                    </GlassButton>
                  )}
                  {authConfig.microsoft_oauth_enabled && (
                    <GlassButton variant="glass" onClick={() => startOAuth('microsoft')} disabled={loading}>
                      <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                        <rect x="2" y="2" width="9.5" height="9.5" fill="#f25022" />
                        <rect x="12.5" y="2" width="9.5" height="9.5" fill="#7fba00" />
                        <rect x="2" y="12.5" width="9.5" height="9.5" fill="#00a4ef" />
                        <rect x="12.5" y="12.5" width="9.5" height="9.5" fill="#ffb900" />
                      </svg>
                      Microsoft
                    </GlassButton>
                  )}
                </div>
                <div className="auth-divider">or continue with email</div>
              </>
            )}

            <form className="auth-form" onSubmit={handleAuthSubmit}>
              {authMode === 'signup' && (
                <>
                  <div className="lg-field">
                    <label htmlFor="auth-fullname">Full Name</label>
                    <input
                      id="auth-fullname"
                      type="text"
                      className="lg-input"
                      placeholder="Maya Lin"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                    />
                  </div>
                  <div className="lg-field">
                    <label htmlFor="auth-company">Company or Agency (optional)</label>
                    <input
                      id="auth-company"
                      type="text"
                      className="lg-input"
                      placeholder="Northwind Media"
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                    />
                  </div>
                </>
              )}

              <div className="lg-field">
                <label htmlFor="auth-email">Work Email</label>
                <input
                  id="auth-email"
                  type="email"
                  autoComplete="email"
                  className="lg-input"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              <div className="lg-field">
                <div className="auth-row-between">
                  <label htmlFor="auth-password">Password</label>
                  {authMode === 'login' && (
                    <button type="button" className="auth-link-btn" onClick={() => switchMode('forgot')}>
                      Forgot password?
                    </button>
                  )}
                </div>
                <div className="auth-password-wrap">
                  <input
                    id="auth-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete={authMode === 'login' ? 'current-password' : 'new-password'}
                    className="lg-input"
                    placeholder={authMode === 'signup' ? '10+ characters, upper/lower & number' : 'Enter password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="auth-password-toggle"
                    onClick={() => setShowPassword((s) => !s)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    <EyeToggleIcon visible={showPassword} />
                  </button>
                </div>
              </div>

              {authMode === 'login' && (
                <div className="auth-row-between">
                  <label className="auth-checkbox">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                    />
                    <span>Remember me</span>
                  </label>
                  <button type="button" className="auth-link-btn" onClick={() => switchMode('verify')}>
                    Verify email token
                  </button>
                </div>
              )}

              <GlassButton type="submit" variant="primary" size="lg" isLoading={loading} style={{ width: '100%' }}>
                {authMode === 'login' ? 'Sign In' : 'Create Account'}
              </GlassButton>
            </form>
          </>
        )}

        {authMode === 'forgot' && (
          <form className="auth-form" onSubmit={handleForgotSubmit}>
            <div className="lg-field">
              <label htmlFor="email-recovery">Email Address</label>
              <input
                id="email-recovery"
                type="email"
                className="lg-input"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <GlassButton type="submit" variant="primary" size="lg" isLoading={loading} style={{ width: '100%' }}>
              Send Recovery Link
            </GlassButton>
            <GlassButton variant="glass" onClick={() => switchMode('reset')} style={{ width: '100%' }}>
              Have a recovery token? Reset Password
            </GlassButton>
            <GlassButton variant="ghost" onClick={() => switchMode('login')} style={{ width: '100%' }}>
              Back to Sign In
            </GlassButton>
          </form>
        )}

        {authMode === 'reset' && (
          <form className="auth-form" onSubmit={handleResetSubmit}>
            <div className="lg-field">
              <label htmlFor="recovery-token">Recovery Token</label>
              <input
                id="recovery-token"
                type="text"
                className="lg-input"
                placeholder="Paste recovery token from email"
                value={recoveryToken}
                onChange={(e) => setRecoveryToken(e.target.value)}
                required
              />
            </div>
            <div className="lg-field">
              <label htmlFor="new-password">New Password</label>
              <div className="auth-password-wrap">
                <input
                  id="new-password"
                  type={showPassword ? 'text' : 'password'}
                  className="lg-input"
                  placeholder="10+ characters, upper/lower & number"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="auth-password-toggle"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  <EyeToggleIcon visible={showPassword} />
                </button>
              </div>
            </div>
            <div className="lg-field">
              <label htmlFor="confirm-password">Confirm New Password</label>
              <input
                id="confirm-password"
                type={showPassword ? 'text' : 'password'}
                className="lg-input"
                placeholder="Repeat new password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
            </div>
            <GlassButton type="submit" variant="primary" size="lg" isLoading={loading} style={{ width: '100%' }}>
              Update Password
            </GlassButton>
            <GlassButton variant="ghost" onClick={() => switchMode('login')} style={{ width: '100%' }}>
              Back to Sign In
            </GlassButton>
          </form>
        )}

        {authMode === 'verify' && (
          <form className="auth-form" onSubmit={handleVerifySubmit}>
            <div className="lg-field">
              <label htmlFor="verify-token">Verification Token</label>
              <input
                id="verify-token"
                type="text"
                className="lg-input"
                placeholder="Paste verification token from email"
                value={verificationToken}
                onChange={(e) => setVerificationToken(e.target.value)}
                required
              />
            </div>
            <div className="lg-field">
              <label htmlFor="verify-email-resend">Email Address (for resending)</label>
              <input
                id="verify-email-resend"
                type="email"
                className="lg-input"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <GlassButton type="submit" variant="primary" size="lg" isLoading={loading} style={{ width: '100%' }}>
              Verify Email
            </GlassButton>
            <GlassButton variant="glass" onClick={handleResendVerification} disabled={loading} style={{ width: '100%' }}>
              Resend Verification Email
            </GlassButton>
            <GlassButton variant="ghost" onClick={() => switchMode('login')} style={{ width: '100%' }}>
              Back to Sign In
            </GlassButton>
          </form>
        )}

        {authConfig.recaptcha_enabled && (
          <p className="auth-legal">
            Protected by Google reCAPTCHA ({captchaReady ? 'active' : 'initializing'}). Google Privacy Policy and Terms of Service apply.
          </p>
        )}
          </div>
        </GlassElevated>
      </div>
    </main>
  );
}
