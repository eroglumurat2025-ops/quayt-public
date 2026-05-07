// Quayt — k6 Stress Test (Faz 15.1)
//
// Sistem ne zaman kirilir? Yuku kademeli artirip noktayi bulur.
//
// Senaryo: 10 -> 100 -> 200 -> 500 VU. Her birinde 1 dakika.
// Production-LIKE staging ortaminda calistirilmasi onerilir
// (production'i sokmaktan kacin, kullanici tepkimesini bozar).
//
// Kullanim:
//   k6 run -e BASE_URL=https://staging.tos.quayt.io scripts/load_test/stress.js
//
// Hedefler:
//   - 100 VU'da p(95) < 1s
//   - 200 VU'da p(95) < 2s
//   - 500 VU'da kirilma kabul (kac VU'ya kadar dayaniyor goruyoruz)

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate } from 'k6/metrics';

const errors = new Rate('errors');

export const options = {
    stages: [
        { duration: '30s', target: 10 },   // ramp-up
        { duration: '1m', target: 10 },
        { duration: '30s', target: 100 },
        { duration: '1m', target: 100 },
        { duration: '30s', target: 200 },
        { duration: '1m', target: 200 },
        { duration: '30s', target: 500 },
        { duration: '2m', target: 500 },   // kritik nokta
        { duration: '1m', target: 0 },     // ramp-down
    ],
    thresholds: {
        'http_req_duration': ['p(95)<2000'],
        'http_req_failed': ['rate<0.05'],
    },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const USERNAME = __ENV.K6_USER || 'admin';
const PASSWORD = __ENV.K6_PASS || 'admin';

export function setup() {
    const r = http.post(
        `${BASE_URL}/auth/login`,
        JSON.stringify({ kullanici_adi: USERNAME, parola: PASSWORD }),
        { headers: { 'Content-Type': 'application/json' } },
    );
    if (r.status !== 200) {
        throw new Error(`Setup login failed: ${r.status}`);
    }
    return { cookies: r.cookies };
}

export default function (data) {
    const params = { cookies: data.cookies };

    // Ana akis — tipik kullanici davranisi
    group('common_paths', () => {
        const paths = [
            '/health',
            '/health/cache',
            '/api/dashboard/kpis',
            '/api/dashboard/active-vessels',
            '/api/dashboard/incoming-vessels',
        ];
        const path = paths[Math.floor(Math.random() * paths.length)];
        const r = http.get(`${BASE_URL}${path}`, params);
        check(r, { 'status ok': (r) => r.status < 500 });
        errors.add(r.status >= 500);
    });

    sleep(Math.random() * 2 + 1);  // 1-3 saniye dusunme suresi
}
