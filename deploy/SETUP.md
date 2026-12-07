# Deploy on the ReliableSite dedicated server (Ubuntu)

Assumptions: Ubuntu 22.04/24.04, a domain whose DNS **A record points to the server's IP**, MongoDB stays on Atlas
(add the server's IP under Atlas > Network Access). Run as root or with sudo.

## 1. Server basics
```bash
apt update && apt -y upgrade
apt -y install ufw git curl
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw --force enable
curl -fsSL https://get.docker.com | sh          # installs Docker + the compose plugin
```

## 2. Get the project and configure it
```bash
git clone <your repo> /opt/card_web && cd /opt/card_web/deploy
cp .env.example .env && chmod 600 .env && nano .env     # DOMAIN, MONGO_URL (read-only), BACKUP_MONGO_URL
```
"Get it" clicks are written to the `card_web` database, so that needs a user with write access
(see the main README). Never commit `.env`.

## 3. Start
```bash
docker compose -f docker-compose.prod.yml --env-file .env up -d --build
curl https://YOUR_DOMAIN/api/health        # {"ok":true,...}
curl https://YOUR_DOMAIN/sitemap.xml
```
Caddy gets the HTTPS certificate on the first request (DNS must already point here). Update later with
`git pull && docker compose -f docker-compose.prod.yml --env-file .env up -d --build`.

## 4. Backups (two layers)
1. **mongodump (nightly):**
```bash
echo '30 3 * * * root /opt/card_web/deploy/backup/mongodump.sh >> /var/log/modid-backup.log 2>&1' > /etc/cron.d/modid-backup
/opt/card_web/deploy/backup/mongodump.sh && ls -lh /var/backups/modid     # run once by hand to check
```
2. **JetBackup (Linux Stand Alone):** in its configuration add `/var/backups/modid` (the dumps) and `/opt/card_web/deploy/.env`
(your settings) to the backed-up paths, set a daily schedule, and check the first run in its panel. Docker volumes are not
needed: the code is in git, the data is in Atlas, and the certificate is reissued automatically.

**Test a restore once** (a backup you have never restored is not proven):
`docker run --rm -i -e URL="$MONGO_URL" mongo:7 sh -c 'mongorestore --uri="$URL" --archive --gzip --nsFrom="prod_db.*" --nsTo="restore_test.*"' < /var/backups/modid/prod_db-<stamp>.archive.gz`
(needs a user that can write; use a scratch database, never restore over prod_db by mistake).

## 5. After it is live
Submit `https://YOUR_DOMAIN/sitemap.xml` in Google Search Console.
