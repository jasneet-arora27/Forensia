import React, { useEffect, useState } from "react";
import { BrowserRouter as Router, Routes, Route, Link, useLocation } from "react-router-dom";
import { Lock } from "lucide-react";
import { authFetch, useAuthToken } from "./services/auth";
import LandingPage from "./pages/LandingPage";
import InterrogationPage from "./pages/InterrogationPage";
import ResultsPage from "./pages/ResultsPage";
import LoginPage from "./pages/LoginPage";
import SignUpPage from "./pages/SignUpPage";
import FeedbackPage from "./pages/FeedbackPage";
import Background from "./components/Background";
import Navbar from "./components/Navbar";
import Footer from "./components/Footer";
import DashBoard from "./components/Dashboard";

const PrivateRoute: React.FC<{ children: React.ReactNode; title: string; withBackground?: boolean }> = ({ children, title, withBackground = false }) => {
  const token = useAuthToken();
  const location = useLocation();
  const [verifiedToken, setVerifiedToken] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    setError(false);
    authFetch("http://localhost:5000/api/protected", undefined, token)
      .then(response => {
        if (cancelled) return;
        if (response.ok) setVerifiedToken(token);
        else if (response.status !== 401) setError(true);
      })
      .catch(() => { if (!cancelled) setError(true); });
    return () => { cancelled = true; };
  }, [token, attempt]);

  if (!token) {
    const returnState = { from: location.pathname + location.search };
    return (
      <main className="relative isolate min-h-screen flex items-center justify-center bg-slate-900 px-4 pt-20 pb-10 text-white">
        {withBackground && <Background contained />}
        <section className="relative z-10 w-full max-w-md rounded-2xl border border-slate-600/70 bg-slate-800/90 backdrop-blur-sm p-8 text-center shadow-xl">
          <Lock className="mx-auto mb-5 h-10 w-10 text-cyan-400" aria-hidden="true" />
          <h1 className="text-2xl font-bold mb-3">Sign in to access {title}</h1>
          <p className="mb-7 text-slate-300">Please log in to your Forensia account or create an account to continue.</p>
          <div className="flex flex-col sm:flex-row gap-3">
            <Link to="/login" state={returnState} className="flex-1 rounded-lg bg-blue-600 px-4 py-3 font-semibold hover:bg-blue-700">Log In</Link>
            <Link to="/signup" state={returnState} className="flex-1 rounded-lg border border-slate-500 px-4 py-3 font-semibold hover:bg-slate-700">Sign Up</Link>
          </div>
        </section>
      </main>
    );
  }
  if (verifiedToken === token) return <>{children}</>;
  return (
    <div className="relative isolate min-h-screen flex items-center justify-center bg-slate-900 text-white">
      {withBackground && <Background contained />}
      {error ? (
        <div className="relative z-10 text-center">
          <p className="mb-4">Unable to verify your login. Check that the backend is running.</p>
          <button className="bg-blue-600 px-4 py-2 rounded" onClick={() => setAttempt(value => value + 1)}>Retry</button>
        </div>
      ) : <p className="relative z-10">Checking your session...</p>}
    </div>
  );
};

const App: React.FC = () => {
  return (
    <Router>
      {/* Navbar */}
      <Navbar />

      {/* Page Content */}
      <div className="min-h-screen bg-white">
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/interrogation" element={<PrivateRoute title="Interrogation" withBackground><InterrogationPage /></PrivateRoute>} />
          <Route path="/results" element={<PrivateRoute title="Results" withBackground><ResultsPage /></PrivateRoute>} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignUpPage />} />
          <Route path="/feedback" element={<FeedbackPage />} />
          <Route
            path="/dashboard"
            element={
              <PrivateRoute title="Dashboard">
                <DashBoard />
              </PrivateRoute>
            }
          />
          {/* Fallback route for unknown paths */}
        </Routes>
      </div>

      {/* Footer */}
      <Footer />
    </Router>
  );
};

export default App;
