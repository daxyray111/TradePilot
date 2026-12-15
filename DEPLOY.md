# Deployment

> Deploying on Railway instead of your own server? Follow `RAILWAY.md`.

1. On a Linux server with Docker, point your domain's DNS at it and open ports 80 and 443.
2. `cp .env.example .env`, then set POSTGRES_PASSWORD (letters and digits only), SECRET_KEY, ENCRYPTION_KEY, the SMTP settings and `DOMAIN=your.domain`.
3. `chmod 600 .env`
4. `docker compose -f docker-compose.prod.yml up -d --build` (HTTPS certificates are automatic).
5. Check `https://your.domain/health`.

Run one API process only: strategies, order matching and rate limits live in it.

## Backups
Daily dumps go to `./backups`, kept 14 days. Copy them off the server, encrypted.
Store ENCRYPTION_KEY separately; the dumps are useless for broker keys without it.
Test `scripts/restore.sh` on a spare machine before you rely on it.

## Monitoring
Point an uptime monitor at `/health`. Watch `docker compose -f docker-compose.prod.yml logs` for errors and `BACKUP FAILED`.

## Security checklist (open items)
- [ ] Rate limits are in memory and reset on restart.
- [ ] Someone who knows an email address can temporarily block its logins.
- [ ] No way to turn off or recover two-factor in the app.
- [ ] Set up a firewall, SSH keys and OS updates on the server.
- [ ] Get an independent review before any live trading.
