import { lazy, Suspense, useEffect, useState } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { Authentication } from './pages/Authentication';
import { AppLayout } from './layouts/AppLayout';
import { LiquidGlassFilters } from './components/ui/LiquidGlassFilters';
import { ShapeABrief } from './pages/ShapeABrief';
import { Creators } from './pages/Creators';
import { MyBriefs } from './pages/MyBriefs';
import { Settings } from './pages/Settings';
import { authAPI, setSessionExpiredHandler, type UserProfile } from './api/client';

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
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [userProfile, setUserProfile] = useState<UserProfile | null>(null);
  const [activeCampaignId, setActiveCampaignId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setSessionExpiredHandler(() => {
      setIsAuthenticated(false);
      setUserProfile(null);
    });

    authAPI
      .getProfile()
      .then((profile) => {
        if (!active) return;
        setUserProfile(profile);
        setIsAuthenticated(true);
      })
      .catch(() => {
        if (!active) return;
        setUserProfile(null);
        setIsAuthenticated(false);
      })
      .finally(() => {
        if (active) setAuthChecked(true);
      });

    return () => {
      active = false;
      setSessionExpiredHandler(null);
    };
  }, []);

  const handleLogin = (profile?: UserProfile) => {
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
      })
      .catch(() => {
        setUserProfile(null);
        setIsAuthenticated(false);
      });
  };

  const handleLogout = async () => {
    try {
      await authAPI.logout();
    } catch {
      // Clear local session state even if network call fails
    } finally {
      setIsAuthenticated(false);
      setUserProfile(null);
      setActiveCampaignId(null);
    }
  };

  if (!authChecked) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center' }}>
        <span className="lg-spinner lg-spinner-lg" aria-label="Restoring session" />
      </div>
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
        activeCampaignId={activeCampaignId}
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
