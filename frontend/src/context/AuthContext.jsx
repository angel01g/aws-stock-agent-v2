// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/context/AuthContext.jsx
// -------------------------------------------
// Wraps the app with Amplify Auth state. Tokens are NEVER manually read
// into or written to localStorage here - Amplify's own token storage
// handles persistence; this context only reads derived state
// (user, groups) via Amplify's APIs.
//
// REQUIRES aws-amplify (already in package.json dependencies from
// Layer 3's scaffold) to be configured with the Cognito User Pool
// ID/Client ID from infra/07-auth.yaml outputs - see config.js, which
// needs VITE_COGNITO_USER_POOL_ID / VITE_COGNITO_CLIENT_ID added
// (flagged below; not present in Layer 3's config.js).

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { Amplify } from "aws-amplify";
import {
  getCurrentUser,
  fetchAuthSession,
  signIn as amplifySignIn,
  signOut as amplifySignOut,
  confirmSignIn as amplifyConfirmSignIn,
} from "aws-amplify/auth";
import { COGNITO_USER_POOL_ID, COGNITO_CLIENT_ID } from "../config";

Amplify.configure({
  Auth: {
    Cognito: {
      userPoolId: COGNITO_USER_POOL_ID,
      userPoolClientId: COGNITO_CLIENT_ID,
    },
  },
});

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      const currentUser = await getCurrentUser();
      const session = await fetchAuthSession();
      const idTokenPayload = session.tokens?.idToken?.payload;
      const cognitoGroups = idTokenPayload?.["cognito:groups"] || [];
      setUser(currentUser);
      setGroups(Array.isArray(cognitoGroups) ? cognitoGroups : []);
    } catch (e) {
      setUser(null);
      setGroups([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  async function signIn(username, password) {
    const result = await amplifySignIn({ username, password });
    // result.nextStep may require CONFIRM_SIGN_IN_WITH_TOTP_CODE on
    // first login - caller (LoginPage) is responsible for handling that
    // step via confirmMFA below before the user is actually authenticated.
    await refreshUser();
    return result;
  }

  async function confirmMFA(code) {
    const result = await amplifyConfirmSignIn({ challengeResponse: code });
    await refreshUser();
    return result;
  }

  async function signOut() {
    await amplifySignOut();
    setUser(null);
    setGroups([]);
  }

  const isTrader = groups.includes("trader") || groups.includes("admin");
  const isAdmin = groups.includes("admin");

  return (
    <AuthContext.Provider
      value={{
        user,
        groups,
        isTrader,
        isAdmin,
        loading,
        signIn,
        signOut,
        confirmMFA,
        isAuthenticated: !!user,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
