/**
 * Cloudflare Worker gratuito para contar cliques por produto na vitrine Achadinhos.
 *
 * Rotas:
 *   POST /track  -> registra clique em oferta (recebe JSON via navigator.sendBeacon)
 *   GET  /stats  -> retorna agregados em JSON (protegido por Bearer CLICK_TRACKER_TOKEN se definido)
 *
 * Binding KV necessário: CLICKS_KV
 */

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
    },
  });
}

function todayBrt() {
  const now = new Date(Date.now() - 3 * 60 * 60 * 1000);
  return now.toISOString().slice(0, 10);
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "POST" && path === "/track") {
      try {
        const raw = await request.text();
        const data = JSON.parse(raw || "{}");
        const slug = String(data.slug || data.deal_id || "").trim().slice(0, 120);
        if (!slug) {
          return jsonResponse({ ok: false, error: "missing_slug" }, 400);
        }

        const day = todayBrt();
        const key = `offer:${slug}`;
        const prev = (await env.CLICKS_KV.get(key, { type: "json" })) || {
          slug,
          deal_id: String(data.deal_id || slug).slice(0, 120),
          title: String(data.title || slug).slice(0, 160),
          store: String(data.store || "Outras").slice(0, 60),
          category: String(data.category || "Ofertas em Destaque").slice(0, 80),
          price: Number(data.price || 0),
          clicks: 0,
          by_day: {},
          last_click_at: "",
        };

        prev.clicks = Number(prev.clicks || 0) + 1;
        prev.by_day = prev.by_day || {};
        prev.by_day[day] = Number(prev.by_day[day] || 0) + 1;
        if (data.title) prev.title = String(data.title).slice(0, 160);
        if (data.store) prev.store = String(data.store).slice(0, 60);
        if (data.category) prev.category = String(data.category).slice(0, 80);
        if (Number(data.price || 0) > 0) prev.price = Number(data.price);
        prev.last_click_at = new Date().toISOString();

        await env.CLICKS_KV.put(key, JSON.stringify(prev));
        return jsonResponse({ ok: true, slug, clicks: prev.clicks }, 200);
      } catch (err) {
        return jsonResponse({ ok: false, error: "invalid_payload" }, 400);
      }
    }

    if (request.method === "GET" && path === "/stats") {
      const expectedToken = String(env.CLICK_TRACKER_TOKEN || "").trim();
      if (expectedToken) {
        const auth = request.headers.get("Authorization") || "";
        if (auth !== `Bearer ${expectedToken}`) {
          return jsonResponse({ ok: false, error: "unauthorized" }, 401);
        }
      }

      const offers = [];
      let cursor = undefined;
      do {
        const listed = await env.CLICKS_KV.list({ prefix: "offer:", cursor, limit: 1000 });
        for (const k of listed.keys) {
          const item = await env.CLICKS_KV.get(k.name, { type: "json" });
          if (item) offers.push(item);
        }
        cursor = listed.list_complete ? undefined : listed.cursor;
      } while (cursor);

      offers.sort((a, b) => Number(b.clicks || 0) - Number(a.clicks || 0));
      const totalClicks = offers.reduce((acc, o) => acc + Number(o.clicks || 0), 0);

      return jsonResponse({
        ok: true,
        updated_at: new Date().toISOString(),
        total_clicks: totalClicks,
        offers,
      });
    }

    return jsonResponse({ ok: true, service: "achadinhos-click-tracker" });
  },
};
