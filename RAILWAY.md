# Deploying on Railway

One Railway project, three services: **Postgres**, **backend** (the API) and **frontend** (the website). The
frontend serves the site and forwards `/api` to the backend, so the browser sees one address. That matters: the
login cookie is `SameSite=Strict` and would not work across two different `*.up.railway.app` addresses.

## 1. Put the code on GitHub
Push this whole `tradepilot` folder to a GitHub repository (the `.gitignore` already keeps `.env` out).

## 2. Create the project
1. Railway → **New Project** → **Deploy PostgreSQL**.
2. **New** → **GitHub Repo** → pick the repository. Name the service `backend`. In **Settings → Source**, set
   **Root Directory** to `/backend`. Also in **Settings**, set **Config as Code → Config file path** to `/backend/railway.toml` (Railway does not look
   for it inside the root directory by itself). It sets the Dockerfile build, the `/health` check and one replica.
3. **New** → **GitHub Repo** again, same repository. Name it `frontend`, set **Root Directory** to `/frontend`.
   Config file path: `/frontend/railway.toml` (it builds `Dockerfile.railway` and checks `/health`).

## 3. Backend variables (service `backend` → Variables)
Generate the two secrets on your computer:

    python -c "import secrets;print(secrets.token_urlsafe(48))"                                  # SECRET_KEY
    python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"      # ENCRYPTION_KEY

| Variable | Value |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (the app adds the driver name itself) |
| `SECRET_KEY` | the first value above |
| `ENCRYPTION_KEY` | the second value above. **Back it up somewhere safe**: lost key = stored broker keys unreadable |
| `COOKIE_SECURE` | `true` |
| `PORT` | `8000` |
| `HOST` | `::` (lets the frontend reach it over Railway's private network) |
| `FORWARDED_ALLOW_IPS` | `*` |
| `LIVE_TRADING` | `false` = demo only. `true` lets each user link their own Binance account on the Broker page (money stays at Binance; each buy is capped at `LIVE_MAX_ORDER`). Only turn on after you have read the risk notes in `DEPLOY.md` |
| `RESEND_API_KEY` | from https://resend.com (see "Email" below) |
| `MAIL_FROM` | an address on a domain you verified in Resend, e.g. `TradePilot <no-reply@yourdomain.com>` |
| `OWNER_EMAIL` | your email. When you register with it and verify it, you become Super Administrator |
| `LLM_API_KEY` | optional, for AI commentary |
| `REQUIRE_EMAIL_VERIFICATION` | `false` (default): people sign up and sign in at once, no email needed. Set `true` only after email works |
| `ADMIN_NAME`, `ADMIN_PASSWORD` | with `OWNER_EMAIL`, creates your Super Administrator account when the backend starts (password 8+ characters) |
| `ADMIN_SECRET_CODE` | unlocks admin sign-up on `/admin`. Leave empty to disable |

**Sign-in pages:** traders use `https://YOUR-DOMAIN/`; administrators use `https://YOUR-DOMAIN/admin`.
Both pages show a Website / Server / Database check, so you can see at once whether the three are connected.

Do **not** generate a public domain for the backend.

## 4. Frontend variable (service `frontend` → Variables)
| Variable | Value |
|---|---|
| `API_URL` | `http://${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000` |

Then **Settings → Networking → Generate Domain** (or add your own domain). Railway supplies `PORT` and HTTPS.

## 5. Deploy and check
Deploy `backend` first (it runs the database migrations on start), then `frontend`.
- `https://YOUR-DOMAIN/health` should show `{"status":"ok"}` (this goes through to the API and the database).
- Register with `OWNER_EMAIL`, paste the token from the email, log in: the **Administration** page appears.

## Email
Railway blocks outbound SMTP on most plans, so the app sends mail through Resend's HTTPS API. Without
`RESEND_API_KEY` verification and reset emails are only written to a file inside the container, so nobody can sign up.
In Resend, add and verify your domain, create an API key, and use an address on that domain in `MAIL_FROM`.

## Things to know
- **Keep one replica.** Strategies, order matching and rate limits live in the API process.
- **Backups.** The compose backup container does not exist here. Turn on Railway's Postgres backups (paid plans) or
  run `pg_dump` from your computer with the database's public connection string, and store `ENCRYPTION_KEY` separately.
- **Region.** Market data comes from Binance. Binance refuses some regions (notably the US). If prices fail with
  errors, move the backend to another region (Europe or Southeast Asia) in **Settings → Deploy → Region**.
- **Frontend can't reach the backend (502).** Check `API_URL`, that `PORT=8000` and `HOST=::` are set on the backend,
  and that the backend deployed successfully. If your Railway environment's private network is IPv4-only, set
  `HOST=0.0.0.0`. As a last resort set `API_URL` to the backend's public `https://` address.
- **Rate limits by IP.** Limits (logins, registrations) are per client IP and kept in memory. Behind Railway's proxies
  the IP comes from forwarded headers; check after launch that two different people are not counted as one (try a
  few registrations from two networks). Fixing this properly needs Redis (see the open items in `DEPLOY.md`).
- **Still demo only.** Real deposits and trading stay off. Get the independent review in `DEPLOY.md` before changing that.
