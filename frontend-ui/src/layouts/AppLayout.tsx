import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { type UserProfile } from '../api/client';
import { CommandPalette } from '../components/CommandPalette';
import { GlassButton, GlassPopover } from '../components/ui/GlassPrimitives';
import {
  AnalyticsIcon,
  BrandMarkIcon,
  BriefsIcon,
  CloseIcon,
  CommandIcon,
  CreatorsIcon,
  LogoutIcon,
  MenuIcon,
  PanelCollapseIcon,
  SettingsIcon,
  SparkIcon,
} from '../components/ui/Icons';
import './AppLayout.css';

interface AppLayoutProps {
  children: ReactNode;
  onLogout: () => void;
  userProfile: UserProfile | null;
  activeCampaignId: string | null;
}

const NAV_ITEMS = [
  { path: '/', label: 'Shape a Brief', icon: SparkIcon },
  { path: '/creators', label: 'Creators', icon: CreatorsIcon },
  { path: '/briefs', label: 'My Briefs', icon: BriefsIcon },
  { path: '/analytics', label: 'Analytics', icon: AnalyticsIcon },
];

const ROUTE_TITLES: Record<string, string> = {
  '/': 'Workspace & Brief Builder',
  '/creators': 'Creator Discovery & Matching',
  '/briefs': 'Campaign History',
  '/analytics': 'Campaign Analytics',
  '/settings': 'Settings & Profile',
  '/__showcase': 'Lavender Glass Showcase (Dev)',
};

export function AppLayout({ children, onLogout, userProfile, activeCampaignId }: AppLayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === 'Escape' && mobileOpen) {
        setMobileOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  const displayName = userProfile?.full_name || userProfile?.email || 'Account';
  const initial = displayName.charAt(0).toUpperCase();
  const pageTitle = ROUTE_TITLES[location.pathname] || 'MatchInfluence';

  return (
    <div className={`lg-shell ${collapsed ? 'collapsed' : ''}`}>
      <div
        className={`lg-mobile-backdrop ${mobileOpen ? 'open' : ''}`}
        onClick={() => setMobileOpen(false)}
        aria-hidden="true"
      />

      <aside className={`lg-sidebar ${mobileOpen ? 'mobile-open' : ''}`} aria-label="Primary navigation">
        <div className="lg-sidebar-head">
          <NavLink to="/" className="lg-brand">
            <BrandMarkIcon className="lg-brand-icon" />
            <span className="lg-brand-wordmark">MatchInfluence</span>
          </NavLink>
          <GlassButton
            variant="ghost"
            size="sm"
            className="lg-collapse-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            style={{ width: 32, padding: 0 }}
          >
            <PanelCollapseIcon />
          </GlassButton>
          {mobileOpen && (
            <GlassButton
              variant="ghost"
              size="sm"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
              style={{ width: 32, padding: 0 }}
            >
              <CloseIcon />
            </GlassButton>
          )}
        </div>

        <nav className="lg-sidebar-nav">
          {NAV_ITEMS.map(({ path, label, icon: Icon }) => (
            <NavLink
              key={path}
              to={path}
              end={path === '/'}
              className={({ isActive }) => `lg-nav-link ${isActive ? 'active' : ''}`}
              title={collapsed ? label : undefined}
            >
              <Icon />
              <span className="lg-nav-text">{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="lg-sidebar-foot">
          {activeCampaignId && (
            <div className="lg-sidebar-meta lg-glass-lavender" style={{ padding: '8px 10px', fontSize: '0.75rem' }}>
              <div style={{ fontWeight: 600, color: 'var(--color-on-primary-container)' }}>Active Campaign</div>
              <div className="mono" style={{ color: 'var(--color-primary-dim)', marginTop: 2 }}>
                #{activeCampaignId.slice(0, 8)}
              </div>
            </div>
          )}
          <NavLink
            to="/settings"
            className={({ isActive }) => `lg-nav-link ${isActive ? 'active' : ''}`}
            title={collapsed ? 'Settings' : undefined}
          >
            <SettingsIcon />
            <span className="lg-nav-text">Settings</span>
          </NavLink>
        </div>
      </aside>

      <div className="lg-main-col">
        <header className="lg-topbar">
          <div className="lg-topbar-left">
            <GlassButton
              variant="glass"
              size="sm"
              className="lg-mobile-menu-btn"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              style={{ width: 36, padding: 0 }}
            >
              <MenuIcon />
            </GlassButton>
            <span className="lg-topbar-title">{pageTitle}</span>
            {activeCampaignId && (
              <span className="lg-badge lg-badge-lavender" style={{ display: 'inline-flex' }}>
                Brief #{activeCampaignId.slice(0, 6)}
              </span>
            )}
          </div>

          <div className="lg-topbar-right">
            <button
              type="button"
              className="lg-cmd-trigger"
              onClick={() => setPaletteOpen(true)}
              aria-label="Open command palette"
            >
              <CommandIcon style={{ width: 15, height: 15 }} />
              <span className="lg-cmd-label">Commands</span>
              <span className="lg-kbd">Ctrl K</span>
            </button>

            <GlassPopover
              ariaLabel="Account menu"
              trigger={
                <button type="button" className="lg-avatar-btn" aria-label="Account options">
                  <span className="lg-avatar-circle">
                    {userProfile?.avatar_url ? (
                      <img src={userProfile.avatar_url} alt={displayName} />
                    ) : (
                      initial
                    )}
                  </span>
                  <span className="lg-avatar-name" style={{ fontSize: '0.82rem', fontWeight: 500, maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {displayName}
                  </span>
                </button>
              }
            >
              {(close) => (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  <div style={{ padding: '8px 10px', borderBottom: '1px solid var(--color-border-hairline)', marginBottom: 4 }}>
                    <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{displayName}</div>
                    {userProfile?.email && (
                      <div className="text-muted" style={{ fontSize: '0.75rem', wordBreak: 'break-all' }}>
                        {userProfile.email}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="lg-popover-item"
                    onClick={() => { close(); navigate('/settings'); }}
                  >
                    <SettingsIcon />
                    <span>Settings &amp; Profile</span>
                  </button>
                  <button
                    type="button"
                    className="lg-popover-item"
                    onClick={() => { close(); onLogout(); }}
                  >
                    <LogoutIcon />
                    <span>Sign Out</span>
                  </button>
                </div>
              )}
            </GlassPopover>
          </div>
        </header>

        <main className="lg-content">
          <div className="lg-route-enter" key={location.pathname}>
            {children}
          </div>
        </main>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} onLogout={onLogout} />
    </div>
  );
}
