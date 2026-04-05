export type MarketingLocale = "en" | "fr"

export const defaultMarketingLocale: MarketingLocale = "en"

export function isMarketingLocale(value: string): value is MarketingLocale {
  return value === "en" || value === "fr"
}

export function getMarketingHomePath(locale: MarketingLocale): string {
  return locale === "fr" ? "/fr" : "/"
}

export function getLocalizedPath(locale: MarketingLocale, path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`
  if (normalizedPath === "/") {
    return getMarketingHomePath(locale)
  }
  return locale === "fr" ? `/fr${normalizedPath}` : normalizedPath
}

export function stripLocalePrefix(pathname: string): string {
  if (pathname === "/fr") return "/"
  if (pathname.startsWith("/fr/")) return pathname.slice(3)
  return pathname || "/"
}

export function buildLocaleHref(
  targetLocale: MarketingLocale,
  pathname: string,
  search?: string,
  hash?: string
): string {
  const basePath = stripLocalePrefix(pathname)
  const localizedPath = getLocalizedPath(targetLocale, basePath)
  const query = search ? (search.startsWith("?") ? search : `?${search}`) : ""
  const fragment = hash ? (hash.startsWith("#") ? hash : `#${hash}`) : ""
  return `${localizedPath}${query}${fragment}`
}
