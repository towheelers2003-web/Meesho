# Meesho AI Manager

A mobile-first seller manager for a Meesho women's-clothing business: photos, AI catalog help, Meesho template files, upload tracking, catalog status,
stock, orders, returns, payments, sales and profit, an AI business assistant, style photos, and a data backup.

**It never logs in to Meesho and never needs your Meesho password, OTP or API.** Meesho has no verified public API, so everything works with files
you download from your Supplier Panel and actions you confirm yourself. Nothing is uploaded, shipped, cancelled, paid or refunded by the app.

## Parts
- `web/` Next.js app (Vercel). `api/` Python FastAPI server (Render). Supabase: Postgres + login + private photo storage. `supabase/schema_phase*.sql` the database.
- The server talks to Supabase **as the signed-in user** with the public anon key, so row-level security protects every row. No service key is used.

## Set up from zero
1. **Supabase**: new project. Run `supabase/schema_phase1.sql` ... `schema_phase14.sql` in order (SQL editor). Create a user in Authentication.
2. **Render** (web service, root directory `api`, build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`). Environment variables:
   `SUPABASE_URL`, `SUPABASE_ANON_KEY` (public anon key only), `GEMINI_API_KEY` (from Google AI Studio; only here, never in the web app),
   `GEMINI_MODEL` (currently `gemini-3.5-flash-lite`), `ALLOWED_ORIGINS` (your Vercel address).
3. **Vercel** (root directory `web`). Environment variables: `NEXT_PUBLIC_API_URL` (Render address), `NEXT_PUBLIC_MEESHO_SUPABASE_URL`,
   `NEXT_PUBLIC_MEESHO_SUPABASE_ANON_KEY`.
4. Open the Vercel address on the iPhone in Safari, sign in, Share > Add to Home Screen.
5. After every code change: push to GitHub, then trigger a deploy on Render (auto-deploy did not fire in testing). Vercel deploys on push.

## Daily use
Photos > Process > Identify > Catalog > Meesho catalog files (Excel) > upload it yourself in Supplier Panel > mark status in Upload queue / Catalog status.
Orders, Returns and Payments take the files you download from Meesho. AI Manager shows alerts and answers questions from your stored data only.
Settings > Download backup once a month.

## Tests
`cd api && python -m unittest discover -s tests` (231 tests, fake database and fake AI). See `docs/` for per-phase reports and `docs/final_report.md`.

## Never commit
API keys, `.env`, and Meesho's own template or report files (this repository may be public).
