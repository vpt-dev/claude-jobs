/* The listings as the 30-minute refresh last built them.
 *
 *   GET /fresh/data.js   the newest data.js from the site-data branch (.github/workflows/fast-refresh.yml)
 *
 * The page asks for this first and falls back to the data.js published with the site. Serving the fresh copy from
 * here, instead of committing it to main, means a refresh needs no site deploy: Cloudflare's free plan allows 500
 * deploys a month and a refresh every 30 minutes would be about 1,440. The copy is kept at the edge for five minutes.
 * If GitHub cannot be reached, the copy published with the site is sent instead, so the page never comes up empty.
 */
const SOURCE = 'https://raw.githubusercontent.com/vpt-dev/claude-jobs/site-data/data.js';
const TYPE = 'application/javascript; charset=utf-8';
const bare = t => String(t || '').replace(/^W\//, '');

export async function onRequest({request, env, params, waitUntil}) {
  const name = [].concat(params.path || []).join('/');
  if (name !== 'data.js') return new Response('Not found', {status: 404});
  if (request.method !== 'GET' && request.method !== 'HEAD') return new Response('Method not allowed', {status: 405});
  const key = new Request(new URL('/fresh/data.js', request.url).toString());
  const cache = typeof caches !== 'undefined' && caches.default;
  let res = cache ? await cache.match(key) : null;
  if (!res) {
    try {
      const up = await fetch(SOURCE, {headers: {'User-Agent': 'claude-jobs-site'}});
      if (up.ok) {
        const headers = {'Content-Type': TYPE, 'Cache-Control': 'public, max-age=300', 'X-Listings': 'fresh'};
        if (up.headers.get('ETag')) headers.ETag = up.headers.get('ETag');
        res = new Response(up.body, {headers});
        if (cache) waitUntil(cache.put(key, res.clone()));
      }
    } catch (e) { res = null; }
  }
  if (!res) { // GitHub could not be reached: the copy from the last site deploy
    const own = await env.ASSETS.fetch(new Request(new URL('/data.js', request.url).toString()));
    return new Response(own.body, {status: own.status, headers: {'Content-Type': TYPE, 'Cache-Control': 'no-cache', 'X-Listings': 'deploy'}});
  }
  const tag = res.headers.get('ETag'), asked = request.headers.get('If-None-Match');
  if (tag && asked && bare(asked) === bare(tag)) return new Response(null, {status: 304, headers: {ETag: tag, 'Cache-Control': 'public, max-age=300', 'X-Listings': 'fresh'}});
  return res;
}
