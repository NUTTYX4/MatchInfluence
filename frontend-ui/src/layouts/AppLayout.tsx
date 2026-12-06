import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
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
  SearchIcon,
  SettingsIcon,
  SparkIcon,
} from '../components/ui/Icons';
import { useSpringRect } from '../hooks/useSpringRect';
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
  '/__showcase': 'Lavender Liquid Glass Showcase (Dev)',
};

export function AppLayout({ children, onLogout, userProfile, activeCampaignId }: AppLayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [quickQuery, setQuickQuery] = useState('');

  const navTrackRef = useRef<HTMLDivElement>(null);
  const activeRouteKey =
    NAV_ITEMS.some((i) => i.path === location.pathname) || location.pathname === '/settings'
      ? location.pathname
      : '/';
  const { rect: navRect, refresh: refreshNavLens } = useSpringRect(
    navTrackRef,
    activeRouteKey,
    'data-route-key',
  );

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const id = window.setTimeout(() => refreshNavLens(), 230);
    return () => window.clearTimeout(id);
  }, [collapsed, refreshNavLens]);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 10);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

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

  const handleQuickSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    const q = quickQuery.trim();
    if (!q) return;
    if (location.pathname === '/briefs') {
      navigate(`/briefs?q=${encodeURIComponent(q)}`);
    } else {
      navigate(`/creators?q=${encodeURIComponent(q)}`);
    }
  };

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

      <aside
        className={`lg-sidebar lg-refract-surface ${mobileOpen ? 'mobile-open' : ''}`}
        aria-label="Primary navigation"
      >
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

        <div ref={navTrackRef} className={`lg-sidebar-track ${navRect.ready ? 'lens-ready' : ''}`}>
          {navRect.ready && (
            <span
              aria-hidden="true"
              className={`lg-nav-lens ${navRect.moving ? 'in-flight' : ''}`}
              style={{
                transform: `translate3d(${navRect.x.toFixed(2)}px, ${navRect.y.toFixed(2)}px, 0)`,
                width: `${navRect.width.toFixed(2)}px`,
                height: `${navRect.height.toFixed(2)}px`,
              }}
            />
          )}

          <nav className="lg-sidebar-nav">
            {NAV_ITEMS.map(({ path, label, icon: Icon }) => (
              <NavLink
                key={path}
                to={path}
                end={path === '/'}
                data-route-key={path}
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
              data-route-key="/settings"
              className={({ isActive }) => `lg-nav-link ${isActive ? 'active' : ''}`}
              title={collapsed ? 'Settings' : undefined}
            >
              <SettingsIcon />
              <span className="lg-nav-text">Settings</span>
            </NavLink>
          </div>
        </div>
      </aside>

      <div className="lg-main-col">
        <header className="lg-topbar lg-refract-surface" data-scrolled={scrolled ? 'true' : 'false'}>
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
            <form className="lg-quick-search" onSubmit={handleQuickSearchSubmit} role="search">
              <SearchIcon />
              <input
                type="search"
                className="lg-quick-search-input"
                placeholder="Quick search..."
                aria-label="Quick search creators or briefs"
                value={quickQuery}
                onChange={(e) => setQuickQuery(e.target.value)}
              />
            </form>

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
                  <span
                    className="lg-avatar-name"
                    style={{
                      fontSize: '0.82rem',
                      fontWeight: 500,
                      maxWidth: 130,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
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
                    onClick={() => {
                      close();
                      navigate('/settings');
                    }}
                  >
                    <SettingsIcon />
                    <span>Settings &amp; Profile</span>
                  </button>
                  <button
                    type="button"
                    className="lg-popover-item"
                    onClick={() => {
                      close();
                      onLogout();
                    }}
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
