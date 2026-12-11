import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "CriticalCare Tender Intelligence",
  description: "Local workspace for verified medical equipment procurement.",
};

const setTheme = "try{var theme=localStorage.getItem('criticalcare-theme');if(theme==='light'||theme==='dark')document.documentElement.dataset.theme=theme;}catch{}";

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: setTheme }} /></head>
      <body>{children}</body>
    </html>
  );
}
