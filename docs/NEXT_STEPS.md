# Next Steps

This file tracks the work that still needs validation or follow-up after the current SmartGEO FAQ + WordPress Companion rollout.

## Done

- SmartGEO rebrand completed across backend, frontend, plugin naming, and browser icons.
- `ADD_FAQ_SCHEMA` recommendation upgraded to a grounded LLM-backed manual recommendation flow.
- WordPress Companion added for FAQ render + JSON-LD execution.
- FAQ scheduling now freezes the approved payload at schedule time.
- Execution timeline now separates `warning_detail` from `error_detail`.

## Validate Next

### 1. Backend tests with MongoDB available

Reason:
- Some backend/API tests could not be executed in this environment because MongoDB was not available on `localhost:27017`.

Run:

```powershell
python -m pytest backend/tests -q
```

Success criteria:
- No DB/API regressions in execution, CMS, FAQ, or scheduling flows.

### 2. Manual WordPress Companion validation

Use a real WordPress dev site connected through the dashboard.

Checklist:

1. Install and activate `wordpress-companion/smartgeo-companion.php`.
2. In SmartGEO dashboard, open CMS Connections.
3. Click `Re-check Companion`.
4. Confirm the dashboard shows:
   - Companion installed
   - compatible version
   - FAQ capabilities present
5. Approve a valid `ADD_FAQ_SCHEMA` action.
6. Run dry-run and confirm preview shows:
   - current FAQ state
   - proposed FAQ items
   - JSON-LD preview
7. Apply the action.
8. Verify on the WordPress page:
   - visible FAQ block appears at the bottom of the content
   - JSON-LD is present only when the visible block is rendered
9. Roll back the execution.
10. Verify the FAQ block and JSON-LD are removed/restored correctly.

### 3. Manual validation without Companion

Checklist:

1. Use a WordPress site without the plugin installed.
2. Confirm FAQ recommendations still appear in the dashboard.
3. Confirm they remain manual-only.
4. Confirm deploy UI explains that SmartGEO Companion is required for auto-apply.

## Follow-up Later

These are intentional follow-ups, not blockers for the current commits.

### Product / CMS support

- Propagate `supported_resource_types` end-to-end before enabling `product` support more broadly.
- Consider assisted Companion installation from the dashboard only where WordPress permissions and hosting allow it.
- Keep the Companion product model generic, but implement each CMS natively instead of forcing a shared plugin codebase.

### FAQ execution

- Consider a retry strategy for malformed LLM FAQ output if real-world runs show frequent one-shot failures.
- Revisit the FAQ generation timeout if local CPU inference is consistently slower than current limits.

### Companion roadmap

- Reuse the WordPress Companion foundation for future plugin-backed actions, especially `ADD_ALT_TEXT` V2.

## Reminder

Do not present the current FAQ implementation as universal CMS auto-apply.

Current truth:
- FAQ recommendation flow is multi-site.
- FAQ auto-apply is WordPress Companion-only.
- Rich-result expectations should remain modest and accurate.
