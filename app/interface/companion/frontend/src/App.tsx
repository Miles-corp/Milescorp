import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { ToastProvider } from "./toast";
import { Layout } from "./components/Layout";
import { BootFilm } from "./components/BootFilm";
const LoginPage = lazy(() => import("./pages/Login").then((m) => ({ default: m.LoginPage })));
const HomePage = lazy(() => import("./pages/Home").then((m) => ({ default: m.HomePage })));
const DevicePage = lazy(() => import("./pages/Device").then((m) => ({ default: m.DevicePage })));
const MissionsPage = lazy(() => import("./pages/Missions").then((m) => ({ default: m.MissionsPage })));
const MissionDetailPage = lazy(() => import("./pages/MissionDetail").then((m) => ({ default: m.MissionDetailPage })));
const MemoryPage = lazy(() => import("./pages/Memory").then((m) => ({ default: m.MemoryPage })));
const RoutinesPage = lazy(() => import("./pages/Routines").then((m) => ({ default: m.RoutinesPage })));
const ProvidersPage = lazy(() => import("./pages/Providers").then((m) => ({ default: m.ProvidersPage })));
const ChatPage = lazy(() => import("./pages/Chat").then((m) => ({ default: m.ChatPage })));
const DiscoverPage = lazy(() => import("./pages/Discover").then((m) => ({ default: m.DiscoverPage })));
const PairPage = lazy(() => import("./pages/Pair").then((m) => ({ default: m.PairPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((m) => ({ default: m.SettingsPage })));
const JournalPage = lazy(() => import("./pages/Journal").then((m) => ({ default: m.JournalPage })));
const DevPage = lazy(() => import("./pages/Dev").then((m) => ({ default: m.DevPage })));
const NetworkPage = lazy(() => import("./pages/Network").then((m) => ({ default: m.NetworkPage })));
const GatePage = lazy(() => import("./pages/Gate").then((m) => ({ default: m.GatePage })));
const PresentationPage = lazy(() => import("./pages/Presentation").then((m) => ({ default: m.PresentationPage })));

function Splash() {
  return (
    <main className="splash" role="status">
      <span className="spinner" aria-hidden="true" />
      <p>Ouverture de la session locale…</p>
    </main>
  );
}

function Protected({ children }: { children: React.ReactNode }) {
  const { me, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Splash />;
  if (!me) {
    // La racine présente le produit ; les autres pages renvoient à la connexion.
    if (location.pathname === "/") return <PresentationPage />;
    return <Navigate to="/connexion" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

function NotFound() {
  return (
    <main className="login-page">
      <section className="login-card">
        <p className="eyebrow">404</p>
        <h1>Page introuvable</h1>
        <p className="page-lead">Cette route ne correspond à aucune vue du site.</p>
        <a className="btn btn-primary" href="/">
          Revenir à l'accueil
        </a>
      </section>
    </main>
  );
}

function GuardedRoutes() {
  const { gateRequired } = useAuth();
  if (gateRequired) return <GatePage />;
  return (
    <Routes>
      <Route path="/connexion" element={<LoginPage />} />
      <Route path="/presentation" element={<PresentationPage />} />
      <Route path="/appairer" element={<PairPage />} />
      <Route
        element={
          <Protected>
            <Layout />
          </Protected>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="/boitier" element={<DevicePage />} />
        <Route path="/missions" element={<MissionsPage />} />
        <Route path="/missions/:id" element={<MissionDetailPage />} />
        <Route path="/memoire" element={<MemoryPage />} />
        <Route path="/routines" element={<RoutinesPage />} />
        <Route path="/ia" element={<ProvidersPage />} />
        <Route path="/miles" element={<ChatPage />} />
        <Route path="/decouvrir" element={<DiscoverPage />} />
        <Route path="/reglages" element={<SettingsPage />} />
        <Route path="/journal" element={<JournalPage />} />
        <Route path="/developpeur" element={<DevPage />} />
        <Route path="/reseau" element={<NetworkPage />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <BootFilm />
          <Suspense fallback={<Splash />}>
            <GuardedRoutes />
          </Suspense>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
