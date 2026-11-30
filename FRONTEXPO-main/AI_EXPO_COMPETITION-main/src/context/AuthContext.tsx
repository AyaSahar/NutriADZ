import React, { createContext, useState, useContext, ReactNode, useCallback } from 'react';

export type MobileDashboard = Record<string, unknown> | null;

interface AuthContextType {
  isAuthenticated: boolean;
  userId: string | null;
  mobileDashboard: MobileDashboard;
  planRequestBody: Record<string, unknown> | null;
  setPlanRequestBody: (body: Record<string, unknown> | null) => void;
  signInFromPlan: (userId: string, mobile: Record<string, unknown>) => void;
  signIn: () => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [userId, setUserId] = useState<string | null>(null);
  const [mobileDashboard, setMobileDashboard] = useState<MobileDashboard>(null);
  const [planRequestBody, setPlanRequestBody] = useState<Record<string, unknown> | null>(null);

  const signInFromPlan = useCallback((uid: string, mobile: Record<string, unknown>) => {
    setUserId(uid);
    setMobileDashboard(mobile);
    setIsAuthenticated(true);
    setPlanRequestBody(null);
  }, []);

  const signIn = useCallback(() => {
    setIsAuthenticated(true);
  }, []);

  const signOut = useCallback(() => {
    setIsAuthenticated(false);
    setUserId(null);
    setMobileDashboard(null);
    setPlanRequestBody(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        isAuthenticated,
        userId,
        mobileDashboard,
        planRequestBody,
        setPlanRequestBody,
        signInFromPlan,
        signIn,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
