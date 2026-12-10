import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { getDashboardPath } from '../constants/roles';
import * as authService from '../services/authService';
import { manualLogout, setCredentials } from '../store/authSlice';
import { useAppDispatch, useAppSelector } from '../store/hooks';
import type { ChangePasswordPayload, LoginPayload } from '../types/user.types';

export const useAuth = () => {
  const dispatch = useAppDispatch();
  const navigate = useNavigate();
  const { user, isAuthenticated } = useAppSelector((state) => state.auth);

  const login = useCallback(
    async (payload: LoginPayload) => {
      const result = await authService.login(payload);
      dispatch(
        setCredentials({
          user: result.user,
          accessToken: result.accessToken,
          refreshToken: result.refreshToken
        })
      );
      navigate(getDashboardPath(result.user.role), { replace: true });
      return result;
    },
    [dispatch, navigate]
  );

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      navigate('/', { replace: true });
      dispatch(manualLogout());
    }
  }, [dispatch, navigate]);

  const changePassword = useCallback((payload: ChangePasswordPayload) => {
    return authService.changePassword(payload);
  }, []);

  return {
    user,
    isAuthenticated,
    login,
    logout,
    changePassword
  };
};
