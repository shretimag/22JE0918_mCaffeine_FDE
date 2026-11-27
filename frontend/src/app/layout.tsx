import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PEP Brands — Purchase Order Portal",
  description: "Internal Purchase Order extraction and approval workflow for mCaffeine & HYPHEN",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        {children}
      </body>
    </html>
  );
}
