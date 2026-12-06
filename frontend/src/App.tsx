import React, { Suspense, lazy } from "react";
import { BrowserRouter, HashRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, DataProvider, useAuth } from "./state";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import { Forgot, Login, Reset, Signup } from "./pages/Auth";

const Analytics = lazy(() => import("./pages/Analytics"));
const Trends = lazy(() => import("./pages/Trends"));
const Categories = lazy(() => import("./pages/Categories"));
const Alerts = lazy(() => import("./pages/Alerts"));
const Reports = lazy(() => import("./pages/Reports"));
const Forecasting = lazy(() => import("./pages/Forecasting"));
const Settings = lazy(() => import("./pages/Settings"));

function Loading() {
  return <div style={{ minHeight: "60vh", display: "grid", placeItems: "center" }}><span className="spinner" /></div>;
}

/** Route guard: anonymous users are redirected to the login page. */
function Protected({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const loc = useLocation();
  if (user === undefined) return <div style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}><span className="spinner" /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  return <>{children}</>;
}

function PublicOnly({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  if (user === undefined) return null;
  if (user) return <Navigate to="/" replace />;
  return <>{children}</>;
}

const Router = import.meta.env.VITE_DEMO === "1" ? HashRouter : BrowserRouter;

export default function App() {
  return (
    <Router>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
          <Route path="/signup" element={<PublicOnly><Signup /></PublicOnly>} />
          <Route path="/forgot-password" element={<PublicOnly><Forgot /></PublicOnly>} />
          <Route path="/reset-password" element={<Reset />} />
          <Route element={<Protected><DataProvider><Layout /></DataProvider></Protected>}>
            <Route index element={<Dashboard />} />
            <Route path="analytics" element={<Suspense fallback={<Loading />}><Analytics /></Suspense>} />
            <Route path="trends" element={<Suspense fallback={<Loading />}><Trends /></Suspense>} />
            <Route path="categories" element={<Suspense fallback={<Loading />}><Categories /></Suspense>} />
            <Route path="alerts" element={<Suspense fallback={<Loading />}><Alerts /></Suspense>} />
            <Route path="reports" element={<Suspense fallback={<Loading />}><Reports /></Suspense>} />
            <Route path="forecasting" element={<Suspense fallback={<Loading />}><Forecasting /></Suspense>} />
            <Route path="settings" element={<Suspense fallback={<Loading />}><Settings /></Suspense>} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </Router>
  );
}
