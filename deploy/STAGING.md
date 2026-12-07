# Preliminary website for Sir (staging)

A second copy of the site, on its own subdomain, behind a user and password, where Sir can see the complete working:
the cards with the real database (Atlas), the S1 QUERY + S2 FILTER page for ANY model, the button "Run the search now"
(it runs the 12 queries in eBay) and the tool "Check a listing". The public site does not have those tools.

1. DNS: make an A record for a subdomain (for example `preview.yourdomain.com`) that points to the server.
2. In `deploy/`, copy `.env.example` to `.env` (`chmod 600 .env`) and set, besides the normal values:
   - `DOMAIN=preview.yourdomain.com`
   - `CADDYFILE=./Caddyfile.staging`
   - `STAGING_USER=sir` and `STAGING_HASH='...'`. Make the hash with
     `docker run --rm caddy:2 caddy hash-password --plaintext 'THE_PASSWORD'` and put it in SINGLE quotes.
   - `S1_PUBLIC=1` and `VITE_SHOW_S1=1`
   - `EBAY_APP_ID` and `EBAY_CERT_ID` (the PRODUCTION keyset; they stay in this file on the server, never in the chat or in git)
3. `docker compose -f docker-compose.prod.yml --env-file .env up -d --build`
4. Open `https://preview.yourdomain.com/s1` (it asks for the user and password), enter a model and press "Run the search now".
5. Give Sir the address, the user and the password by a private channel.

Notes
- One search at a time (it takes about a minute and uses about 50 calls of eBay; the limit is 5,000 per day).
- The saved searches are in `s1_data/` (outside the container): include it in the JetBackup paths.
- The public site (normal `Caddyfile`, no S1 variables) hides these tools.
