import { useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { authAPI, type UserProfile } from '../api/client';
import { GlassButton, GlassSegmentedControl, SolidEditorial } from '../components/ui/GlassPrimitives';
import { LogoutIcon } from '../components/ui/Icons';
import { getPreferences, savePreferences, type UserPreferences } from '../utils/preferences';
import './Settings.css';

interface SettingsProps {
  userProfile: UserProfile | null;
  onUpdateProfile: (profile: UserProfile) => void;
  onLogout: () => void;
}

export function Settings({ userProfile, onUpdateProfile, onLogout }: SettingsProps) {
  const [displayName, setDisplayName] = useState(userProfile?.full_name || '');
  const [companyName, setCompanyName] = useState(userProfile?.company_or_agency || '');
  const [avatarPreview, setAvatarPreview] = useState<string | null | undefined>(userProfile?.avatar_url);
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileStatus, setProfileStatus] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [prefs, setPrefs] = useState<UserPreferences>(getPreferences());
  const [prefSaved, setPrefSaved] = useState(false);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 512 * 1024) {
      setProfileStatus({ type: 'error', text: 'Avatar image must be smaller than 512 KB.' });
      return;
    }
    const reader = new FileReader();
    reader.onloadend = () => {
      setAvatarPreview(reader.result as string);
    };
    reader.readAsDataURL(file);
  };

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileStatus(null);
    try {
      const updated = await authAPI.updateProfile({
        full_name: displayName.trim(),
        company_or_agency: companyName.trim(),
        avatar_url: avatarPreview || undefined,
      });
      onUpdateProfile(updated);
      setProfileStatus({ type: 'success', text: 'Profile saved.' });
    } catch (err: unknown) {
      setProfileStatus({
        type: 'error',
        text: err instanceof Error ? err.message : 'Unable to save profile changes. Please try again.',
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const updatePrefs = (patch: Partial<UserPreferences>) => {
    setPrefs((prev) => {
      const next = { ...prev, ...patch };
      savePreferences(next);
      return next;
    });
    setPrefSaved(true);
    setTimeout(() => setPrefSaved(false), 2200);
  };

  const initial = (displayName || userProfile?.email || 'U').charAt(0).toUpperCase();

  return (
    <div className="settings-page">
      <header>
        <h1 className="text-headline-lg">Settings &amp; Profile</h1>
        <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
          Manage your profile, matching defaults, and Lavender Glass motion and transparency preferences.
        </p>
      </header>

      <div className="settings-grid">
        {/* Card 1: Profile & Organization */}
        <SolidEditorial className="settings-card">
          <div>
            <h2 className="text-headline-md">Account Profile</h2>
            <p className="text-body-sm text-muted">Synced with your MatchInfluence account.</p>
          </div>

          {profileStatus && (
            <div className={`lg-alert ${profileStatus.type === 'success' ? 'lg-alert-success' : 'lg-alert-error'}`} role="status">
              <span>{profileStatus.text}</span>
            </div>
          )}

          <form onSubmit={handleSaveProfile} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div className="settings-avatar-row">
              <div className="settings-avatar">
                {avatarPreview ? <img src={avatarPreview} alt="Profile avatar" /> : initial}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  style={{ display: 'none' }}
                  onChange={handleFileChange}
                />
                <GlassButton variant="glass" size="sm" onClick={() => fileInputRef.current?.click()}>
                  Change Photo
                </GlassButton>
                <span className="text-muted" style={{ fontSize: '0.75rem' }}>PNG or JPG up to 512 KB</span>
              </div>
            </div>

            <div className="lg-field">
              <label htmlFor="settings-name">Full Name</label>
              <input
                id="settings-name"
                type="text"
                className="lg-input"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
              />
            </div>

            <div className="lg-field">
              <label htmlFor="settings-email">Work Email</label>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <input
                  id="settings-email"
                  type="email"
                  className="lg-input"
                  value={userProfile?.email || ''}
                  readOnly
                />
                <span className={`lg-badge ${userProfile?.is_email_verified ? 'lg-badge-success' : 'lg-badge-neutral'}`}>
                  {userProfile?.is_email_verified ? 'Verified' : 'Unverified'}
                </span>
              </div>
            </div>

            <div className="lg-field">
              <label htmlFor="settings-company">Company or Agency</label>
              <input
                id="settings-company"
                type="text"
                className="lg-input"
                placeholder="Your company or agency name"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
              />
            </div>

            <div>
              <GlassButton type="submit" variant="primary" isLoading={savingProfile}>
                Save Profile
              </GlassButton>
            </div>
          </form>
        </SolidEditorial>

        {/* Card 2: Accessibility, Motion, Transparency & Matching Preferences */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <SolidEditorial className="settings-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div>
                <h2 className="text-headline-md">Visual &amp; Motion Preferences</h2>
                <p className="text-body-sm text-muted">Applied immediately across this browser.</p>
              </div>
              {prefSaved && <span className="lg-badge lg-badge-success">Saved</span>}
            </div>

            <div className="settings-row">
              <div>
                <strong style={{ fontSize: '0.88rem' }}>Motion</strong>
                <div className="text-muted" style={{ fontSize: '0.78rem' }}>Reduce interface animations.</div>
              </div>
              <GlassSegmentedControl
                ariaLabel="Motion preference"
                value={prefs.motionPreference}
                onChange={(v) => updatePrefs({ motionPreference: v })}
                options={[
                  { value: 'system', label: 'Fluid' },
                  { value: 'reduced', label: 'Reduced' },
                ]}
              />
            </div>

            <div className="settings-row">
              <div>
                <strong style={{ fontSize: '0.88rem' }}>Glass Transparency</strong>
                <div className="text-muted" style={{ fontSize: '0.78rem' }}>Switch frosted glass surfaces to solid high-contrast panels.</div>
              </div>
              <GlassSegmentedControl
                ariaLabel="Transparency preference"
                value={prefs.transparencyPreference}
                onChange={(v) => updatePrefs({ transparencyPreference: v })}
                options={[
                  { value: 'system', label: 'Glass' },
                  { value: 'reduced', label: 'Solid' },
                ]}
              />
            </div>

            <div className="settings-row">
              <div>
                <strong style={{ fontSize: '0.88rem' }}>Reporting Currency</strong>
                <div className="text-muted" style={{ fontSize: '0.78rem' }}>Changes the display symbol for budgets and estimated cost per engagement. Amounts stay the same.</div>
              </div>
              <select
                className="lg-select creators-select"
                aria-label="Reporting currency"
                value={prefs.currency}
                onChange={(e) => updatePrefs({ currency: e.target.value })}
              >
                <option value="USD ($)">USD ($)</option>
                <option value="EUR (€)">EUR (€)</option>
                <option value="GBP (£)">GBP (£)</option>
                <option value="INR (₹)">INR (₹)</option>
              </select>
            </div>

            <div className="settings-row">
              <div>
                <strong style={{ fontSize: '0.88rem' }}>Supported Platforms</strong>
                <div className="text-muted" style={{ fontSize: '0.78rem' }}>Default channels included in creator matching.</div>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button
                  type="button"
                  className={`lg-chip ${prefs.prefYoutube ? 'active' : ''}`}
                  onClick={() => updatePrefs({ prefYoutube: !prefs.prefYoutube })}
                >
                  YouTube
                </button>
                <button
                  type="button"
                  className={`lg-chip ${prefs.prefInstagram ? 'active' : ''}`}
                  onClick={() => updatePrefs({ prefInstagram: !prefs.prefInstagram })}
                >
                  Instagram
                </button>
              </div>
            </div>
          </SolidEditorial>

          <SolidEditorial className="settings-card">
            <div>
              <h2 className="text-headline-md">Session &amp; Security</h2>
              <p className="text-body-sm text-muted">
                Your session uses HTTP-only cookies with automatic rotation. Self-service SSO linking and multi-session revocation are deferred to a future release.
              </p>
            </div>
            <div>
              <GlassButton variant="danger" onClick={onLogout}>
                <LogoutIcon />
                Sign Out of This Device
              </GlassButton>
            </div>
          </SolidEditorial>
        </div>
      </div>
    </div>
  );
}
