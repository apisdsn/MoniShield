# Deploying MoniShield to a new VPS until it can be opened via a domain

Flow: **DNS → prepare the VPS (user, firewall, Docker) → fetch the code → fill in `.env` → build + run the `https` profile
(automatic Let's Encrypt certificate) → sign in → set up the data sources (S3 / Kafka)**. Estimated time: 30–60 minutes.

All commands below are run on the VPS unless stated otherwise. Replace `monishield.domainanda.id`, `IP_VPS`, and
`admin@domainanda.id` with your own.

---

## 0. What you need

| Requirement | Minimum | Notes |
|---|---|---|
| VPS | Ubuntu 24.04 LTS (or 22.04), 2 vCPU, **4 GB RAM**, 40 GB SSD | +2 GB RAM if running Kafka on the same VPS (`kafka` profile) |
| Domain | one (sub)domain, e.g. `monishield.domainanda.id` | access to its DNS settings |
| GitHub access | repo `apisdsn/MoniShield` | private repo: a GitHub token (fine-grained, *Contents: read*) or a deploy key |
| Ports open from the internet | 22 (SSH), 80, 443 | 80 is required for Let's Encrypt verification + the redirect to https |
| VPS outbound access | internet | downloading images/packages at build time, map & IP reference data (see `06-docker.md` §7) |

---

## 1. Point the domain to the VPS

In your domain's DNS panel create the records:

| Type | Name | Value | TTL |
|---|---|---|---|
| `A` | `monishield` | `IP_VPS` | 300 |
| `AAAA` (if the VPS has IPv6) | `monishield` | VPS IPv6 | 300 |

Check from your computer (may take a few minutes):

```sh
dig +short monishield.domainanda.id      # must show IP_VPS
```

> **Cloudflare**: the first time, set the record to **DNS only** (grey cloud) so Let's Encrypt can verify.
> If you want to use the Cloudflare proxy (orange cloud) afterwards, set SSL/TLS to **Full (strict)**.

---

## 2. Prepare the VPS (once)

Sign in as root (or the sudo user from the VPS provider):

```sh
ssh root@IP_VPS

# dedicated user + the same SSH key
adduser monishield
usermod -aG sudo monishield
rsync --archive --chown=monishield:monishield ~/.ssh /home/monishield

# updates + tools
apt update && apt -y upgrade
apt -y install git curl ufw fail2ban unattended-upgrades
dpkg-reconfigure -plow unattended-upgrades        # automatic security updates: choose "Yes"

# firewall: only SSH, http, https
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw enable

# 4 GB RAM: add 2 GB of swap so the build and the first ingest do not run out of memory
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

Log out, then sign in again as the new user: `ssh monishield@IP_VPS`.
(Optional, recommended: disable root login & SSH passwords — `PermitRootLogin no`, `PasswordAuthentication no` in
`/etc/ssh/sshd_config`, then `sudo systemctl restart ssh`. Make sure key-based login works first.)

---

## 3. Install Docker

```sh
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker monishield
newgrp docker                                   # or log out and back in over SSH
docker version && docker compose version       # Docker 24+ and Compose v2
```

> **Important — Docker bypasses ufw** for ports published by containers. The MoniShield compose file deliberately only
> publishes 80/443 (https proxy) to the internet; app, pgAdmin, DbGate, and Kafka are bound to `127.0.0.1`.
> Do not change that binding to `0.0.0.0` without `DOCKER-USER` rules (see §9).

---

## 4. Fetch the code

```sh
sudo mkdir -p /srv && sudo chown monishield: /srv
cd /srv
git clone https://github.com/apisdsn/MoniShield.git             # private repo: GitHub username + token as the password
cd MoniShield
git checkout prd                                                 # production branch (dev -> stg -> prd, see CONTRIBUTING.md)
mkdir -p /srv/logs                                               # date log folders (may stay empty when using S3/Kafka)
```

The date log folders (`YYYY-MM-DD/<namespace>/<service>/…`) are not in the repo. Copy old log folders to `/srv/logs`
if you want their history to show, or leave it empty and fill it via S3 sync, Kafka, or **Upload log folder** in the UI.

---

## 5. Fill in `.env`

```sh
cp .env.example .env
# three random secrets (run 3 times, copy each one)
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
nano .env
```

Minimum contents (find the lines in `.env.example`; for lines starting with `#`, remove the `#`):

```sh
DOCKER_LOG_DIR=/srv/logs                       # log folder on the host (mounted read-only)
POSTGRES_PASSWORD=<random secret 1>
S4_JWT_SECRET=<random secret 2>
S4_JOB_TOKEN=<random secret 3>
S4_ADMIN_USER=admin
S4_ADMIN_PASSWORD=<first admin password, min. 12 characters>
S4_COOKIE_SECURE=true                          # must be true on https
DOCKER_DOMAIN=monishield.domainanda.id
DOCKER_ACME_EMAIL=admin@domainanda.id          # Let's Encrypt notifications
```

Optional now (can also be done later from the **Configuration** page): `MAXMIND_ACCOUNT_ID`/`MAXMIND_LICENSE_KEY` (IP locations
on the map), `S4_IMPORT_BUCKETS` + AWS keys (S3 import), `S4_KAFKA_*` (logs from Rancher), notifications.
`S4_IMPORT_BUCKETS` can only be set in `.env`.

Allow the container (uid/gid 10001) to read **and write** `.env` (the Configuration page saves to it):

```sh
sudo chgrp 10001 .env && chmod 660 .env
```

---

## 6. Build and run

```sh
docker compose build                           # ±3–6 minutes the first time
docker compose --profile https up -d           # app + PostgreSQL + Caddy (automatic https)
docker compose ps                              # app "healthy", https "running"
docker compose logs -f https                   # wait for "certificate obtained successfully", then Ctrl+C
```

On its first start the app ingests all folders in `DOCKER_LOG_DIR` and downloads the map/IP reference data; follow
its progress with `docker compose logs -f app`. Docker restarts all services by itself after a VPS reboot
(`restart: unless-stopped`).

> Docker Hub rate-limits anonymous pulls. If build/up fails with `429 Too Many Requests`: `docker login` (free account),
> then retry.

---

## 7. Check from the internet

```sh
curl -I http://monishield.domainanda.id        # 308 -> https://…
curl -s https://monishield.domainanda.id/api/health    # {"ok":true}
```

Open `https://monishield.domainanda.id` → sign in as `admin` + `S4_ADMIN_PASSWORD` → change the password when asked.

### HTTPS and HSTS

Caddy sends `Strict-Transport-Security: max-age=31536000; includeSubDomains` (`deploy/Caddyfile.letsencrypt`, and the
same header in the extra sites in `deploy/sites/*.caddy`, e.g. the portfolio on `apisdsn.com` and `www.apisdsn.com`).
A browser that has seen it opens the domain **and every subdomain** only over https for a year. So:

- **Every subdomain of `apisdsn.com` must work over https** (a valid certificate), including ones not served by this
  server. A subdomain that only works over plain http becomes unreachable for visitors who have seen the header.
- If a subdomain has a problem, change the header temporarily to `"max-age=0"` in the affected files and deploy: the
  next time a browser opens `apisdsn.com` (or the MoniShield domain) it forgets the HSTS rule. Put the year back once
  the subdomain works over https.
- **Behind Cloudflare** (orange cloud): set `S4_TRUST_CLOUDFLARE=true` in `.env`. The app then takes the visitor's address
  from `CF-Connecting-IP`, but only when the request came from one of Cloudflare's ranges (`S4_CLOUDFLARE_IPS`, built-in
  list from cloudflare.com/ips); otherwise every visitor is recorded as a Cloudflare server and shares one login limit.
- The header has no `preload` on purpose, and the domain is not registered at hstspreload.org (that list is hard to
  leave). TLS settings are Caddy's defaults (TLS 1.2 and newer).

### Collector receiver subdomain

Collectors (docs/12-collector.md) send logs to their own host name that is **not behind the Cloudflare proxy**, so the logs of a
client never pass a third party. This server's Caddy serves it with its own Let's Encrypt certificate. On that host only
`/api/v1/collector/*`, `/collector/install.sh` and `/collector/install.ps1` are reachable (everything else answers 404, so the
dashboard is not available there), bodies are limited to 10 MB and no request is logged.

1. **Cloudflare DNS:** add an `A` record (for example `ingest`) to the server's IP with Proxy status **DNS only** (grey cloud).
   Add the `AAAA` record only if the server has IPv6.
2. **On the server, in `.env`:** `DOCKER_INGEST_DOMAIN=ingest.<domain>`. Leave `S4_COLLECTOR_PUBLIC_URL` empty unless another
   address is wanted (empty means `https://<DOCKER_INGEST_DOMAIN>`). Optionally `DOCKER_MAIN_CLOUDFLARE_ONLY=1`. The trade-off:
   a DNS only record shows the server's IP publicly, so the dashboard could be opened directly, bypassing Cloudflare. The guard
   keeps the main site reachable only through Cloudflare (a request from any other address is dropped; monitors and scripts
   that call the main domain directly must use the ingest host or go through Cloudflare). If Cloudflare changes its ranges the
   list must be refreshed: `python tools/cloudflare_ips.py --fetch` (rewrites `CLOUDFLARE_IPS` in
   `monishield/domain/client_address.py`, which the app also uses for `CF-Connecting-IP`, and `deploy/caddy/cloudflare-only.caddy`),
   commit and deploy.
3. **Deploy** (the CI deploy, or `bash deploy/remote-deploy.sh`; a changed Caddy file or value recreates the Caddy container),
   then check:
   - `curl -I https://ingest.<domain>/collector/install.sh` gives 200
   - `curl -I https://ingest.<domain>/` gives 404
   - the dashboard still opens through the normal domain
   - with the guard on, `curl -k --resolve <main domain>:443:<server ip> https://<main domain>/` is refused (empty reply)
4. **Then on the Collectors page:** Add collector, copy the commands, run them on the server to watch.

**After the release of stage 58** (every endpoint under `/api/v1`): an installed collector still sends to the old address and gets 404 (its
data waits in its queue). Run `install.sh --upgrade` (Windows `install.ps1 -Upgrade`) on each collector host; the command is on the
Collectors page. See "Changes" in `docs/12-collector.md`.

### Access log of the main site (`DOCKER_ACCESS_LOG`)

The `https` profile writes a JSON access log of the main site to stdout, the container log that a collector on the Docker host reads
(`docs/12-collector.md`, "Live map"; rule `format = "caddy-json"`, `docs/11-log-formats.md`). `DOCKER_ACCESS_LOG=1` is the default,
`0` turns it off. It is generated at every start like the other optional files (`deploy/caddy/access-log.caddy`), and a changed value or
file recreates the Caddy container. Cookies, `Authorization`, `Proxy-Authorization`, the encrypted-body header (`X-Ms-Enc`), the answer
headers and the TLS details are removed from every entry; the path (with its query), the user agent and the referer stay, so
treat the container log like the other logs. The collector receiver host is never logged (machine traffic).

Behind Cloudflare the connection comes from a Cloudflare server. Caddy therefore trusts the Cloudflare ranges as proxies and takes the
visitor from `Cf-Connecting-Ip` (`trusted_proxies static …` and `client_ip_headers Cf-Connecting-Ip` in the global options, generated into
`deploy/caddy/trusted-proxies.caddy` by `tools/cloudflare_ips.py` from the same list as the origin guard), so `request.client_ip` in the
log is the visitor. A request that does not come from a Cloudflare address keeps its own address; the header is not believed.

With `DOCKER_INGEST_DOMAIN` empty nothing changes and no certificate is requested. The app sees the collector's own address
(Caddy replaces `X-Forwarded-For`) and never believes a `Cf-Connecting-Ip` sent there.

---

## 8. After the first sign-in

1. **User menu → Configuration** (everything is saved to `.env` and takes effect immediately):
   - **AWS S3** + **Automatic S3 folders** (e.g. `s3://example-log-bucket/k8s-logs`) → *Test connection*.
   - **Kafka** (for realtime logs from Rancher; §9) → *Check messages in topic*.
   - **MaxMind GeoLite2** → *Test connection*.
   - **Notifications**: dashboard address = `https://monishield.domainanda.id`; Telegram/Discord/email → *Send test*.
2. **User menu → Manage users**: create accounts for team members (role *user* = view only).
3. **Ingest & import**: check the ingest status and the S3 and Kafka cards.

---

## 9. (Optional) Realtime logs from Rancher via Kafka

**A. An office Kafka already exists (recommended, with SASL/TLS)**: enter the broker, topic, security, username & password in
**Configuration → Kafka**. The VPS only needs to be able to reach that broker (outbound).

**B. Kafka on this VPS** (`kafka` profile). Add to `.env`:

```sh
DOCKER_KAFKA_HOST=IP_VPS                       # address entered in Rancher
DOCKER_KAFKA_BIND=0.0.0.0
DOCKER_KAFKA_PORT=9094
S4_KAFKA_BROKERS=kafka:9092
S4_KAFKA_TOPIC=k8s-logs
```

```sh
docker compose --profile https --profile kafka up -d
```

This listener has **no password and no encryption** — the logs contain user IP addresses. Restrict port 9094 to the outbound IPs of the
cluster nodes only (ufw does not apply to Docker ports, so use the `DOCKER-USER` chain):

```sh
IP_CLUSTER=203.0.113.10                         # public outbound IP of the Rancher nodes (ask the network admin)
sudo iptables -I DOCKER-USER -p tcp -m conntrack --ctorigdstport 9094 -j DROP
sudo iptables -I DOCKER-USER -p tcp -m conntrack --ctorigdstport 9094 -s $IP_CLUSTER -j ACCEPT
sudo apt -y install iptables-persistent && sudo netfilter-persistent save
```

Safer still: connect the cluster and the VPS via a VPN (e.g. WireGuard) and set `DOCKER_KAFKA_HOST` to the VPN address.

In **Rancher → Cluster → Tools → Logging → Kafka**: Endpoint Type **Broker**, Endpoint `IP_VPS:9094`, Topic
`k8s-logs`, Flush Interval **5–10** seconds, **Enable JSON Parsing unticked** → Save. Within a few seconds the
**Logs from Kafka** card on the Ingest & import page shows incoming messages; the map shows the **LIVE** badge.

---

## 10. Backups

```sh
mkdir -p /srv/backup
# accounts, sessions, audit, history (required): every night at 01.30
( crontab -l 2>/dev/null; echo '30 1 * * * cd /srv/MoniShield && docker compose exec -T postgres pg_dump -U monishield monishield | gzip > /srv/backup/pg-$(date +\%F).sql.gz && find /srv/backup -name "pg-*.sql.gz" -mtime +14 -delete' ) | crontab -
cp /srv/MoniShield/.env /srv/backup/env-$(date +%F)    # after changing the configuration (contains secrets: store it safely)
```

Raw logs from S3/Kafka import are in the `monishield_s4-inbox` volume; the DuckDB database (`s4-data`) can be rebuilt
from the logs. Details: `06-docker.md` §8.

---

## 11. Application updates

```sh
cd /srv/MoniShield && git pull                 # prd branch
docker compose build && docker compose --profile https up -d     # add --profile kafka if used
```

Data, accounts, and certificates are kept (they live in volumes). With automatic deployment (§13) this happens by
itself on every push to `prd`.

---

## 12. Common problems

| Symptom | Cause / action |
|---|---|
| `https` fails to obtain a certificate (`docker compose logs https`) | DNS does not point to the VPS yet (`dig`), ports 80/443 are closed in the VPS provider's firewall, or the Cloudflare proxy was orange the first time. Fix it, then `docker compose restart https`. Do not retry too often (Let's Encrypt rate limits). |
| The `https` container stops immediately: "set DOCKER_DOMAIN and DOCKER_ACME_EMAIL in .env" | Those two lines are not filled in `.env` yet. |
| 502 page | the app is not healthy yet: `docker compose ps`, `docker compose logs app` (the first ingest can take a few minutes). |
| Sign-in succeeds but you are signed out right away | `S4_COOKIE_SECURE` must be `true` on https and the address must be opened via `https://`. |
| Configuration page: "The server cannot write this file" (`.env`) | `sudo chgrp 10001 .env && chmod 660 .env` in `/srv/MoniShield`. |
| Map without locations | MaxMind not set yet (Configuration → MaxMind) or the VPS cannot reach `download.maxmind.com`. |
| Opening pgAdmin / DbGate | only from the VPS: from your computer `ssh -L 5050:127.0.0.1:5050 -L 5051:127.0.0.1:5051 monishield@IP_VPS`, then `docker compose --profile pgadmin --profile dbgate up -d` and open `http://localhost:5050` / `:5051`. |

---

## 13. Automatic deployment with GitHub Actions

Every push to `prd` runs the CI checks (commit messages, Python tests, web build); when all pass, the **Deploy** job
connects to the server over SSH and runs `deploy/remote-deploy.sh`: fetch the exact tested commit, build, restart, and
wait until the app's healthcheck reports `healthy`. A failed check never deploys. `.env` (all secrets) stays on the
server; GitHub only holds an SSH key.

The first run can also migrate an older checkout (e.g. `/srv/dashboard-logging/v2`): it clones the repo and copies the
old `.env`. Both checkouts use the compose project name `monishield`, so the same containers and volumes (data,
accounts, inbox, Kafka, certificates) are reused — nothing is lost and no `down` is needed.

### Once on the server (as your sudo user, e.g. `ubuntu`)

```sh
sudo adduser --disabled-password --gecos "" deploy        # dedicated user for deployments
sudo usermod -aG docker deploy                            # note: the docker group is root-equivalent; keep this key safe
sudo install -d -o deploy -g deploy /srv/MoniShield       # where the repo is cloned
sudo install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
```

On your own computer (Linux, macOS, or Git Bash on Windows), create a key pair for GitHub only and put the public half
on the server. `/home/deploy/.ssh` belongs to `deploy` (mode 700), so the key is appended with `sudo tee`; a plain
`cat >> …` as your own user fails with *Permission denied*. The key text travels inside the command, so no file has
to be copied first, and `-t` lets `sudo` ask for your password:

```sh
ssh-keygen -t ed25519 -C monishield-deploy -N "" -f ~/monishield-deploy
KEY=$(cat ~/monishield-deploy.pub)
ssh -t ubuntu@SERVER_IP "echo '$KEY' | sudo tee -a /home/deploy/.ssh/authorized_keys > /dev/null \
  && sudo chown deploy:deploy /home/deploy/.ssh/authorized_keys && sudo chmod 600 /home/deploy/.ssh/authorized_keys && echo OK"
ssh -i ~/monishield-deploy deploy@SERVER_IP 'id && docker ps --format "{{.Names}}"'   # no password prompt; groups include docker
ssh-keyscan -p 22 SERVER_IP                         # copy the output for DEPLOY_KNOWN_HOSTS
```

GitHub's hosted runners connect from changing addresses, so SSH (port 22, key only — `PasswordAuthentication no` in
`/etc/ssh/sshd_config`) must be reachable from the internet; keep the Kafka (9094) and other ports restricted as in §2.

### Once on GitHub

Repository **Settings → Environments → New environment `production`** (optionally add *Required reviewers* so every
deploy waits for an approval click), then in that environment:

| Kind | Name | Value |
|---|---|---|
| Secret | `DEPLOY_HOST` | server IP or host name |
| Secret | `DEPLOY_USER` | `deploy` |
| Secret | `DEPLOY_SSH_KEY` | contents of the private key `monishield-deploy` |
| Secret | `DEPLOY_KNOWN_HOSTS` | output of `ssh-keyscan` above |
| Secret (optional) | `DEPLOY_PORT` | SSH port when not 22 |
| Variable or secret | `DEPLOY_DIR` | `/srv/MoniShield` (default) |
| Variable or secret | `DEPLOY_PROFILES` | compose profiles, comma-separated, e.g. `https,kafka` (default `https`) |
| Variable or secret (first run only) | `DEPLOY_MIGRATE_FROM` | `/srv/dashboard-logging/v2` to copy its `.env`; remove after the first deploy |

Before the first run, check the key from your own machine: `ssh -i ~/monishield-deploy deploy@SERVER_IP 'id && docker ps'`
must print the `deploy` user (with the `docker` group) and the container list without asking for a password.

### What deploys and what does not

| You do | CI runs the checks | Deploys to the server |
|---|---|---|
| push or merge into `dev` | only when the same files have no green run yet | **no** |
| merge `dev` → `stg` | only when the same files have no green run yet | **no** |
| merge `stg` → `prd` | only when the same files have no green run yet | **yes**, automatically, once every check is green or skipped |
| open a pull request (any branch) | only when the same files have no green run yet | **no** |
| **Actions → CI → Run workflow → another branch** | yes, always | **no** |
| **Actions → CI → Run workflow → branch `prd`** | only when the same files have no green run yet | **yes** (re-deploys the current `prd`) |

Only `prd` deploys. `stg` is where you try a release before it reaches production.

The same files are tested once. A pull request, its merge and the promotions `dev` → `stg` → `prd` normally hold exactly the
same file tree. When every check passed, the job **Record the green run** stores a small artifact named after that tree (kept
14 days); the first job of every run, **Earlier green run of the same code**, looks for it and skips the checks when it
exists. Only the commit messages are always checked. Any difference (a commit made on `prd` itself, a conflict resolution, a
changed workflow) is another tree, and every check runs before the deploy. Records made by pull requests from forks do not
count. The job summary says which case applied. If *Required reviewers* is set on
the `production` environment, the deploy job waits on the run page until a reviewer clicks **Approve and deploy**.

### Before the first deploy (checklist)

1. The server steps above are done and the key check prints the `deploy` user without a password prompt.
2. The `production` environment has `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` and `DEPLOY_KNOWN_HOSTS`.
3. `DEPLOY_PROFILES` matches what runs today: `https,kafka` when Kafka is used, otherwise `https`.
4. One of these is true, otherwise the first deploy stops with `.env is missing`:
   - `DEPLOY_MIGRATE_FROM` = `/srv/dashboard-logging/v2` (the old checkout whose `.env` is copied), or
   - `/srv/MoniShield/.env` already exists on the server.

### Every release, step by step

**Step 1: promote `dev` to `stg` (checks only, nothing is deployed)**

1. GitHub → **Pull requests → New pull request**: base `stg`, compare `dev` → **Create pull request**.
2. Title: `chore(release): promote dev to stg`. In the description, list what is included (example below).
3. Wait until the CI checks on the pull request are green.
4. Merge with **Create a merge commit** (see *Which merge button* below). The merge commit message may stay as GitHub
   suggests, or be `chore(release): promote dev to stg (#<PR number>)`.
5. Test the release on staging if you run one.

**Step 2: promote `stg` to `prd` (this deploys)**

1. **New pull request**: base `prd`, compare `stg` → title `chore(release): promote stg to prd`.
2. Add *Merging this deploys to production.* to the description and wait for green checks.
3. Merge with **Create a merge commit**.
4. Open **Actions → CI**, click the run for `prd` and watch the job **Deploy to the production server**.

**Step 3: check the result**

- The job log ends with `==> deployed <commit>: app is healthy`.
- The site opens and you can sign in.
- On the server: `cd /srv/MoniShield && docker compose ps` shows every service `Up` and the app `(healthy)`.
- After the first successful deploy, delete `DEPLOY_MIGRATE_FROM` from the environment; it is no longer needed.

Pull request description example:

```
## Changes
- feat(kafka): label Kafka folders with "(Kafka)"
- ci: deploy prd to the server automatically after CI passes
- docs: deploy key setup for the production server

## Checklist
- [x] CI green on dev
- [ ] Production environment secrets set
```

### Which merge button

Always use **Create a merge commit** for `dev` → `stg` and `stg` → `prd`:

| Button | Use for promotions? | Why |
|---|---|---|
| Create a merge commit | **yes** | keeps the same commits on all three branches, so the next promotion is clean |
| Squash and merge | no | turns the release into one new commit that `dev` does not have; the next promotion conflicts |
| Rebase and merge | no | rewrites the commits with new hashes; `stg`/`prd` drift away from `dev` the same way |

Squash is fine for a feature branch (`feat/…` → `dev`) as long as the squashed message is a Conventional Commit.
The CI commit check skips merge commits, so GitHub's default `Merge pull request #… from …` message also passes.

### Re-deploy, roll back, and when it fails

- **Re-deploy without a new commit:** Actions → CI → **Run workflow** → branch `prd` → **Run workflow**.
- **Roll back:** revert the bad commit (`git revert <commit>` on a `fix/…` branch, pull request to `prd`); the merge
  deploys the reverted code. Merge the revert back into `stg` and `dev` afterwards, as for any hotfix.
- **When the deploy job fails**, read the last lines of its log:

| Log message | Cause | Fix |
|---|---|---|
| `Deploy secrets not set: …` | a secret is missing or not in the `production` environment | add it under Settings → Environments → `production` |
| `Permission denied (publickey)` | the public key is not in `/home/deploy/.ssh/authorized_keys`, or `DEPLOY_SSH_KEY` is not the matching private key | repeat the key step above; paste the whole private key including the `BEGIN`/`END` lines |
| `Host key verification failed` | `DEPLOY_KNOWN_HOSTS` is empty or from another server | run `ssh-keyscan` again and replace the secret |
| `Connection timed out` | port 22 is closed to the internet (firewall / security group) | open the SSH port; keep password login disabled |
| `open …/.env: permission denied` | `.env` was replaced or edited as root, so `deploy` cannot read it (deploys before this fix) | `sudo chown deploy:10001 /srv/MoniShield/.env && sudo chmod 660 /srv/MoniShield/.env`, then run the job again; the deploy script now does this itself |
| `.env is missing` | first deploy without an existing `.env` | set `DEPLOY_MIGRATE_FROM` or create `/srv/MoniShield/.env` (§5) |
| `permission denied … docker.sock` | `deploy` is not in the `docker` group | `sudo usermod -aG docker deploy`, then run the job again |
| `app is 'unhealthy' after 180s` | the app does not start; the log shows its last 40 lines | fix the cause shown there (often a wrong value in `.env`) |

When the build fails, the containers that were running keep running, so production stays up.

---

*Verified 2026-10-07 in the developer environment (Docker 29.8.2): `https` profile with Caddy 2.10.2 — http → https
(308), HSTS, login with a `Secure; HttpOnly` cookie over https; a real Let's Encrypt certificate could not be tested
there (it needs a public domain), so steps 6–7 are the first check on your VPS.*
