# Security Policy

SmartGEO is an early-production SaaS that connects to customer websites,
Search Console data, CMS APIs, and LLM providers. Security issues should be
handled privately and with enough context to reproduce them safely.

## Reporting

Report suspected vulnerabilities to:

- `smartgeo@galylio.com`

Please include:

- affected URL, endpoint, or component
- steps to reproduce
- expected and actual behavior
- impact assessment
- screenshots or logs when useful

Do not include passwords, API keys, OAuth tokens, private keys, CMS secrets, or
customer data in the report unless explicitly requested through a secure
channel.

## Scope

In scope:

- SmartGEO backend and frontend
- production deployment configuration
- WordPress Companion authentication and write paths
- account, project, CMS, GSC, recommendation, and publish workflows
- accidental data exposure, access-control issues, and unsafe CMS writes

Out of scope:

- denial-of-service testing
- social engineering
- physical attacks
- attacks against third-party services such as Google, Sentry, Mongo Atlas,
  Azure/OpenAI, OVH, or customer CMS installations
- destructive tests on customer sites

## Rules

- Do not access, modify, delete, or exfiltrate data that is not yours.
- Do not test against customer sites without explicit permission.
- Do not attempt to bypass billing, quotas, rate limits, or account controls.
- Do not trigger CMS writes except through an approved SmartGEO workflow.
- Stop testing and report immediately if you discover sensitive data.

## Production Defaults

The production posture should keep:

- HTTPS enforced through the reverse proxy
- strict CORS origins
- email verification enabled
- login, signup, reset, and contact rate limits enabled
- Redis private to Docker networking
- Mongo Atlas private to the application credentials and allowlist
- autopublish disabled by default
- Product Schema and alt text writes disabled until explicitly validated
- Sentry enabled for backend and frontend errors, performance, and logs

## Disclosure

Please do not publicly disclose a vulnerability before Galylio has investigated
and deployed a fix or mitigation.
