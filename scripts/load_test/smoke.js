// Quayt — k6 Smoke Load Test (Faz 15.1)
//
// Hizli sanity check: 5 VU, 30 saniye. Production'i strese sokmaz, sadece
// "calisiyor mu, makul tepki veriyor mu" sorusunu cevaplar.
//
// Kullanim:
//   k6 run scripts/load_test/smoke.js
//   k6 run -e BASE_URL=https://staging.tos.quayt.io scripts/load_test/smoke.js
//
// Hedefler (SLO):
//   - p(95) < 500ms
//   - http_req_failed < 1%

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate } from 'k6/metrics';

const errorRate = new Rate('errors');

export const options = {
    vus: 5,
    duration: '30s',
    thresholds: {
        'http_req_duration': ['p(95)<500', 'p(99)<1000'],
        'http_req_failed': ['rate<0.01'],
        'errors': ['rate<0.01'],
    },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';

export default function () {
    // 1. Health check (public, cheap)
    let r = http.get(`${BASE_URL}/health`);
    check(r, { 'health 200': (r) => r.status === 200 });
    errorRate.add(r.status !== 200);

    // 2. Login page (public)
    r = http.get(`${BASE_URL}/login`);
    check(r, { 'login page 200': (r) => r.status === 200 });
    errorRate.add(r.status !== 200);

    // 3. Cache health
    r = http.get(`${BASE_URL}/health/cache`);
    check(r, {
        'cache stats 200': (r) => r.status === 200,
        'cache has backend': (r) => r.json('backend') !== undefined,
    });

    // 4. Backup health
    r = http.get(`${BASE_URL}/health/backup`);
    check(r, { 'backup stats 200': (r) => r.status === 200 });

    sleep(1);
}
