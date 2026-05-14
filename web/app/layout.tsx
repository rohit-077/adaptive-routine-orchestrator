import "../styles/globals.css";
import { AppShell } from "../components/AppShell";

export const metadata = {
  title: "ARO — The routine that adapts to you",
  description:
    "ARO learns your rhythms and builds a daily routine that actually sticks. Calm, adaptive, and yours.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/icon.svg", type: "image/svg+xml" },
      { url: "/favicon.ico", sizes: "32x32" },
    ],
    apple: "/apple-touch-icon.png",
  },
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#fef9ef",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-gradient-to-b from-cream-100 via-cream-50 to-cream-100 text-cocoa-900 antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
