# Analytics

## Umami (self-hosted, pinned `ghcr.io/umami-software/umami:3.5.1`)
- Runs with the `analytics` Compose profile, in its own database `umami` with its own role/password (`/etc/knowledgecrate/secrets/umami.env`). It never uses the app's credentials.
- Public site serves only the tracker (`/kc-insights.js`) and collect endpoint (`/api/kc-collect`); custom names reduce ad-blocker breakage.
- **Dashboard:** separate nginx listener on `KC_ANALYTICS_BIND` (LAN in staging, localhost in production; reach via SSH tunnel `ssh -L 8081:127.0.0.1:8081 <your-server>` or Cloudflare Access). Login `admin`; password in `/etc/knowledgecrate/secrets/umami_admin_password` (rotated from the default at install).
- Enable: Admin → Settings → analytics: `umami_enabled=true`, `umami_website_id=<id>`, `umami_script_url=/kc-insights.js`. Website **KnowledgeCrate (knowledgecrate.in)** already exists: id `66398d67-c77b-4804-9b30-a5224414e0c5`; already enabled on staging.
- Umami provides visitors, unique/returning visitors, page views, pages, referrers (search/social/direct), countries/regions/cities (built-in GeoLite DB), devices, browsers, OS, UTM campaigns and custom events.
- Tracker attributes: `data-exclude-search` and `data-exclude-hash` (query strings may hold tokens), `data-do-not-track`.
- Internal/admin traffic: admin pages are `noindex`, and admins can opt out by rejecting analytics. To exclude completely, add the admin's browser to Umami's own "exclude" (localStorage `umami.disabled=1`).

## Events
`tool_opened`, `file_uploaded`, `processing_started`, `processing_completed`, `processing_failed`, `file_downloaded`, `registration_completed`, `email_verified`. Only allow-listed properties are sent: `tool`, `category`, `mode`, `files` (count), `size_bucket` (<1MB, 1-10MB, …), `reason`. Never file names, contents, document metadata, emails, passwords, OTPs, job IDs or tokens (`frontend/src/lib/analytics.ts`).

## Google Analytics 4 (optional)
Admin → Settings → analytics: `ga4_enabled`, `ga4_measurement_id` (validated `G-XXXXXXXX`). No code change needed. Loads only after the visitor accepts analytics. Consent Mode v2 sets ad storage, ad user data and ad personalisation permanently denied; Google signals and ad personalisation are off; page location excludes the query string and hash. Disable at any time; the site works without it.

## Custom tracking script (super admin only)
A single `https://` script URL (no inline code). Requires the super admin, a confirmation dialog (`X-Confirm` header) and an audit entry, and the host must also be in `CSP_EXTRA_SCRIPT_SRC` in `.env`, otherwise CSP blocks it. Consent-gated like GA4.

## Retention
Umami has no built-in retention. `scripts/analytics-retention.sh` deletes data older than 13 months (`ANALYTICS_RETENTION_MONTHS`); it runs monthly from `/etc/cron.d/knowledgecrate` (`scripts/install-cron.sh`). GA4 retention: set to 2 months in GA4 Admin → Data retention (the owner's setting in Google). Consent records are kept as proof of consent.
