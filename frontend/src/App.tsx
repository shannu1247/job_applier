import type { ReactNode } from "react";
import { Route, Routes } from "react-router";

import { AppLayout } from "@/components/layout/AppLayout";
import { RequireAuth } from "@/components/RequireAuth";
import { NAV_ITEMS } from "@/lib/navigation";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { AnalyzerPage } from "@/pages/AnalyzerPage";
import { ApplicationsPage } from "@/pages/ApplicationsPage";
import { ApplyPage } from "@/pages/ApplyPage";
import { ColdEmailPage } from "@/pages/ColdEmailPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { EmailHistoryPage } from "@/pages/EmailHistoryPage";
import { ExcelPage } from "@/pages/ExcelPage";
import { FollowupsPage } from "@/pages/FollowupsPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { ResumesPage } from "@/pages/ResumesPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { UpcomingPage } from "@/pages/UpcomingPage";

/** Pages that are built. Every other menu item shows its "coming in phase N" page. */
const PAGES: Record<string, ReactNode> = {
  "/profile": <ProfilePage />,
  "/resumes": <ResumesPage />,
  "/analyzer": <AnalyzerPage />,
  "/cold-email": <ColdEmailPage />,
  "/apply": <ApplyPage />,
  "/applications": <ApplicationsPage />,
  "/emails": <EmailHistoryPage />,
  "/excel": <ExcelPage />,
  "/follow-ups": <FollowupsPage />,
  "/analytics": <AnalyticsPage />,
  "/settings": <SettingsPage />,
};

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          {NAV_ITEMS.filter((n) => n.path !== "/").map((item) => (
            <Route
              key={item.path}
              path={item.path}
              element={PAGES[item.path] ?? <UpcomingPage item={item} />}
            />
          ))}
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
