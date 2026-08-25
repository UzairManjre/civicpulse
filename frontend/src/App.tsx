/**
 * Two shells, not one app with hidden menus.
 *
 * The citizen app and the ops console are separate experiences with opposite
 * densities - one person filing one report, versus one officer scanning forty
 * issues. Sharing a chrome and hiding menu items by role is what makes a
 * product feel like a CRM with a skin on it, so they do not share one.
 *
 * The `data-shell` attribute on <html> is what flips the token set (see
 * index.css): the console runs dark, the citizen app light.
 */

import { useEffect } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { CitizenHome } from "@/citizen/Home";
import { Intake } from "@/citizen/Intake";
import { PublicMap } from "@/citizen/PublicMap";
import { ReportDetail } from "@/citizen/ReportDetail";
import { cx } from "@/components/ui";
import { ProfileProvider, useTerm } from "@/lib/profile";
import { FieldQueue } from "@/ops/FieldQueue";
import { IssueDetail } from "@/ops/IssueDetail";
import { NodeDetail } from "@/ops/NodeDetail";
import { OpsMap } from "@/ops/OpsMap";
import { WardPulse } from "@/ops/WardPulse";
import { SystemStatus } from "@/ops/SystemStatus";

export function App() {
  const location = useLocation();
  const isOps = location.pathname.startsWith("/ops");

  useEffect(() => {
    document.documentElement.dataset.shell = isOps ? "ops" : "citizen";
  }, [isOps]);

  return (
    <ProfileProvider>
      {isOps ? <OpsShell /> : <CitizenShell />}
    </ProfileProvider>
  );
}

/* -------------------------------------------------------------------------- */
/* Ops console - dense, desktop, list-primary                                  */
/* -------------------------------------------------------------------------- */

const OPS_NAV = [
  { to: "/ops", label: "worklist", fallback: "Ward Pulse", end: true },
  { to: "/ops/map", label: "map_nav", fallback: "Map" },
  { to: "/ops/field", label: "field_task", fallback: "Work orders" },
  { to: "/ops/status", label: "status_nav", fallback: "System" },
];

function OpsShell() {
  const term = useTerm();

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur">
        <div className="flex h-12 items-center gap-6 px-4">
          <Link to="/ops" className="flex items-baseline gap-2">
            <span className="text-sm font-semibold tracking-tight">CivicPulse</span>
            <span className="text-[11px] tracking-wide text-ink-faint uppercase">
              {term("area", "Ward")} console
            </span>
          </Link>

          <nav className="flex items-center gap-1">
            {OPS_NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cx(
                    "rounded-sm px-2.5 py-1 text-sm transition-colors",
                    isActive ? "bg-sunken text-ink" : "text-ink-muted hover:text-ink",
                  )
                }
              >
                {term(item.label, item.fallback)}
              </NavLink>
            ))}
          </nav>

          <Link
            to="/"
            className="ml-auto text-xs text-ink-faint transition-colors hover:text-ink"
          >
            Citizen view
          </Link>
        </div>
      </header>

      <main>
        <Routes>
          <Route path="/ops" element={<WardPulse />} />
          <Route path="/ops/issue/:id" element={<IssueDetail />} />
          <Route path="/ops/node/:id" element={<NodeDetail />} />
          <Route path="/ops/map" element={<OpsMap />} />
          <Route path="/ops/field" element={<FieldQueue />} />
          <Route path="/ops/status" element={<SystemStatus />} />
          <Route path="*" element={<Navigate to="/ops" replace />} />
        </Routes>
      </main>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Citizen app - airy, mobile-first, one action per screen                     */
/* -------------------------------------------------------------------------- */

function CitizenShell() {
  const term = useTerm();

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-line">
        <div className="mx-auto flex h-14 max-w-2xl items-center gap-4 px-5">
          <Link to="/" className="text-base font-semibold tracking-tight">
            CivicPulse
          </Link>
          <nav className="ml-auto flex items-center gap-4 text-sm">
            <NavLink
              to="/map"
              className={({ isActive }) =>
                cx("transition-colors", isActive ? "text-ink" : "text-ink-muted hover:text-ink")
              }
            >
              {term("map_nav", "Map")}
            </NavLink>
            <Link to="/ops" className="text-xs text-ink-faint transition-colors hover:text-ink">
              Staff
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-5 py-8">
        <Routes>
          <Route path="/" element={<CitizenHome />} />
          <Route path="/report" element={<Intake />} />
          <Route path="/report/:id" element={<ReportDetail />} />
          <Route path="/map" element={<PublicMap />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
