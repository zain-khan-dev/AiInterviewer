import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { NProgressProvider } from "../components/NProgressProvider";

export const metadata: Metadata = {
  title: "AI System Design Interviewer",
  description: "Practice system design interviews with AI",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <NProgressProvider />
        {children}
      </body>
    </html>
  );
}
