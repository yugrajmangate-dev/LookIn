"use client";

import React, {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  useMemo,
} from "react";
import {
  apiUrl,
  clearSessionToken,
  getSessionToken,
  setSessionToken,
  SESSION_EXPIRED_EVENT,
  type AdminLoginResponse,
  type ErrorResponse,
  type StudentLoginResponse,
} from "@/lib/api";

const SESSION_KEY = "lookin_auth";
const ROLE_KEY = "lookin_role";
const STUDENT_KEY = "lookin_student";
const SERVER_UNREACHABLE_MESSAGE =
  "Cannot reach the server. It may be starting up, so try again in a minute.";

export type UserRole = "admin" | "student";

interface StudentInfo {
  student_id: string;
  student_name: string;
  division: string | null;
}

interface AuthContextValue {
  /** Whether the user is authenticated. */
  isAuthenticated: boolean;
  /** Whether the initial session check is still running. */
  isLoading: boolean;
  /** The current user's role. */
  role: UserRole | null;
  /** Student info if logged in as a student. */
  studentInfo: StudentInfo | null;
  /** Attempt to log in as admin. Returns a Promise with error message on failure, or null on success. */
  loginAdmin: (username: string, password: string) => Promise<string | null>;
  /** Attempt to log in as student. Returns a Promise with error message on failure, or null on success. */
  loginStudent: (studentId: string, pin: string) => Promise<string | null>;
  /** Log out and clear session. */
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

/**
 * Provides authentication state to the entire app.
 * Supports two roles: admin (checked by the backend) and student (roll number and PIN).
 */
export function AuthProvider({
  children,
}: {
  children: React.ReactNode;
}): React.JSX.Element {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [role, setRole] = useState<UserRole | null>(null);
  const [studentInfo, setStudentInfo] = useState<StudentInfo | null>(null);

  /* ── Restore session on mount ──────────────────── */
  useEffect(() => {
    try {
      const stored = sessionStorage.getItem(SESSION_KEY);
      const storedRole = sessionStorage.getItem(ROLE_KEY) as UserRole | null;
      const storedStudent = sessionStorage.getItem(STUDENT_KEY);

      // Sessions saved before the backend login existed have no token.
      if (stored === "true" && storedRole && getSessionToken()) {
        setIsAuthenticated(true);
        setRole(storedRole);
        if (storedStudent) {
          setStudentInfo(JSON.parse(storedStudent));
        }
      }
    } catch {
      // sessionStorage unavailable (SSR or privacy mode) — stay logged out
    }
    setIsLoading(false);
  }, []);

  /* ── Admin Login handler ─────────────────────────────── */
  const loginAdmin = useCallback(
    async (username: string, password: string): Promise<string | null> => {
      try {
        const response = await fetch(apiUrl("/api/auth/login"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password }),
        });

        if (response.status === 401) return "Invalid username or password.";
        if (response.status === 503) {
          return "Admin login is not set up on the server yet.";
        }
        if (!response.ok) return "Login failed. Please try again.";

        const data: AdminLoginResponse = await response.json();
        setSessionToken(data.token);
        sessionStorage.setItem(SESSION_KEY, "true");
        sessionStorage.setItem(ROLE_KEY, "admin");
        sessionStorage.removeItem(STUDENT_KEY);
      } catch (error) {
        console.error("Admin login error:", error);
        return SERVER_UNREACHABLE_MESSAGE;
      }

      setIsAuthenticated(true);
      setRole("admin");
      setStudentInfo(null);
      return null; // success
    },
    []
  );

  /* ── Student Login handler ─────────────────────────────── */
  const loginStudent = useCallback(
    async (studentId: string, pin: string): Promise<string | null> => {
      try {
        const response = await fetch(apiUrl("/api/auth/student-login"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ student_id: studentId, pin }),
        });

        if ([401, 429, 503].includes(response.status)) {
          const body: ErrorResponse = await response.json();
          return body.detail ?? body.error;
        }
        if (!response.ok) return "Login failed. Please try again.";

        const data: StudentLoginResponse = await response.json();
        const info: StudentInfo = {
          student_id: data.student_id,
          student_name: data.student_name,
          division: data.division,
        };
        setSessionToken(data.token);
        sessionStorage.setItem(SESSION_KEY, "true");
        sessionStorage.setItem(ROLE_KEY, "student");
        sessionStorage.setItem(STUDENT_KEY, JSON.stringify(info));

        setIsAuthenticated(true);
        setRole("student");
        setStudentInfo(info);
        return null; // success
      } catch (error) {
        console.error("Student login error:", error);
        return SERVER_UNREACHABLE_MESSAGE;
      }
    },
    []
  );

  /* ── Logout handler ────────────────────────────── */
  const logout = useCallback(() => {
    setIsAuthenticated(false);
    setRole(null);
    setStudentInfo(null);
    try {
      sessionStorage.removeItem(SESSION_KEY);
      sessionStorage.removeItem(ROLE_KEY);
      sessionStorage.removeItem(STUDENT_KEY);
      clearSessionToken();
    } catch {
      // ignore
    }
  }, []);

  /* ── Return to login when the backend rejects the token ── */
  useEffect(() => {
    window.addEventListener(SESSION_EXPIRED_EVENT, logout);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, logout);
  }, [logout]);

  const value = useMemo<AuthContextValue>(
    () => ({
      isAuthenticated,
      isLoading,
      role,
      studentInfo,
      loginAdmin,
      loginStudent,
      logout,
    }),
    [isAuthenticated, isLoading, role, studentInfo, loginAdmin, loginStudent, logout]
  );

  return (
    <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
  );
}

/**
 * Hook to access authentication state.
 * Must be used inside `<AuthProvider>`.
 */
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an <AuthProvider>");
  }
  return context;
}
