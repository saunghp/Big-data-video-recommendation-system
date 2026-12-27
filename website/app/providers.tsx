"use client";

import CssBaseline from "@mui/material/CssBaseline";
import { ThemeProvider, createTheme } from "@mui/material/styles";

const theme = createTheme({
  palette: {
    mode: "dark",
    background: { default: "#1b0f16", paper: "#2a1922" },
    primary: { main: "#f4b9a2", contrastText: "#2b1018" },
    text: { primary: "#fbeee9", secondary: "#cdb3b1" },
    divider: "rgba(251, 238, 233, 0.16)",
  },
  shape: { borderRadius: 10 },
  typography: {
    fontFamily: "var(--font-geist-sans), Arial, sans-serif",
    h1: { fontSize: "clamp(2.5rem, 6vw, 4.75rem)", fontWeight: 700, lineHeight: 1, letterSpacing: "-0.03em" },
    h2: { fontSize: "clamp(1.6rem, 3vw, 2.1rem)", fontWeight: 650, letterSpacing: "-0.015em" },
    button: { textTransform: "none", fontWeight: 600 },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true } },
  },
});

export default function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {children}
    </ThemeProvider>
  );
}
