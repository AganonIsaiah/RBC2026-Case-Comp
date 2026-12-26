import {
  createContext,
  lazy,
  Suspense,
  useContext,
  useEffect,
  useState,
} from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import type { Meta } from "./api/types";
import { Loading } from "./components/ui";
import ReviewQueuePage from "./pages/ReviewQueue";
import TestRunPage from "./pages/TestRun";
import PipelinePage from "./pages/Pipeline";
import TryItPage from "./pages/TryIt";

const BenchmarkPage = lazy(() => import("./pages/Benchmark"));

const MetaContext = createContext<Meta | null>(null);
export const useMeta = () => useContext(MetaContext);

const NAV = [
  { to: "/review", label: "Review" },
  { to: "/runs", label: "Runs" },
  { to: "/pipeline", label: "Pipeline" },
  { to: "/try", label: "Try it" },
  { to: "/benchmark", label: "Benchmark" },
];

/** Three narrowing bars: cheap tiers filter, fewer replies reach the LLM. */
function Logo() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="h-7 w-7">
      <rect width="24" height="24" rx="7" fill="#005daa" />
      <rect x="5" y="6.5" width="14" height="2.6" rx="1.3" fill="#fff" />
      <rect
        x="7.5"
        y="10.7"
        width="9"
        height="2.6"
        rx="1.3"
        fill="#fff"
        fillOpacity="0.75"
      />
      <rect x="10" y="14.9" width="4" height="2.6" rx="1.3" fill="#ffd200" />
    </svg>
  );
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);

  useEffect(() => {
    api.meta().then(setMeta, (e: Error) => setMetaError(e.message));
  }, []);

  return (
    <MetaContext.Provider value={meta}>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:px-2 focus:py-1"
      >
        Skip to content
      </a>
      <header className="glass-dark sticky top-0 z-20 text-white">
        <div className="mx-auto flex h-[68px] max-w-[1440px] items-center gap-8 px-5">
          <a
            href="/review"
            className="flex shrink-0 items-center gap-2.5"
            aria-label="PolyBot home"
          >
            <Logo />
            <span className="font-display text-xl font-bold tracking-tight">
              PolyBot
            </span>
            <span className="hidden text-sm text-white/65 xl:inline">
              Maple Bank multilingual QA
            </span>
          </a>
          <nav
            aria-label="Main"
            className="-mx-1 flex h-full min-w-0 flex-1 gap-1 overflow-x-auto"
          >
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                className={({ isActive }) =>
                  `flex items-center whitespace-nowrap border-b-2 px-3 pt-0.5 text-[15px] font-medium transition-colors ${isActive ? "border-gold text-white" : "border-transparent text-white/70 hover:text-white"}`
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>

          <div className="flex items-center gap-6">
            <div className="flex shrink-0 items-center gap-3 text-sm">
              {meta && (
                <span
                  className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-1 font-medium text-white ring-1 ring-inset ring-white/25"
                  title={
                    meta.static
                      ? `Static demo: pre-computed responses, no backend.${meta.demo_data ? " Jev and the LLM are simulated." : ""} Reviews reset when the page reloads.`
                      : meta.demo_data
                        ? "POLYBOT_MODE=mock: Jev and the LLM are simulated. Output is demo data."
                        : "Live API calls"
                  }
                >
                  <span
                    aria-hidden="true"
                    className={`h-1.5 w-1.5 rounded-full ${meta.demo_data || meta.static ? "bg-amber-400" : "bg-emerald-400"}`}
                  />
                  {meta.static
                    ? "Static demo"
                    : meta.demo_data
                      ? "Demo data"
                      : "Live"}
                </span>
              )}
              {metaError && (
                <span className="font-medium text-rose-200">
                  API unavailable
                </span>
              )}
            </div>

            <a
              href="https://github.com/AganonIsaiah/RBC2026-Case-Comp"
              target="_blank"
              rel="noreferrer"
              aria-label="GitHub repository (opens in a new tab)"
              title="View on GitHub"
              className="shrink-0 text-[15px] font-medium text-white/80 underline underline-offset-4 transition-colors hover:text-white"
            >
              GitHub
            </a>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[1440px] px-5 py-6">
        <Routes>
          <Route path="/" element={<Navigate to="/review" replace />} />
          <Route path="/review" element={<ReviewQueuePage />} />
          <Route path="/runs" element={<TestRunPage />} />
          <Route path="/pipeline" element={<PipelinePage />} />
          <Route path="/try" element={<TryItPage />} />
          <Route
            path="/benchmark"
            element={
              <Suspense fallback={<Loading />}>
                <BenchmarkPage />
              </Suspense>
            }
          />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </MetaContext.Provider>
  );
}
