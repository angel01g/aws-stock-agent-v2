// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/AuthProvider.jsx
// -------------------------------------------------
// Renders Amplify's <Authenticator> UI (sign-in + TOTP MFA setup/entry)
// with a dark theme matching the Tailwind palette. Hides the sign-up
// tab since AdminCreateUserOnly is true on the User Pool - users are
// created by an admin, never self-registered.
//
// Children are rendered ONLY when authenticated (Authenticator's
// render-prop pattern) - this component is the gate for anything that
// requires a signed-in user.

import React from "react";
import { Authenticator, ThemeProvider, useTheme, View } from "@aws-amplify/ui-react";
import "@aws-amplify/ui-react/styles.css";

// @aws-amplify/ui-react was added to package.json's dependencies in
// this layer (Layer 3/4 only had the base "aws-amplify" Auth APIs).
const darkTheme = {
  name: "stock-agent-dark",
  tokens: {
    colors: {
      background: {
        primary: { value: "#0f1117" },
        secondary: { value: "#1a1d27" },
      },
      font: {
        primary: { value: "#eeeeee" },
        secondary: { value: "#94a3b8" },
      },
      brand: {
        primary: {
          10: { value: "#1e3a8a" },
          80: { value: "#3b82f6" },
          90: { value: "#3b82f6" },
          100: { value: "#60a5fa" },
        },
      },
      border: {
        primary: { value: "#2a2d3a" },
      },
    },
  },
};

const components = {
  Header() {
    const { tokens } = useTheme();
    return (
      <View textAlign="center" padding={tokens.space.large}>
        <h1 style={{ color: "#eeeeee", fontSize: 20, fontWeight: 600 }}>📄 Stock Agent</h1>
        <p style={{ color: "#94a3b8", fontSize: 12 }}>PAPER TRADING ONLY. Not financial advice.</p>
      </View>
    );
  },
};

export default function AuthProvider({ children }) {
  return (
    <ThemeProvider theme={darkTheme}>
      <Authenticator
        hideSignUp // AdminCreateUserOnly - no self-registration
        components={components}
        // TOTP MFA setup/entry is handled automatically by Authenticator
        // when the User Pool has MfaConfiguration=ON + SOFTWARE_TOKEN_MFA
        // enabled (see infra/07-auth.yaml) - no custom MFA screen needed
        // here, Amplify's default flow covers it.
      >
        {({ signOut, user }) => <>{children}</>}
      </Authenticator>
    </ThemeProvider>
  );
}
