import { Navigate, Outlet, useLocation } from 'react-router-dom';
import type { Role } from '../constants/roles';
import { useAppSelector } from '../store/hooks';

interface ProtectedRouteProps {
  allowedRoles?: Role[];
  /** Alternative to allowedRoles for open-ended role sets (e.g. custom roles). */
  isAllowed?: (role: string) => boolean;
}

function ProtectedRoute({ allowedRoles, isAllowed }: ProtectedRouteProps) {
  const location = useLocation();
  const { isAuthenticated, user, explicitlyLoggedOut } = useAppSelector((state) => state.auth);

  if (!isAuthenticated) {
    return explicitlyLoggedOut
      ? <Navigate to="/" replace />
      : <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && (!user || !allowedRoles.includes(user.role))) {
    return <Navigate to="/unauthorized" replace />;
  }

  if (isAllowed && (!user || !isAllowed(user.role))) {
    return <Navigate to="/unauthorized" replace />;
  }

  return <Outlet />;
}

export default ProtectedRoute;
