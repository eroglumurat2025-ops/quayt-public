# Quayt Production Runbook

> Operasyon ekibi için: deployment, backup, restore, incident response.

## 🚀 Deployment

### Otomatik (GitHub Actions)
`main` branch'e push → CI test geçer → SSH ile production'a auto-deploy.

**Secrets**: Repository Settings → Secrets:
- `SSH_HOST=206.81.27.66`
- `SSH_USER=root`
- `SSH_KEY=<private SSH key>`

### Manuel
```bash
ssh root@206.81.27.66
cd /opt/quayt
git pull origin main
docker compose build app
docker compose up -d app
docker compose logs app --tail=30
```

### Schema değişikliği (Alembic)
```bash
# Lokal: yeni migration üret
alembic revision --autogenerate -m "add foo column"

# Lokal test
alembic upgrade head

# Commit + push → CI deploy
git add alembic/versions/xxx.py && git commit -m "..." && git push

# Production'da migration uygula
ssh root@206.81.27.66 "cd /opt/quayt && docker compose exec app python -m app.cli alembic_upgrade"
```

---

## 💾 Backup

### Lokasyon
- **Lokal**: `/opt/quayt/backups/quayt_YYYYMMDD_HHMMSS.sql.gz` (son 7 gün)
- **Uzak**: S3 (`s3://${S3_BUCKET}/quayt/`) veya B2 (`b2:${B2_BUCKET}/quayt/`)

### Otomatik backup (cron)
```bash
# /etc/cron.d/quayt-backup içeriği:
0 3 * * * root /opt/quayt/scripts/backup.sh >> /var/log/quayt-backup.log 2>&1
```

Her gece 03:00 UTC backup alır. Output: `/var/log/quayt-backup.log`.

### Manuel backup
```bash
ssh root@206.81.27.66
/opt/quayt/scripts/backup.sh
```

### Backup health check
```bash
ls -lh /opt/quayt/backups/
# En son backup ne zaman? Boyutu makul mü? (boş veriden büyük)
tail -50 /var/log/quayt-backup.log
```

### S3/B2 yapılandırma (opsiyonel ama önerilen)
```bash
# .env'e ekle:
S3_BUCKET=quayt-backups-prod
# AWS CLI yapılandır:
aws configure set aws_access_key_id ...
aws configure set aws_secret_access_key ...
aws configure set region eu-central-1  # Frankfurt — Avrupa-Afrika hub
```

---

## 🔥 Disaster Recovery

### Senaryo 1: DB bozuldu / silindi
```bash
ssh root@206.81.27.66

# 1. App'i durdur
cd /opt/quayt
docker compose stop app

# 2. En son backup'ı bul
ls -lt /opt/quayt/backups/

# 3. Restore et
/opt/quayt/scripts/restore.sh /opt/quayt/backups/quayt_20260429_030000.sql.gz
# 'YES' yazarak onayla

# 4. Smoke test
curl https://tos.quayt.io/health
```

**Tahmini downtime**: 5-15 dakika (DB boyutuna bağlı).

### Senaryo 2: Sunucu tamamen kayboldu
```bash
# Yeni sunucuda:
git clone https://github.com/eroglumurat2025-ops/quayt /opt/quayt
cd /opt/quayt

# .env'i hazırla (eski sunucudan kopyala veya yeniden kur)
cp .env.example .env
nano .env  # DATABASE_URL, JWT_SECRET, SENTRY_DSN, vs

# B2/S3'ten en son backup'ı çek
rclone copy b2:quayt-backups/quayt/ /opt/quayt/backups/ --max-age 7d

# Compose başlat
docker compose up -d postgres
sleep 10

# Restore
/opt/quayt/scripts/restore.sh /opt/quayt/backups/quayt_LAST.sql.gz

# App + Caddy başlat
docker compose up -d
```

**Tahmini RTO** (Recovery Time Objective): 30-60 dakika.
**RPO** (Recovery Point Objective): max 24 saat (gece backup) — daha sıkı isterseniz cron'u 4 saatte bir yap.

### Senaryo 3: Production'da kritik bug
```bash
# Önceki deploy'a geri dön
ssh root@206.81.27.66
cd /opt/quayt
git log --oneline -5  # son commitler
git checkout <safe-commit-sha>
docker compose build app
docker compose up -d app

# Eğer schema değiştiyse Alembic downgrade gerekebilir
docker compose exec app alembic downgrade -1
```

---

## 📊 Sentry / Monitoring

### Sentry'i etkinleştirme
```bash
ssh root@206.81.27.66
nano /opt/quayt/.env
# Ekle:
# SENTRY_DSN=https://abc@oXXX.ingest.sentry.io/XXX
# SENTRY_ENVIRONMENT=production

docker compose restart app
```

Hatalar Sentry dashboard'a düşer: https://sentry.io/organizations/quayt/issues/

### Healthcheck
```bash
# Container health
docker compose ps

# /health endpoint
curl https://tos.quayt.io/health

# DB bağlantı
docker exec quayt_postgres psql -U quayt_user -d quayt -c "SELECT count(*) FROM users;"
```

---

## 🐛 Incident Response

### "Kullanıcılar giriş yapamıyor"
1. `docker compose logs app --tail=50` — error stack trace?
2. Sentry'de yeni issue var mı?
3. DB ulaşılabilir mi? `docker exec quayt_postgres psql -U quayt_user -d quayt -c "SELECT 1"`
4. Token version mismatch mi? Test: yeni kullanıcı oluştur, login dene
5. Rate limit mi? `docker compose logs app | grep "429"`

### "Yard sayfası yavaş"
1. `docker compose exec app python -c "from app.database import engine; from sqlalchemy import text; ..."`
2. PG slow query log: `docker exec quayt_postgres psql -U postgres -c "SELECT query, calls, mean_exec_time FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 10"`
3. N+1 sorgu var mı? Container.bl join'leri kontrol et.
4. Index var mı? `\di yard_slots*`

### "Tahsilat çift gelmiş"
1. EventLog'a bak: `docker exec quayt_postgres psql -U quayt_user -d quayt -c "SELECT * FROM event_logs WHERE tip='vezne.payment_collected' AND zaman > now() - interval '1 hour'"`
2. Payment tablosu unique constraint var mı? Yok ise eklenecek (advisory lock + idempotency key).
3. Frontend "Submit" double-click'i? UI debounce ekle.

---

## 📅 Bakım Pencereleri

### Önerilen
- **Cuma 22:00 UTC**: schema migration deploy (düşük trafik)
- **Pazar 03:00 UTC**: full backup + DR drill (ayda bir)
- **Yılda 1 kez**: complete recovery exercise (tüm sunucuyu sıfırdan kur)

### Saat dilimi notları
- Türkiye: UTC+3
- Kenya/Mauritius: UTC+3
- Fas: UTC+1
- Nijerya: UTC+1
- G. Afrika: UTC+2
- Production'da timezone = UTC, tenant settings ile lokalize.

---

## 🔐 Secrets

`.env` dosyasında **commit etmediğin** kritik değerler:
- `DATABASE_URL` — DB password
- `JWT_SECRET` / `SECRET_KEY` — token imzalama
- `ANTHROPIC_API_KEY` — LLM Co-Pilot
- `AIS_API_KEY` — AIS provider
- `SENTRY_DSN` — observability
- `S3_ACCESS_KEY` / `S3_SECRET_KEY` — backup storage
- `SMTP_PASSWORD` / `SENDGRID_API_KEY` — email

**Rotation**: 6 ayda bir tüm secret'ları rotate et. JWT_SECRET değişirse tüm kullanıcılar relogin olmalı.

---

## 📞 Eskalasyon

| Seviye | Kim | Ne zaman |
|---|---|---|
| L1 | Operasyon | Yeniden başlatma yeter mi? |
| L2 | Backend dev | Bug, log analizi |
| L3 | DBA / SRE | DB corruption, sunucu kayıp |
| L4 | Founder | Müşteri impact'i high, basın/iletişim |
