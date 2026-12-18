// k6: профіль «мало записів, багато читань».
// Одна ітерація віртуального користувача = 1 запис (POST /posts) + 9 читань.
// Запуск: k6 run -e BASE_URL=https://<app> -e VUS=40 loadtest/script.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const VUS = parseInt(__ENV.VUS || '40');
const cacheHits = new Counter('cache_hits');
const cacheMisses = new Counter('cache_misses');

export const options = {
  scenarios: {
    read_heavy: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: __ENV.RAMP_UP || '2m30s', target: VUS }, // наростання
        { duration: __ENV.HOLD || '5m', target: VUS },       // стале навантаження
        { duration: __ENV.RAMP_DOWN || '2m', target: 0 },    // спад
      ],
      gracefulRampDown: '30s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

const json = { headers: { 'Content-Type': 'application/json' } };

// setup: кожен прогін створює 20 авторів і отримує для них JWT
export function setup() {
  const authors = [];
  for (let i = 0; i < 20; i++) {
    const email = `loadtest-${i}@example.com`;
    const u = http.post(`${BASE_URL}/users`, JSON.stringify({ name: `Load Tester ${i}`, email }), json).json();
    const t = http.post(`${BASE_URL}/auth/token`, JSON.stringify({ email }), json).json();
    authors.push({ id: u.id, token: t.access_token });
  }
  return { authors };
}

function trackCache(res) {
  const c = res.headers['X-Cache'];
  if (c === 'HIT') cacheHits.add(1);
  else if (c === 'MISS') cacheMisses.add(1);
}

export default function (data) {
  const author = data.authors[(__VU - 1) % data.authors.length];
  const auth = { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${author.token}` } };

  // 1 запис
  const created = http.post(`${BASE_URL}/posts`,
    JSON.stringify({ title: `post from VU ${__VU} iter ${__ITER}`, body: 'k6 load test' }), auth);
  check(created, { 'post created': (r) => r.status === 201 });
  const newId = created.status === 201 ? created.json('id') : 1;

  // 9 читань
  for (let i = 0; i < 4; i++) {
    const list = http.get(`${BASE_URL}/posts`, { tags: { name: 'GET /posts' } });
    check(list, { 'list ok': (r) => r.status === 200 });
    trackCache(list);
    sleep(0.2);
  }
  const own = http.get(`${BASE_URL}/posts/${newId}`, { tags: { name: 'GET /posts/{id}' } });
  check(own, { 'own post ok': (r) => r.status === 200 });
  for (let i = 0; i < 2; i++) {
    const rnd = Math.max(1, newId - Math.floor(Math.random() * 50));
    http.get(`${BASE_URL}/posts/${rnd}`, { tags: { name: 'GET /posts/{id}' } });
  }
  for (let i = 0; i < 2; i++) {
    const a = http.get(`${BASE_URL}/users/${author.id}`, { tags: { name: 'GET /users/{id}' } });
    check(a, { 'author ok': (r) => r.status === 200 });
  }
  sleep(1);
}
