import React, { createContext, useContext } from "react";

const AuthContext = createContext({
  user: { username: "angel001", email: "angel001@stockagent.ai", role: "QUANT_TRADER" },
  signOut: () => {},
  isAuthenticated: true
});

export function useAuth() {
  return useContext(AuthContext);
}

export default function AuthProvider({ children }) {
  return (
    <AuthContext.Provider value={{ user: { username: "angel001", email: "angel001@stockagent.ai", role: "QUANT_TRADER" }, signOut: () => {}, isAuthenticated: true }}>
      {children}
    </AuthContext.Provider>
  );
}
