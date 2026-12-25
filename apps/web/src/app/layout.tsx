import type { Metadata, Viewport } from "next";
import { Suspense } from "react";
import { Atkinson_Hyperlegible_Mono, Atkinson_Hyperlegible_Next, Gabarito } from "next/font/google";
import "./globals.css";
import { AppShell } from "@/components/layout/app-shell";
import { THEME_SCRIPT } from "@/lib/theme";

const gabarito = Gabarito({ subsets: ["latin"], variable: "--font-gabarito" });
const atkinson = Atkinson_Hyperlegible_Next({ subsets: ["latin"], variable: "--font-atkinson" });
const atkinsonMono = Atkinson_Hyperlegible_Mono({ subsets: ["latin"], variable: "--font-atkinson-mono" });

export const metadata: Metadata = {
  title: { default: "Forge AI", template: "%s | Forge AI" },
  description: "Build websites, games and tools with free AI models. Forge works in your own folder and asks before every change.",
};

export const viewport: Viewport = { themeColor: "#0c4f40" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    // The script below sets data-theme before React starts, so the attribute differs on purpose.
    <html lang="en" suppressHydrationWarning className={`${gabarito.variable} ${atkinson.variable} ${atkinsonMono.variable}`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="antialiased">
        <Suspense fallback={null}>
          <AppShell>{children}</AppShell>
        </Suspense>
      </body>
    </html>
  );
}
