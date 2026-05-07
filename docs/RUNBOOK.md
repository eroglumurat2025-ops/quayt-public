# Quayt Production Runbook

> Operasyon ekibi için: deployment, backup, restore, incident response.

## 🚀 Deployment — Kontrollü Deploy (Faz 16)

### Yeni akış (admin onayı gerektirir)
```
push -> CI test -> CI stage (sadece git fetch + UPDATE_PENDING.json yazar)
                -> Admin sisteme login -> 🔄 Güncelleme var bildirimi
                -> /admin/system-update sayfasında onay
                -> Apply (15-45 sn bakım)
                -> Sistem yeni sürümle açılır
```

**Avantaj:** Kullanıcılar üzerine düşünülmüş kısa duruş yaşar (15-45 sn), beklenmedik kesinti yok.

**Secrets** (CI için):
- `SSH_HOST=206.81.27.66`
- `SSH_USER=root`
- `SSH_KEY=<private SSH key>`

### Stage (CI tetikler — manuel de yapılabilir)
```bash
ssh root@206.81.27.66
/opt/quayt/scripts/stage-update.sh
# Bu sadece git fetch + UPDATE_PENDING.json oluşturur, sistem normal çalışır.
```

### Apply (admin onayıyla, kısa bakım)
1. Admin login → header'da 🔄 "Güncelleme var" badge
2. `/admin/system-update` sayfasında detay (commit msg, dosya, migration var mı, tahmini süre)
3. **"Şimdi uygula"** butonu
4. Bakım modu otomatik açılır → docker compose up -d → migration → bakım kapanır
5. Kullanıcılar 15-45 sn `/maintenance` sayfası görür, sonra normal devam

### Manuel apply (admin UI olmadan)
```bash
ssh root@206.81.27.66
sudo /opt/quayt/scripts/apply-update.sh
# Stdout: /var/log/quayt-apply.log
```

### Eski (acil durum) — direkt deploy
```bash
ssh root@206.81.27.66
cd /opt/quayt && git pull && docker compose up -d --build app
docker compose exec app python -m app.cli alembic_upgrade
# DİKKAT: bu yöntem kullanıcılara önceden uyarı vermeden kesinti yapar.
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

### Otomatik backup (cron) — Faz 15.4
Cron config'i repoda: `scripts/cron-quayt`. Production'a deploy:
```bash
ssh root@206.81.27.66
cd /opt/quayt && git pull
sudo /opt/quayt/scripts/install-cron.sh   # idempotent
```

Bu kurulum:
- **Daily backup** — Her gece 03:00 UTC (`/var/log/quayt-backup.log`)
- **Weekly restore drill** — Pazar 04:00 UTC (`/var/log/quayt-restore-test.log`)
- **Log rotation** — Pazartesi 02:00 UTC (>100MB log'lari truncate)

### Manuel backup / restore
```bash
ssh root@206.81.27.66
/opt/quayt/scripts/backup.sh                       # backup al
/opt/quayt/scripts/restore_test.sh                 # restore drill (production'a dokunmaz)
/opt/quayt/scripts/restore.sh /opt/.../quayt_X.sql.gz  # production restore (DIKKAT)
```

### Backup health check
```bash
# Endpoint (production):
curl https://tos.quayt.io/health/backup
# {"status": "ok", "last_success": "2026-05-08T03:00:01Z", "age_hours": 2.1,
#  "backup_count": 7, "last_restore_test": "2026-05-04T04:00:15Z ..."}

# Manuel kontrol:
ls -lh /opt/quayt/backups/
cat /opt/quayt/backups/.last_success
cat /opt/quayt/backups/.last_restore_test
tail -50 /var/log/quayt-backup.log
tail -50 /var/log/quayt-restore-test.log
```

### Backup verification (otomatik)
`backup.sh` her backup sonrasi:
1. **Gzip integrity** — CRC dogrulama (bozuk dosya silinir)
2. **SQL header** — `PostgreSQL database dump` markeri
3. **Tablo sayisi** — minimum 30 tablo (yoksa hata)

Hata durumunda exit code 2/3/4 ile cikar — cron mail veya monitoring tetiklenir.

### Restore drill (haftalik otomatik test)
`restore_test.sh`:
- En son backup'i `quayt_restore_test` adli **gecici** DB'ye restore eder
- Tablo sayisi + kritik tablo (users, tenants, vessel_calls, containers) kayit sayisi log'lar
- Production DB'ye DOKUNMAZ
- Test sonrasi gecici DB'yi siler
- `.last_restore_test` dosyasina sonuc yazilir (`/health/backup` okur)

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

## 🏎 Performans / Yük Testi (Faz 15.1)

### k6 ile yük testi
3 senaryo `scripts/load_test/`:

| Senaryo | Süre | VU | Amaç |
|---|---|---|---|
| `smoke.js` | 30 sn | 5 | Sanity — sistem ayakta mı? |
| `dashboard.js` | 2 dk | 50 | Wallboard polling — cache hit + KPI latency |
| `stress.js` | 7 dk | 10 → 500 | Kırılma noktası — kaca dayanır? |

```bash
# Lokal
./scripts/load_test/bench.sh smoke

# Staging (önerilen)
./scripts/load_test/bench.sh dashboard https://staging.tos.quayt.io
./scripts/load_test/bench.sh stress https://staging.tos.quayt.io --user admin --pass <staging-pass>
```

### Hedef SLO'lar
- p(95) < 800ms (dashboard)
- p(99) < 1500ms
- error rate < %1
- cache hit_rate > 0.8 (1 dk sonrası)

### Sonuç yorumlama
- **errors > %2**: Sentry + app log → root cause
- **p(95) > hedef**: cache hit_rate düşük olabilir, DB index audit (`scripts/db_index_audit.py`)
- **stress 200+ VU'da kırılma**: multi-worker veya horizontal scale gerekiyor (Faz 22.9)

**ÖNEMLİ:** Stress test'i production'a değil, **staging'e** yap. Production kullanıcı tepkisini bozar.

---

## 🧪 Staging Environment (Faz 15.5)

`docker-compose.staging.yml` — production'ın birebir kopyası:
- Ayrı DB: `quayt_staging` (port 5433)
- Ayrı uploads volume
- Ayrı Caddy (port 8080/8443)
- `SENTRY_ENVIRONMENT=staging` (production hatalarıyla karışmaz)
- `OPENAPI_PUBLIC=true` (Swagger açık)

### Staging kurulum (yeni sunucu / aynı sunucu farklı port)
```bash
ssh root@<staging-host>
git clone https://github.com/eroglumurat2025-ops/quayt /opt/quayt-staging
cd /opt/quayt-staging
cp .env.example .env.staging
nano .env.staging  # secrets, DOMAIN=staging.tos.quayt.io

# Caddyfile.staging düzenle (tos.quayt.io yerine staging.tos.quayt.io)

# Başlat
docker compose -f docker-compose.staging.yml up -d --build

# Migration
docker compose -f docker-compose.staging.yml exec app-staging \
    python -m app.cli alembic_upgrade

# Seed data (demo verisi)
docker compose -f docker-compose.staging.yml exec app-staging \
    python -m app.cli seed_demo
```

### Staging deploy (CI ile)
`main` branch'e push → production'a otomatik. **Staging için ayrı branch** veya manuel:
```bash
ssh root@<staging-host>
cd /opt/quayt-staging && git pull
docker compose -f docker-compose.staging.yml up -d --build
```

### Staging reset
```bash
docker compose -f docker-compose.staging.yml down -v   # data sil
docker compose -f docker-compose.staging.yml up -d --build
# migration + seed yeniden
```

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
