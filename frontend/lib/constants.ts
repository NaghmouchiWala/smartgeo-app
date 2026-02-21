export const ACTION_TYPE_LABELS: Record<string, string> = {
  UPDATE_TITLE: "Improve page title",
  UPDATE_META_DESCRIPTION: "Improve meta description",
  META_DESCRIPTION: "Improve meta description",
  SET_CANONICAL: "Fix canonical URL",
  ADD_H1: "Add missing H1",
  ADD_ALT_TEXT: "Add image alt text",
  SET_HTML_LANG: "Set page language",
}

export function formatActionType(type: string): string {
  return (
    ACTION_TYPE_LABELS[type] ||
    type
      .replaceAll("_", " ")
      .toLowerCase()
      .replace(/^\w/, (m) => m.toUpperCase())
  )
}

export const AUDIT_ISSUE_LABELS: Record<string, string> = {
  UPDATE_TITLE: "Missing or weak title tag",
  UPDATE_META_DESCRIPTION: "Missing or short meta description",
  META_DESCRIPTION: "Missing or short meta description",
  SET_CANONICAL: "Missing canonical URL",
  ADD_H1: "Missing H1 heading",
  ADD_ALT_TEXT: "Images missing alt text",
  SET_HTML_LANG: "Missing HTML lang attribute",
  // Audit engine issue codes (from backend audit_rules.py)
  TITLE_MISSING: "Missing title tag",
  TITLE_TOO_SHORT: "Title tag too short",
  TITLE_TOO_LONG: "Title tag too long",
  META_DESCRIPTION_MISSING: "Missing meta description",
  META_DESCRIPTION_TOO_SHORT: "Meta description too short",
  META_DESCRIPTION_TOO_LONG: "Meta description too long",
  CANONICAL_MISSING: "Missing canonical URL",
  ROBOTS_NOINDEX: "Page set to noindex",
  H1_MISSING: "Missing H1 heading",
  MULTIPLE_H1: "Multiple H1 headings",
  IMAGES_MISSING_ALT_HIGH: "Many images missing alt text",
  IMAGES_MISSING_ALT: "Some images missing alt text",
  HTML_LANG_MISSING: "Missing HTML lang attribute",
  VIEWPORT_MISSING: "Missing viewport meta tag",
}

export function formatIssueLabel(type: string): string {
  return (
    AUDIT_ISSUE_LABELS[type] ||
    type
      .replaceAll("_", " ")
      .toLowerCase()
      .replace(/^\w/, (m) => m.toUpperCase())
  )
}
