const CAPABILITY_LABELS: Record<string, string> = {
  posts: "Posts",
  pages: "Pages",
  products: "Products",
  product_categories: "Product categories",
  companion_installed: "Companion active",
  companion_faq_render: "FAQ block publishing",
  companion_jsonld_render: "FAQ structured data",
  companion_meta_sync: "SEO data sync",
  companion_seo_read: "SEO fields readable",
  companion_meta_description_write: "Meta descriptions editable",
  companion_taxonomy_sync: "Category matching",
  companion_taxonomy_meta_description_write: "Category meta descriptions editable",
}

export function formatCapabilityLabel(capability: string): string {
  return (
    CAPABILITY_LABELS[capability] ||
    capability
      .replaceAll("_", " ")
      .replace(/\b\w/g, (match) => match.toUpperCase())
  )
}
