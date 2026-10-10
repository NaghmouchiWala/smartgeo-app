import React from "react"
import type { Metadata, Viewport } from 'next'
import { Rethink_Sans, Geist_Mono, Fira_Code } from 'next/font/google'
import { Analytics } from '@vercel/analytics/next'
import { SpeedInsights } from '@vercel/speed-insights/next'
import { Toaster } from '@/components/ui/toaster'
import './globals.css'

const rethinkSans = Rethink_Sans({ subsets: ["latin"], variable: "--font-rethink", display: "swap" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono", display: "swap" });
const firaCode = Fira_Code({ subsets: ["latin"], variable: "--font-fira", display: "swap" });
const enableVercelAnalytics = process.env.NEXT_PUBLIC_ENABLE_VERCEL_ANALYTICS === "true"

export const metadata: Metadata = {
  title: "SmartGEO - Turn SEO Insights Into Revenue",
  description: 'Enterprise SEO platform that audits large catalogs, prioritizes fixes by projected revenue, and applies changes only after human approval.',
  generator: 'v0.app',
  icons: {
    icon: [
      {
        url: '/icon.png',
        type: 'image/png',
        sizes: '512x512',
      },
      {
        url: '/icon-dark-32x32.png',
        type: 'image/png',
        sizes: '32x32',
      },
    ],
    apple: '/apple-icon.png',
  },
}

export const viewport: Viewport = {
  themeColor: '#080A0D',
  colorScheme: 'dark',
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html lang="en" className="dark" data-theme="dark" suppressHydrationWarning>
      <head>
        {/*
          Scroll reveals start hidden and are un-hidden by IntersectionObserver.
          Without JS that would leave the page blank, so force every revealed
          element visible when scripting is unavailable.
        */}
        <noscript>
          <style>{`.reveal,.reveal-scale{opacity:1!important;transform:none!important}.line-mask>span,.hero-mask>span,.hero-step,.hero-rule,.sec-kicker-rule{opacity:1!important;transform:none!important;animation:none!important}`}</style>
        </noscript>
      </head>
      <body className={`${rethinkSans.variable} ${geistMono.variable} ${firaCode.variable} font-sans antialiased bg-background text-foreground`}>
        {children}
        <Toaster />
        {enableVercelAnalytics ? (
          <>
            <Analytics />
            <SpeedInsights />
          </>
        ) : null}
      </body>
    </html>
  )
}
