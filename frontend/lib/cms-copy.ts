const CAPABILITY_LABELS: Record<string, string> = {
  posts: "Posts",
  pages: "Pages",
  companion_faq_render: "FAQ block publishing",
  companion_jsonld_render: "FAQ structured data",
}

export function formatCapabilityLabel(capability: string): string {
  return (
    CAPABILITY_LABELS[capability] ||
    capability
      .replaceAll("_", " ")
      .replace(/\b\w/g, (match) => match.toUpperCase())
  )
}
