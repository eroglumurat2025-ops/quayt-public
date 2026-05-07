// Quayt — k6 Dashboard/Wallboard Yuk Testi (Faz 15.1)
//
// Senaryoyu simule eder: 50 wallboard ekrani 5sn'de bir KPI poll yapiyor.
// Cache (Faz 15.3) ile DB yuku ~%5 olmali (KPI 15s ttl).
//
// Kullanim:
//   k6 run scripts/load_test/dashboard.js
//   k6 run -e BASE_URL=https://staging.tos.quayt.io scripts/load_test/dashboard.js
//
// Onkosul: kullanici giris yapmis olmali. K6_TOKEN env'i veya KOL credentials.
//
// Hedefler:
//   - p(95) < 800ms
//   - cache hit_rate > 0.8 (15s sonrasi)

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const dashErrors = new Rate('dashboard_errors');
const dashLatency = new Trend('dashboard_latency_ms');

export const options = {
    scenarios: {
        wallboard_polling: {
            executor: 'constant-vus',
            vus: 50,
            duration: '2m',
        },
    },
    thresholds: {
        'http_req_duration{group:::wallboard}': ['p(95)<800', 'p(99)<1500'],
        'http_req_failed': ['rate<0.02'],
        'dashboard_errors': ['rate<0.01'],
    },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const USERNAME = __ENV.K6_USER || 'admin';
const PASSWORD = __ENV.K6_PASS || 'admin';

let cookies = null;

function login() {
    const r = http.post(
        `${BASE_URL}/auth/login`,
        JSON.stringify({ kullanici_adi: USERNAME, parola: PASSWORD }),
        { headers: { 'Content-Type': 'application/json' } },
    );
    if (r.status !== 200) {
        console.error(`Login fail: ${r.status} ${r.body}`);
        return null;
    }
    return r.cookies;
}

export function setup() {
    const c = login();
    if (!c) {
        throw new Error('Setup login failed — check K6_USER/K6_PASS env');
    }
    return { cookies: c };
}

export default function (data) {
    const params = {
        cookies: data.cookies,
        tags: { group: 'wallboard' },
    };

    group('wallboard', () => {
        const r1 = http.get(`${BASE_URL}/api/dashboard/kpis`, params);
        check(r1, {
            'kpis 200': (r) => r.status === 200,
            'kpis has finans': (r) => {
                try { return r.json('finans') !== undefined; } catch { return false; }
            },
        });
        dashErrors.add(r1.status !== 200);
        dashLatency.add(r1.timings.duration);

        const r2 = http.get(`${BASE_URL}/api/dashboard/active-vessels`, params);
        check(r2, { 'active-vessels 200': (r) => r.status === 200 });

        const r3 = http.get(`${BASE_URL}/api/dashboard/timeline?limit=12`, params);
        check(r3, { 'timeline 200': (r) => r.status === 200 });
    });

    sleep(5);  // wallboard polling: her 5 saniyede bir
}

export function teardown(data) {
    // Cache hit rate raporu
    const r = http.get(`${BASE_URL}/health/cache`);
    if (r.status === 200) {
        console.log('Cache stats:', r.body);
    }
}
