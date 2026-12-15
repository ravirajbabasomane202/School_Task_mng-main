import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import AppShell from '../components/common/AppShell';
import { CHAIRMAN_LEVEL_ROLES, ROLES, isDepartmentLevel } from '../constants/roles';
import { useSocket } from '../hooks/useSocket';
import ChangePassword from '../pages/auth/ChangePassword';
import LandingPage from '../pages/LandingPage';
import Login from '../pages/auth/Login';
import UnauthorizedPage from '../pages/auth/UnauthorizedPage';
import NotificationsPage from '../pages/NotificationsPage';
import ChairmanDashboard from '../pages/chairman/ChairmanDashboard';
import TaskDetail from '../pages/chairman/TaskDetail';
import DirectorDashboard from '../pages/director/DirectorDashboard';
import DeptOverview from '../pages/departments/DeptOverview';
import AssignedTasks from '../pages/departments/AssignedTasks';
import Announcements from '../pages/departments/Announcements';
import LeaveRequestsPage from '../pages/departments/LeaveRequestsPage';
import DeptApprovalsPage from '../pages/departments/DeptApprovalsPage';
import SalaryIncrementsPage from '../pages/departments/SalaryIncrementsPage';
import RecruitmentPage from '../pages/departments/RecruitmentPage';
import AssetManagementPage from '../pages/departments/AssetManagementPage';
import PurchaseOrdersPage from '../pages/departments/PurchaseOrdersPage';
import RegistersPage from '../pages/departments/RegistersPage';
import ImportantDocumentsPage from '../pages/ImportantDocumentsPage';
import AcademicCalendarPage from '../pages/AcademicCalendarPage';
import ImpNotificationsPage from '../pages/ImpNotificationsPage';
import ProtectedRoute from './ProtectedRoute';
import AnalyticsRouter from '../pages/departments/analytics/AnalyticsRouter';
import AnimatedLogo from '../components/brand/AnimatedLogo';

import BudgetRequestsPage from '../pages/departments/BudgetRequestsPage';
const DailyReport  = lazy(() => import('../pages/reports/DailyReport'));
const WeeklyReport = lazy(() => import('../pages/reports/WeeklyReport'));

const PageSpinner = () => (
  <div className="flex h-64 flex-col items-center justify-center">
    <AnimatedLogo variant="subtle" width="120px" />
    <div className="mt-3 h-1 w-28 overflow-hidden rounded-full bg-[#E6F1FB]"><div className="h-full w-1/2 animate-pulse rounded-full bg-[#185FA5]" /></div>
  </div>
);

/** Single shared layout used by all authenticated roles. */
function AppLayout() {
  useSocket();
  return (
    <AppShell>
      <Outlet />
    </AppShell>
  );
}

export default function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/login" element={<Login />} />
        <Route path="/unauthorized" element={<UnauthorizedPage />} />

        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="/change-password" element={<ChangePassword />} />
            <Route path="/notifications"   element={<NotificationsPage />} />
            <Route path="/documents"       element={<ImportantDocumentsPage />} />
            <Route path="/budget-requests" element={<BudgetRequestsPage />} />
            <Route path="/academic-calendar" element={<AcademicCalendarPage />} />
            <Route path="/imp-notifications" element={<ImpNotificationsPage />} />
            <Route path="/reports/daily"   element={<Suspense fallback={<PageSpinner />}><DailyReport /></Suspense>} />
            <Route path="/reports/weekly"  element={<Suspense fallback={<PageSpinner />}><WeeklyReport /></Suspense>} />
          </Route>
          <Route path="/task/:id" element={<TaskDetail />} />
        </Route>

        <Route element={<ProtectedRoute allowedRoles={CHAIRMAN_LEVEL_ROLES} />}>
          <Route path="/chairman/*" element={<ChairmanDashboard />} />
        </Route>

        <Route element={<ProtectedRoute allowedRoles={[ROLES.DIRECTOR]} />}>
          <Route path="/director/*" element={<DirectorDashboard />} />
        </Route>

        <Route element={<ProtectedRoute isAllowed={isDepartmentLevel} />}>
          <Route path="/department" element={<AppLayout />}>
            <Route index                element={<DeptOverview />} />
            <Route path="my-tasks"      element={<AssignedTasks />} />
            <Route path="analytics"     element={<AnalyticsRouter />} />
            <Route path="approvals"     element={<DeptApprovalsPage />} />
            <Route path="announcements" element={<Announcements />} />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="leave"         element={<LeaveRequestsPage />} />
            <Route path="registers"     element={<RegistersPage />} />
            <Route path="salary"        element={<SalaryIncrementsPage />} />
            <Route path="recruitment"   element={<RecruitmentPage />} />
            <Route path="assets"        element={<AssetManagementPage />} />
            <Route path="purchase"      element={<PurchaseOrdersPage />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
