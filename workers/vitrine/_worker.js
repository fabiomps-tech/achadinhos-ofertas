/**
 * Links curtos dos posts: /o/<nº do achadinho>/<tg|wa|fb|cond>
 * Anota o clique no painel e manda direto para a loja (302). Só roda em /o/* (ver _routes.json);
 * o resto da vitrine continua sendo arquivo estático.
 */
const PAINEL = "https://painel-achadinhos.pages.dev/track";
const CANAIS = { tg: "post-telegram", wa: "post-whatsapp", fb: "post-facebook", cond: "post-condominio" };
const LOJAS = /(^|\.)(mercadolivre\.com\.br|magazinevoce\.com\.br|shopee\.com\.br|netshoes\.com\.br)$/;

/** Destino de reserva (?u=) para ofertas que ainda não entraram na vitrine: só lojas parceiras. */
function reserva(u) {
  try {
    const d = new URL(u);
    if (d.protocol !== "https:") return null;
    if (LOJAS.test(d.hostname)) return d.href;
    if (d.hostname === "click.linksynergy.com" && LOJAS.test(new URL(d.searchParams.get("murl")).hostname)) return d.href;
  } catch {}
  return null;
}

const NOMES = [["mercadolivre", "Mercado Livre"], ["magazinevoce", "Magazine Luiza"], ["shopee", "Shopee"], ["netshoes", "Netshoes"]];
const loja = (u) => NOMES.find(([k]) => u.includes(k))?.[1] || "Outras";

const ir = (para, achou) =>
  new Response(null, { status: 302, headers: { Location: para, "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Oferta": achou ? "sim" : "nao" } });

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const m = url.pathname.match(/^\/o\/(\d{1,6})\/(tg|wa|fb|cond)\/?$/);
    if (!m) return url.pathname.startsWith("/o/") ? ir("/", false) : env.ASSETS.fetch(req);
    const [, num, canal] = m;
    let o = null;
    try {
      const r = await env.ASSETS.fetch(new URL("/o.json", url));
      o = (await r.json())[num] || null;
    } catch (e) { console.error(e); }
    const extra = reserva(url.searchParams.get("u"));
    const destino = o?.[canal === "cond" ? "wa" : canal] || extra; // condomínio usa a etiqueta do WhatsApp
    if (!destino) return ir("/", false);

    const conta = req.method === "GET" && !/(^|;\s*)nao_contar=1/.test(req.headers.get("Cookie") || "");
    // Pré-carregamento (o app abre o link antes do toque): vai para o painel marcado, em vez de sumir.
    const pre = /prefetch|preview|prerender/i.test(["Sec-Purpose", "Purpose", "X-Purpose", "X-Moz"].map((h) => req.headers.get(h) || "").join(" "));
    if (conta) {
      ctx.waitUntil(fetch(PAINEL, {
        method: "POST",
        headers: { Origin: "https://vitrineachadinhos.pages.dev", "Content-Type": "text/plain", "User-Agent": req.headers.get("User-Agent") || "" },
        body: JSON.stringify({ slug: o?.slug || `achadinho-${num}`, deal_id: o?.id || "", title: o?.titulo || `Achadinho nº ${num}`, store: o?.loja || loja(destino),
          category: o?.cat || "", price: o?.preco || 0, location: "post", origem: CANAIS[canal],
          // Só operadora, país e idioma informado: servem para separar robô de gente no painel. O IP não é gravado.
          rede: req.cf?.asOrganization || "", pais: req.cf?.country || "", idioma: req.headers.has("Accept-Language"), pre }),
      }).catch((e) => console.error(e)));
    }
    return ir(destino, true);
  },
};
