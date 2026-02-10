import { NextResponse } from "next/server"
import type { NextRequest } from "next/server"

const LANDING_ONLY_FLAG = "true"
const PUBLIC_PATHS = new Set(["/", "/robots.txt", "/sitemap.xml"])

export function proxy(request: NextRequest) {
  if (process.env.NEXT_PUBLIC_LANDING_ONLY !== LANDING_ONLY_FLAG) {
    return NextResponse.next()
  }

  const { pathname } = request.nextUrl

  if (
    PUBLIC_PATHS.has(pathname) ||
    pathname.startsWith("/favicon") ||
    pathname.startsWith("/images") ||
    /\.(ico|png|jpg|jpeg|svg|webp|gif|css|js|woff2?)$/i.test(pathname)
  ) {
    return NextResponse.next()
  }

  return NextResponse.redirect(new URL("/", request.url))
}

export const config = {
  matcher: ["/((?!_next/static|_next/image).*)"],
}
