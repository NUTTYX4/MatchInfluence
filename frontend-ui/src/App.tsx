import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { Authentication } from './pages/Authentication';
import { AppLayout } from './layouts/AppLayout';
import { GlassButton, GlassElevated } from './components/ui/GlassPrimitives';
import { LiquidGlassFilters } from './components/ui/LiquidGlassFilters';
import { ShapeABrief } from './pages/ShapeABrief';
import { Creators } from './pages/Creators';
import { MyBriefs } from './pages/MyBriefs';
import { Settings } from './pages/Settings';
import {
  ApiError,
  authAPI,
  clearSessionMatchCache,
  healthAPI,
  setSessionExpiredHandler,
  type UserProfile,
} from './api/client';

// Lazy-load Analytics (Recharts) and dev-only Showcase to keep initial bundle lean
const Analytics = lazy(() => import('./pages/Analytics').then((m) => ({ default: m.Analytics })));
const DevShowcase = import.meta.env.DEV
  ? lazy(() => import('./pages/DevShowcase').then((m) => ({ default: m.DevShowcase })))
  : null;

function RouteFallback() {
  return (
    <div style={{ minHeight: '40vh', display: 'grid', placeItems: 'center' }}>
      <span className="lg-spinner lg-spinner-lg" aria-label="Loading view" />
    </div>
  );
}

function App() {
  const [authChecked, setAuthChecked] = useState(false);
  const [showWakeHint, setShowWakeHint] = useState(false);
  const [connectionIssue, setConnectionIssue] = useState<string | null>(null);
  const [reconnecting, setReconnecting] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [userProfile, setUserProfile] = useState<UserProfile | null>(null);
  const [activeCampaignId, setActiveCampaignId] = useState<string | null>(null);

  const restoreSession = useCallback(async () => {
    setReconnecting(true);
    try {
      const profile = await authAPI.getProfile();
      setUserProfile(profile);
      setIsAuthenticated(true);
      setConnectionIssue(null);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.isTransient) {
        setConnectionIssue(err.message);
      } else {
        setUserProfile(null);
        setIsAuthenticated(false);
        setConnectionIssue(null);
      }
    } finally {
      setReconnecting(false);
      setAuthChecked(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const wakeTimer = setTimeout(() => {
      if (active) setShowWakeHint(true);
    }, 2500);

    setSessionExpiredHandler(() => {
      clearSessionMatchCache();
      setIsAuthenticated(false);
      setUserProfile(null);
    });

    authAPI
      .getProfile()
      .then((profile) => {
        if (!active) return;
        setUserProfile(profile);
        setIsAuthenticated(true);
        setConnectionIssue(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.isTransient) {
          setConnectionIssue(err.message);
        } else {
          setUserProfile(null);
          setIsAuthenticated(false);
        }
      })
      .finally(() => {
        clearTimeout(wakeTimer);
        if (active) setAuthChecked(true);
      });

    return () => {
      active = false;
      clearTimeout(wakeTimer);
      setSessionExpiredHandler(null);
    };
  }, []);

  useEffect(() => {
    if (!connectionIssue) return;
    let active = true;
    let attempts = 0;
    const interval = setInterval(() => {
      if (!active || attempts >= 15) {
        clearInterval(interval);
        return;
      }
      attempts += 1;
      healthAPI
        .ready()
        .then((res) => {
          if (active && res.status === 'ready') {
            clearInterval(interval);
            void restoreSession();
          }
        })
        .catch(() => {
          // Continue bounded polling while instance finishes waking
        });
    }, 4000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [connectionIssue, restoreSession]);

  const handleLogin = (profile?: UserProfile) => {
    clearSessionMatchCache();
    setConnectionIssue(null);
    if (profile) {
      setUserProfile(profile);
      setIsAuthenticated(true);
      return;
    }
    authAPI
      .getProfile()
      .then((loaded) => {
        setUserProfile(loaded);
        setIsAuthenticated(true);
        setConnectionIssue(null);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isTransient) {
          setConnectionIssue(err.message);
          return;
        }
        setUserProfile(null);
        setIsAuthenticated(false);
        setConnectionIssue(null);
      });
  };

  const handleLogout = async () => {
    try {
      await authAPI.logout();
    } catch {
      // Clear local session state even if network call fails
    } finally {
      clearSessionMatchCache();
      setIsAuthenticated(false);
      setUserProfile(null);
      setActiveCampaignId(null);
      setConnectionIssue(null);
    }
  };

  if (!authChecked) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 24 }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14, maxWidth: 400, textAlign: 'center' }}>
          <span className="lg-spinner lg-spinner-lg" aria-label="Restoring session" />
          {showWakeHint && (
            <p className="text-body-sm text-muted" role="status" aria-live="polite">
              Waking workspace... Private staging instances may take up to a minute to resume after idle periods.
            </p>
          )}
        </div>
      </div>
    );
  }

  if (connectionIssue && !isAuthenticated) {
    return (
      <>
        <LiquidGlassFilters />
        <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 24 }}>
          <GlassElevated style={{ maxWidth: 440, width: '100%', padding: 28, textAlign: 'center' }}>
            <h1 className="text-headline-md">Workspace Reconnecting</h1>
            <p className="text-body-sm text-muted" role="status" aria-live="polite" style={{ marginTop: 10 }}>
              {connectionIssue} Automatic recovery checks are running every few seconds while the service warms up.
            </p>
            <div style={{ marginTop: 20, display: 'flex', justifyContent: 'center' }}>
              <GlassButton variant="primary" isLoading={reconnecting} onClick={() => void restoreSession()}>
                Retry Connection
              </GlassButton>
            </div>
          </GlassElevated>
        </div>
      </>
    );
  }

  if (!isAuthenticated) {
    return (
      <>
        <LiquidGlassFilters />
        <Authentication onLogin={handleLogin} />
      </>
    );
  }

  return (
    <>
      <LiquidGlassFilters />
      <AppLayout
        onLogout={handleLogout}
        userProfile={userProfile}
      >
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route
            path="/"
            element={<ShapeABrief onCampaignCreated={setActiveCampaignId} />}
          />
          <Route path="/briefs/:campaignId/edit" element={<ShapeABrief onCampaignCreated={setActiveCampaignId} />} />
          <Route
            path="/creators"
            element={<Creators campaignId={activeCampaignId} onSelectCampaign={setActiveCampaignId} />}
          />
          <Route path="/briefs" element={<MyBriefs onSelect={setActiveCampaignId} />} />
          <Route
            path="/analytics"
            element={<Analytics campaignId={activeCampaignId} />}
          />
          <Route
            path="/settings"
            element={
              <Settings
                userProfile={userProfile}
                onUpdateProfile={setUserProfile}
                onLogout={handleLogout}
              />
            }
          />
          {DevShowcase && <Route path="/__showcase" element={<DevShowcase />} />}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      </AppLayout>
    </>
  );
}

export default App;
