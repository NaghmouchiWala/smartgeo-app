import { NextResponse } from "next/server"
import type { NextRequest } from "next/server"

/**
 * Landing-only mode: redirect all app routes to the homepage.
 * Set NEXT_PUBLIC_LANDING_ONLY=true in Vercel env vars to enable.
 * Remove this middleware (or set to false) when the full app is ready.
 */
export function middleware(request: NextRequest) {
  if (process.env.NEXT_PUBLIC_LANDING_ONLY !== "true") {
    return NextResponse.next()
  }

  const { pathname } = request.nextUrl

  // Allow: homepage and static assets
  if (
    pathname === "/" ||
    pathname.startsWith("/favicon") ||
    pathname.startsWith("/images") ||
    pathname.match(/\.(ico|png|jpg|jpeg|svg|webp|gif|css|js|woff2?)$/)
  ) {
    return NextResponse.next()
  }

  // Everything else → redirect to landing page
  return NextResponse.redirect(new URL("/", request.url))
}

export const config = {
  matcher: ["/((?!_next/static|_next/image).*)"],
}
