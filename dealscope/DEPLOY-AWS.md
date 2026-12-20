# Deploying DealScope-AI to AWS (EC2 + docker-compose)

Production topology:

```
                Internet
                   │  443/80
          ┌────────▼─────────┐
          │   EC2 instance   │
          │  ┌────────────┐  │
          │  │   nginx    │  │  TLS termination, reverse proxy
          │  └─────┬──────┘  │
          │  ┌─────▼──────┐  │
          │  │ web (gunicorn + whitenoise)
          │  ├────────────┤  │
          │  │ celery     │  │
          │  │ celery-beat│  │
          │  └─────┬──────┘  │
          └────────┼─────────┘
        ┌──────────┼───────────┐
        ▼                      ▼
  RDS PostgreSQL        ElastiCache Redis
   (managed)               (managed)
```

The web/celery/beat containers run from **one image** built on the box. Postgres
and Redis are **managed AWS services** (not containers).

---

## 0. Prerequisites

- An AWS account and a region (examples use `us-east-1`).
- A registered domain you can point at the server (for HTTPS).
- The `FALLBACK_AI_API_KEY` that was committed in `.env.example` **rotated/revoked**
  in the Groq console before going live.
- Local: the `aws` CLI (optional) and SSH.

Everything below lives in the `dealscope/` directory of the repo.

---

## 1. Networking & security groups

Create three security groups in the VPC you'll use (default VPC is fine to start):

| SG | Attached to | Inbound rules |
|----|-------------|---------------|
| `dealscope-web-sg` | EC2 | 22/tcp from **your IP only**; 80/tcp and 443/tcp from `0.0.0.0/0` |
| `dealscope-rds-sg` | RDS | 5432/tcp from `dealscope-web-sg` (source = the SG, not an IP) |
| `dealscope-redis-sg` | ElastiCache | 6379/tcp from `dealscope-web-sg` |

Keeping RDS/Redis reachable **only** from the web SG (never `0.0.0.0/0`) is the
single most important security step.

---

## 2. Provision RDS PostgreSQL

Console → RDS → Create database:

- Engine: **PostgreSQL 16**
- Template: Production (or Dev/Test to save cost)
- Instance: `db.t4g.micro` to start
- Storage: 20 GB gp3, enable storage autoscaling
- Credentials: master user `dealscope`, set a strong password
- Connectivity: same VPC as EC2, **Public access = No**, attach `dealscope-rds-sg`
- Additional config: initial database name `dealscope`
- Enable automated backups (7+ days) and deletion protection

When it's up, note the **endpoint** and build the `DATABASE_URL` (see the env file).
RDS requires TLS, so keep `?sslmode=require` and `DB_SSL_REQUIRE=True`.

---

## 3. Provision ElastiCache Redis

Console → ElastiCache → Redis OSS → Create:

- Cluster mode: disabled
- Node: `cache.t4g.micro`
- Subnet group: same VPC/subnets as EC2
- Security group: `dealscope-redis-sg`
- Note the **primary endpoint** → use it in `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND`

If you enable in-transit encryption, use `rediss://` (two s) in those URLs.

---

## 4. Launch the EC2 instance

- AMI: **Ubuntu Server 24.04 LTS** (or Amazon Linux 2023)
- Type: `t3.small` minimum (celery + gunicorn + nginx); `t3.medium` recommended
- Storage: 30 GB gp3
- Security group: `dealscope-web-sg`
- Key pair: create/download for SSH
- Allocate and associate an **Elastic IP** so the address is stable, then point
  your domain's A record at it.

SSH in:

```bash
ssh -i your-key.pem ubuntu@<elastic-ip>
```

---

## 5. Install Docker on the instance

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker ubuntu && newgrp docker
docker --version && docker compose version
```

---

## 6. Get the code and configure

```bash
git clone <your-repo-url> dealscope-ai
cd dealscope-ai/dealscope

cp .env.production.example .env
nano .env      # fill in RDS, ElastiCache, domain, secret key, AI keys
```

Generate a secret key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

---

## 7. TLS certificates

**Option A — Let's Encrypt (recommended).** Temporarily open port 80 and use
certbot in standalone mode, then copy the certs where nginx expects them:

```bash
sudo apt-get install -y certbot
sudo certbot certonly --standalone -d dealscope.example.com -d www.dealscope.example.com

sudo mkdir -p nginx/certs
sudo cp /etc/letsencrypt/live/dealscope.example.com/fullchain.pem nginx/certs/fullchain.pem
sudo cp /etc/letsencrypt/live/dealscope.example.com/privkey.pem   nginx/certs/privkey.pem
sudo chown $USER:$USER nginx/certs/*.pem
```

Add a renewal hook (certs expire every 90 days) — e.g. a cron/systemd timer that
re-copies the files and runs `docker compose -f docker-compose.prod.yml restart nginx`.

**Option B — front the instance with an AWS ALB + ACM certificate** instead of
nginx TLS. If you do that, terminate TLS at the ALB, forward to port 80/8000, and
you can drop the 443 server block. The `X-Forwarded-Proto` handling in
`config/settings/prod.py` already supports this.

**Bootstrap without a domain (testing only):** generate a self-signed cert into
`nginx/certs/` and set `DJANGO_SECURE_SSL_REDIRECT=False` until real certs exist.

---

## 8. Launch the stack

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

The `web` container automatically runs `migrate` and `collectstatic` on start
(via `RUN_BOOTSTRAP=1`). Watch it come up:

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f web
```

Create an admin user:

```bash
docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
```

Verify:

```bash
curl -k https://localhost/healthz     # {"status": "ok"}
```

Then browse to `https://dealscope.example.com`.

---

## 9. Day-2 operations

**Deploy an update:**
```bash
git pull
docker compose -f docker-compose.prod.yml up -d --build
```

**Logs:**
```bash
docker compose -f docker-compose.prod.yml logs -f web celery celery-beat nginx
```

**Restart one service:**
```bash
docker compose -f docker-compose.prod.yml restart celery
```

**Django shell / management commands:**
```bash
docker compose -f docker-compose.prod.yml exec web python manage.py <command>
```

**Backups:** RDS automated backups cover the database. For an ad-hoc dump:
```bash
docker compose -f docker-compose.prod.yml exec web \
  pg_dump "$DATABASE_URL" > backup_$(date +%F).sql   # if pg client installed
```

---

## 10. Pre-launch security checklist

- [ ] Groq `FALLBACK_AI_API_KEY` from `.env.example` **rotated** (it's in git history).
- [ ] `DJANGO_SECRET_KEY` is a fresh 64-char random value (app refuses to boot on `change-me`).
- [ ] `FIELD_ENCRYPTION_KEYS` set (Fernet key(s), same value for web and Celery workers; app refuses to boot without it) and `CACHE_URL` points at Redis db 2.
- [ ] `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` set to your real domain.
- [ ] RDS and ElastiCache have **Public access = No** and only allow the web SG.
- [ ] SSH (port 22) restricted to your IP.
- [ ] HTTPS working; `DJANGO_SECURE_SSL_REDIRECT=True`.
- [ ] `.env` present on server only, never committed.
- [ ] `django-admin check --deploy` run clean:
      `docker compose -f docker-compose.prod.yml exec web python manage.py check --deploy`
```
