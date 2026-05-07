# Quayt — Yuk Testi (Faz 15.1)

k6 ile sistemin performansini olcer. 3 senaryo:

| Senaryo | Sure | VU | Amac |
|---|---|---|---|
| `smoke.js` | 30 sn | 5 | Sanity check — sistem ayakta mi? |
| `dashboard.js` | 2 dk | 50 | Wallboard polling — cache hit_rate ve KPI latency |
| `stress.js` | 7 dk | 10 → 500 | Kirilma noktasi — kaca kadar dayanir? |

## Hedef SLO'lar (production)

- `http_req_duration` p(95) < 800ms (dashboard)
- `http_req_duration` p(99) < 1500ms
- `http_req_failed` rate < 1%
- `cache.hit_rate` > 0.8 (1 dakika sonrasi)

## Kullanim

```bash
# k6 kurulumu
# Linux:  sudo apt install k6
# Mac:    brew install k6
# Docker: docker run -i --rm grafana/k6 run - < smoke.js

# Lokal calisan app'e karsi smoke
./bench.sh smoke

# Staging'e karsi dashboard
./bench.sh dashboard https://staging.tos.quayt.io

# Stress test (DIKKAT: production'a yapma — staging'de yap)
./bench.sh stress https://staging.tos.quayt.io --user admin --pass <staging-pass>
```

## CI'de calistirma

`smoke` senaryosu CI'ye eklenebilir (sadece lokal docker compose'a karsi).
`dashboard` ve `stress` manuel — staging environment'a karsi calistirilir.

## Yorumlama

- **errors > %2**: backend dayanamiyor, log'a bak (Sentry, app logs)
- **p(95) > hedef**: cache hit dusuk olabilir (`/health/cache` kontrol),
  veya DB index eksik olabilir (`scripts/db_index_audit.py` kontrol)
- **stress 200+ VU'da kirilma**: tek-worker limit. Multi-worker (gunicorn -w 4)
  veya horizontal scale (Faz 22.9 — Redis pub/sub) gerekiyor

## Sonuc raporu

k6 default olarak terminale yazar. JSON cikti istersen:
```bash
k6 run --out json=results.json scripts/load_test/dashboard.js
```

Grafana ile gorsellestirmek icin (opsiyonel):
```bash
k6 run --out influxdb=http://localhost:8086/k6 dashboard.js
```
