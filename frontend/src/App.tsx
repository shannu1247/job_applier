import { Route, Routes } from "react-router";

import { AppLayout } from "@/components/layout/AppLayout";
import { NAV_ITEMS } from "@/lib/navigation";
import { DashboardPage } from "@/pages/DashboardPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { UpcomingPage } from "@/pages/UpcomingPage";

/** Routes. Real pages replace UpcomingPage as each phase lands. */
export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        {NAV_ITEMS.filter((n) => n.path !== "/").map((item) => (
          <Route key={item.path} path={item.path} element={<UpcomingPage item={item} />} />
        ))}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
