# Private read-only glucose sync

## Before deploying
Do not deploy until existing display clients are migrated. The root route now requires an
Authorization header; old firmware without authentication will stop receiving data.
Do not send bearer credentials from firmware that disables TLS certificate verification.
Use verified TLS and a separate device-only key if maintaining the display. The root
response retains Glucose, Trend, Time and Status keys; Status is legacy display metadata,
not a clinical interpretation.

## Vercel
In project Settings > Environment Variables configure:
- DEXCOM_USERNAME and DEXCOM_PASSWORD (current account credentials, never committed)
- DEXCOM_REGION = ous (for accounts outside US, except Japan)
- DEXCOM_SYNC_TOKEN: randomly generated secret, at least 32 characters
- DEXCOM_DEVICE_TOKEN: optional, separate secret, only for a migrated display device

Generate each token locally (e.g. `openssl rand -hex 32`). Do not paste secrets into
a chat, commit, query string or logs. Enable only necessary environment scopes.
Redeploy after configuring. GET /health should return status ok. An unauthenticated
request to / or /api/v1/readings should return 401. With authorized credentials the
history route returns up to 24 hours of readings with measurement UTC timestamps,
technical freshness and age. If Share fails it returns a generic 503.
Never use this integration for alarms, urgent treatment decisions or as a substitute
for the Dexcom app.

## Google Apps Script
1. Visit https://script.google.com and create a new **private** standalone project.
2. Copy integrations/google_apps_script.gs into Code.gs.
3. Project Settings > Script Properties > add DEXCOM_SYNC_TOKEN with the same value
   configured in Vercel. Do not share this script project.
4. Save, select setupDexcomSync and run it; review and authorize only the requested
   Google Sheets/external request permissions. This creates a private spreadsheet
   named Dexcom Live Data in your Google Drive, imports available history and installs
   the five-minute trigger. The execution log shows the spreadsheet URL.
5. Open that spreadsheet, verify sharing is Restricted and inspect Latest/Readings.
   Confirm two successive runs import different records without duplicates.
6. Connect Google Drive to ChatGPT if necessary. Use the spreadsheet's private URL
   in a message, requesting the Latest tab and checking timestamp against current time.
   Never publish the sheet or give it a public link. Do not rely on stored RECENT
   status alone: a stopped trigger can leave old values behind. Check measured UTC
   and last sync time each time. The history may have gaps and is retained until
   you delete it. You may stop the trigger via Apps Script > Triggers.

## Tests
`python -m unittest discover -s tests` (after installing requirements). Tests use
synthetic data and do not contact Dexcom. After deploying, check the protected
route, verify timestamps/values against the Dexcom app, and confirm the display
device and scheduled sync work as expected before relying on the integration.
