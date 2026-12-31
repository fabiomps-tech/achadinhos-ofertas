/**
 * Painel de cliques da vitrine (Cloudflare Pages + D1, plano gratuito).
 *   POST /track      clique em oferta ou visita à vitrine (nem IP, nem navegador são gravados; só operadora e país, para separar robô de gente)
 *   GET  /stats      total por produto, para o relatório diário (Bearer STATS_TOKEN)
 *   GET  /mais-clicados  nº dos produtos mais clicados em 7 dias, em ordem e sem quantidades (público, usado pela vitrine)
 *   POST /vendas     vendas lidas nas lojas pelo robô do PC (Bearer STATS_TOKEN)
 *   /api/*           login e números do painel (cookie de sessão)
 * A senha é transformada no navegador (PBKDF2) e nunca chega aqui em texto puro.
 */
const SITES = { "https://vitrineachadinhos.pages.dev": "vitrineachadinhos" };
const ROBO = /^WhatsApp\/|bot|crawl|spider|slurp|headless|preview|lighthouse|facebookexternalhit|python|curl/i;
/** Redes de servidor. Cloudflare, Akamai e Fastly ficam de fora: iPhones com Retransmissão Privada saem por elas. */
const SERVIDOR = /facebook|meta platforms|google|amazon|\baws\b|microsoft|digital ?ocean|\bovh|hetzner|linode|oracle|contabo|leaseweb|m247|datacamp|alibaba|tencent|vultr|constant company|choopa|bytedance|hostinger|locaweb|scaleway/i;
/** Motivo da suspeita, ou "" quando parece gente. O clique é gravado de qualquer jeito. */
const suspeita = (rede, pais, idioma) =>
  SERVIDOR.test(rede) ? "servidor" : pais && !["BR", "XX", "T1"].includes(pais) ? "exterior" : idioma === false ? "sem idioma" : "";
const REPETIDO_MS = 2000;
const DIA_MS = 86400000;
/** Nº do achadinho: queue_<hash>_<posição> (posição + 1) ou queue_<nº>. */
const numero = (id) => {
  const m = String(id || "").match(/^queue_(?:([0-9a-f]+)_)?(\d+)$/);
  return m ? Number(m[2]) + (m[1] ? 1 : 0) : null;
};
/** Data, foto e vídeo de cada nº, publicados pela vitrine. Sem eles, o painel continua funcionando. */
async function catalogo() {
  try {
    const r = await fetch("https://vitrineachadinhos.pages.dev/painel.json", { cf: { cacheTtl: 300, cacheEverything: true }, signal: AbortSignal.timeout(4000) });
    return r.ok ? await r.json() : {};
  } catch { return {}; }
}
const SESSAO_MS = 90 * DIA_MS;

const dia = (ms) => new Date(ms - 3 * 3600000).toISOString().slice(0, 10);
const txt = (v, n) => String(v ?? "").trim().slice(0, n);
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
const sha = async (s) => hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
const aleatorio = () => hex(crypto.getRandomValues(new Uint8Array(32)));
const json = (o, status = 200, h = {}) =>
  new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...h } });

async function igual(a, b) {
  const [x, y] = await Promise.all([sha(String(a)), sha(String(b))]);
  return x === y;
}

async function registrar(req, env) {
  const origem = req.headers.get("Origin") || "";
  const site = SITES[origem];
  const cors = { "Access-Control-Allow-Origin": origem || "null", Vary: "Origin" };
  if (!site) return json({ ok: false }, 403);
  if (ROBO.test(req.headers.get("User-Agent") || "")) return json({ ok: true, ignorado: true }, 200, cors);
  const bruto = await req.text();
  if (bruto.length > 4000) return json({ ok: false }, 413, cors);
  let d;
  try { d = JSON.parse(bruto); } catch { return json({ ok: false }, 400, cors); }
  if (d?.tipo === "visita") {
    const t = Date.now();
    await env.DB.prepare("INSERT INTO visitas (ts,dia,site,pagina,origem) VALUES (?,?,?,?,?)")
      .bind(t, dia(t), site, txt(d.page_path, 160) || "/", txt(d.origem, 40).toLowerCase() || "direto").run();
    return json({ ok: true }, 200, cors);
  }
  const slug = txt(d?.slug || d?.deal_id, 120);
  if (!/^[\w.:-]+$/.test(slug)) return json({ ok: false }, 400, cors);
  const agora = Date.now();
  // Link curto: a vitrine informa a rede de quem clicou. Botão da vitrine: vem direto do navegador da pessoa.
  const doPost = d.location === "post";
  const rede = txt(doPost ? d.rede : req.cf?.asOrganization, 60), pais = txt(doPost ? d.pais : req.cf?.country, 2).toUpperCase();
  const idioma = doPost ? d.idioma : req.headers.has("Accept-Language");
  const de = txt(d.origem, 40).toLowerCase() || "direto", motivo = suspeita(rede, pais, idioma) || (doPost && d.pre === true ? "pre-carregado" : "");
  await env.DB.prepare(`INSERT INTO cliques (ts,dia,site,slug,deal_id,titulo,loja,categoria,preco,local,origem,rede,pais,suspeito)
    SELECT ?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13, CASE WHEN ?14<>'' THEN ?14
      WHEN EXISTS (SELECT 1 FROM cliques WHERE slug=?4 AND origem=?11 AND ts>?15 AND suspeito<>'pre-carregado') THEN 'repetido' ELSE '' END`)
    .bind(agora, dia(agora), site, slug, txt(d.deal_id, 120), txt(d.title, 160) || slug, txt(d.store, 60) || "Outras",
      txt(d.category, 80), Number(d.price) || 0, txt(d.location, 20), de, rede, pais, motivo, agora - REPETIDO_MS)
    .run();
  return json({ ok: true }, 200, cors);
}

async function autorizado(req, env) {
  const esperado = String(env.STATS_TOKEN || "");
  return !!esperado && (await igual(req.headers.get("Authorization") || "", `Bearer ${esperado}`));
}

const DATA = /^\d{4}-\d{2}-\d{2}$/;
const num = (v) => Math.max(0, Math.min(1e6, Number(v) || 0));

async function vendas(req, env) {
  if (!(await autorizado(req, env))) return json({ ok: false }, 401);
  const c = await req.json().catch(() => null);
  if (!Array.isArray(c?.vendas) || c.vendas.length > 400) return json({ ok: false }, 400);
  const agora = Date.now();
  const lista = c.vendas.filter((v) => /^[0-9a-f]{24}$/.test(v?.id) && DATA.test(v.dia) && v.titulo);
  const cmds = lista.map((v) => env.DB.prepare(
    `INSERT INTO vendas (id,loja,dia,titulo,valor,ganho,unidades,direta,status,visto,num,oferta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
     ON CONFLICT(id) DO UPDATE SET valor=excluded.valor, ganho=excluded.ganho, status=excluded.status, visto=excluded.visto, num=COALESCE(excluded.num,num), oferta=COALESCE(NULLIF(excluded.oferta,''),oferta)`
  ).bind(v.id, txt(v.loja, 40), v.dia, txt(v.titulo, 160), num(v.valor), num(v.ganho), num(v.unidades) || 1, v.direta === 0 || v.direta === 1 ? v.direta : null, txt(v.status, 30), agora, num(v.num) || null, txt(v.oferta, 160)));
  for (const r of (Array.isArray(c.resumos) ? c.resumos : []).slice(0, 5)) {
    if (!DATA.test(r?.de) || !DATA.test(r?.ate)) continue;
    cmds.push(env.DB.prepare("INSERT OR REPLACE INTO config VALUES (?,?)").bind("resumo:" + txt(r.loja, 40), JSON.stringify({ loja: txt(r.loja, 40), de: r.de, ate: r.ate, cliques: num(r.cliques), lido: agora, etiquetas: (Array.isArray(r.etiquetas) ? r.etiquetas : []).slice(0, 20).map((e) => ({ nome: txt(e?.nome, 30), cliques: num(e?.cliques), vendas: num(e?.vendas), ganho: num(e?.ganho) })) })));
  }
  if (cmds.length) await env.DB.batch(cmds);
  return json({ ok: true, gravadas: lista.length });
}

async function stats(req, env) {
  if (!(await autorizado(req, env))) return json({ ok: false }, 401);
  const { results } = await env.DB.prepare(
    "SELECT slug, dia, COUNT(*) n, MAX(titulo) titulo, MAX(loja) loja, MAX(categoria) categoria, MAX(preco) preco, MAX(ts) ts FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia >= ? GROUP BY slug, dia"
  ).bind(dia(Date.now() - 89 * DIA_MS)).all();
  const m = new Map();
  for (const r of results) {
    const o = m.get(r.slug) || { slug: r.slug, deal_id: r.slug, title: r.titulo, store: r.loja, category: r.categoria, price: r.preco, clicks: 0, by_day: {}, last: 0 };
    o.clicks += r.n; o.by_day[r.dia] = r.n; o.last = Math.max(o.last, r.ts);
    m.set(r.slug, o);
  }
  const offers = [...m.values()].map(({ last, ...o }) => ({ ...o, last_click_at: new Date(last).toISOString() })).sort((a, b) => b.clicks - a.clicks);
  return json({ ok: true, updated_at: new Date().toISOString(), total_clicks: offers.reduce((s, o) => s + o.clicks, 0), offers });
}

/** Mesma conta do painel em "7 dias". Só a ordem é pública: quantos cliques cada produto teve fica atrás da senha. */
async function maisClicados(env) {
  const { results } = await env.DB.prepare(
    "SELECT MAX(deal_id) deal_id, COUNT(*) n, MAX(ts) ts FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia >= ? GROUP BY slug HAVING n >= 2 ORDER BY n DESC, ts DESC LIMIT 30"
  ).bind(dia(Date.now() - 6 * DIA_MS)).all();
  const nums = [...new Set(results.map((r) => numero(r.deal_id)).filter(Boolean))];
  return json({ ok: true, nums }, 200, { "Cache-Control": "public, max-age=300" });
}

const lerConfig = async (env, k) => (await env.DB.prepare("SELECT valor FROM config WHERE chave=?").bind(k).first())?.valor;

async function logado(req, env) {
  const t = (req.headers.get("Cookie") || "").match(/(?:^|;\s*)__Host-s=([0-9a-f]{64})/)?.[1];
  if (!t) return false;
  return !!(await env.DB.prepare("SELECT 1 FROM sessoes WHERE hash=? AND expira>?").bind(await sha(t), Date.now()).first());
}

async function abrirSessao(env) {
  const t = aleatorio();
  await env.DB.batch([
    env.DB.prepare("DELETE FROM sessoes WHERE expira<?").bind(Date.now()),
    env.DB.prepare("INSERT INTO sessoes VALUES (?,?)").bind(await sha(t), Date.now() + SESSAO_MS),
  ]);
  return json({ ok: true }, 200, { "Set-Cookie": `__Host-s=${t}; Path=/; Max-Age=${SESSAO_MS / 1000}; HttpOnly; Secure; SameSite=Strict` });
}

/** No máximo 8 tentativas erradas por aparelho a cada 15 minutos. */
async function bloqueado(req, env, quem) {
  const desde = Date.now() - 15 * 60000;
  await env.DB.prepare("DELETE FROM tentativas WHERE ts<?").bind(desde).run();
  return (await env.DB.prepare("SELECT COUNT(*) n FROM tentativas WHERE quem=?").bind(quem).first()).n >= 8;
}

async function api(req, env, url) {
  const rota = url.pathname.slice(5);
  if (req.method === "POST") {
    if (req.headers.get("Origin") !== url.origin) return json({ ok: false }, 403);
    const corpo = await req.json().catch(() => ({}));
    if (rota === "sair") {
      const t = (req.headers.get("Cookie") || "").match(/__Host-s=([0-9a-f]{64})/)?.[1];
      if (t) await env.DB.prepare("DELETE FROM sessoes WHERE hash=?").bind(await sha(t)).run();
      return json({ ok: true }, 200, { "Set-Cookie": "__Host-s=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict" });
    }
    if (rota !== "entrar" && rota !== "criar-senha") return json({ ok: false }, 404);
    const quem = await sha("ip:" + (req.headers.get("CF-Connecting-IP") || "?"));
    if (await bloqueado(req, env, quem)) return json({ ok: false, erro: "Muitas tentativas. Espere 15 minutos." }, 429);
    const errou = () => env.DB.prepare("INSERT INTO tentativas VALUES (?,?)").bind(quem, Date.now()).run();
    const chave = txt(corpo.chave, 64);
    if (!/^[0-9a-f]{64}$/.test(chave)) return json({ ok: false, erro: "Senha inválida." }, 400);
    if (rota === "criar-senha") {
      const codigo = await lerConfig(env, "codigo_hash");
      if (!codigo || (await sha(txt(corpo.codigo, 100))) !== codigo) { await errou(); return json({ ok: false, erro: "Este link de criação já foi usado ou não vale mais." }, 403); }
      // O código vale uma vez só: quem apagar primeiro é quem define a senha.
      const r = await env.DB.prepare("DELETE FROM config WHERE chave='codigo_hash' AND valor=?").bind(codigo).run();
      if (!r.meta.changes) return json({ ok: false, erro: "Este link já foi usado." }, 403);
      await env.DB.batch([
        env.DB.prepare("INSERT OR REPLACE INTO config VALUES ('senha_hash',?)").bind(await sha(chave)),
        env.DB.prepare("DELETE FROM sessoes"),
      ]);
      return abrirSessao(env);
    }
    const senha = await lerConfig(env, "senha_hash");
    if (!senha || (await sha(chave)) !== senha) { await errou(); return json({ ok: false, erro: "Senha incorreta." }, 401); }
    return abrirSessao(env);
  }
  if (rota !== "dados") return json({ ok: false }, 404);
  if (!(await logado(req, env))) return json({ ok: false }, 401);
  const agora = Date.now(), hoje = dia(agora);
  const dias = { 1: 1, 7: 7, 30: 30 }[url.searchParams.get("dias")] || 1;
  let de = dia(agora - (dias - 1) * DIA_MS), ate = hoje, serieDe = dia(agora - 29 * DIA_MS);
  const pDe = url.searchParams.get("de"), pAte = url.searchParams.get("ate");
  if (pDe || pAte) {
    const ms = (d) => (/^\d{4}-\d{2}-\d{2}$/.test(d || "") ? Date.parse(d + "T00:00:00Z") : NaN);
    const a = ms(pDe), b = ms(pAte);
    if (!(a <= b)) return json({ ok: false, erro: "A data de início precisa ser antes da data final." }, 400);
    if (b - a > 365 * DIA_MS) return json({ ok: false, erro: "Escolha um período de até 1 ano." }, 400);
    de = serieDe = pDe; ate = pAte;
  }
  const q = (sql, ...b) => env.DB.prepare(sql).bind(...b);
  const [produtos, origens, lojas, porDia, ultimos, tot, grupo, visitas, visOrigens, visPorDia, comVisita, vend, vendTot, resumos, prodOrig, prodVis, prodVend, susp, grupoOrig, grupoLoc, grupoPorDia, grupoVis] = await env.DB.batch([
    q("SELECT slug, MAX(deal_id) deal_id, titulo, loja, preco, COUNT(*) n, MAX(ts) ts FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY slug ORDER BY n DESC, ts DESC LIMIT 30", de, ate),
    q("SELECT origem nome, COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY origem ORDER BY n DESC LIMIT 12", de, ate),
    q("SELECT loja nome, COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY loja ORDER BY n DESC LIMIT 12", de, ate),
    q("SELECT dia, COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY dia", serieDe, ate),
    q("SELECT ts, slug, deal_id, titulo, loja, origem, rede, suspeito FROM cliques WHERE loja<>'WhatsApp' AND dia BETWEEN ? AND ? ORDER BY id DESC LIMIT 20", serieDe, ate),
    q("SELECT COUNT(*) n, COUNT(DISTINCT slug) p FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ?", de, ate),
    q("SELECT COUNT(*) n FROM cliques WHERE loja='WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ?", de, ate),
    q("SELECT COUNT(*) n FROM visitas WHERE dia BETWEEN ? AND ?", de, ate),
    q("SELECT origem nome, COUNT(*) n FROM visitas WHERE dia BETWEEN ? AND ? GROUP BY origem ORDER BY n DESC LIMIT 12", de, ate),
    q("SELECT dia, COUNT(*) n FROM visitas WHERE dia BETWEEN ? AND ? GROUP BY dia", serieDe, ate),
    // Para a taxa, só valem cliques dentro da vitrine (posts vão direto para a loja), feitos depois que as visitas começaram a ser contadas.
    q("SELECT COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(local,'')<>'post' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? AND ts >= (SELECT MIN(ts) FROM visitas)", de, ate),
    q("SELECT dia, loja, titulo, valor, ganho, unidades, direta, status, num, oferta FROM vendas WHERE dia BETWEEN ? AND ? ORDER BY dia DESC, valor DESC LIMIT 60", de, ate),
    q("SELECT COUNT(*) n, COALESCE(SUM(valor),0) valor, COALESCE(SUM(ganho),0) ganho FROM vendas WHERE COALESCE(status,'') NOT IN ('cancelada','recusada') AND dia BETWEEN ? AND ?", de, ate),
    q("SELECT valor, (SELECT COUNT(*) FROM vendas v WHERE v.loja=json_extract(config.valor,'$.loja') AND COALESCE(v.status,'') NOT IN ('cancelada','recusada') AND v.dia BETWEEN json_extract(config.valor,'$.de') AND json_extract(config.valor,'$.ate')) pedidos FROM config WHERE chave LIKE 'resumo:%'"),
    q("SELECT slug, origem, COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY slug, origem ORDER BY n DESC", de, ate),
    q("SELECT pagina, COUNT(*) n FROM visitas WHERE pagina LIKE '/ofertas/%' AND dia BETWEEN ? AND ? GROUP BY pagina", de, ate),
    q("SELECT num, SUM(unidades) n FROM vendas WHERE num IS NOT NULL AND COALESCE(status,'') NOT IN ('cancelada','recusada') GROUP BY num"),
    q("SELECT suspeito nome, COUNT(*) n FROM cliques WHERE loja<>'WhatsApp' AND COALESCE(suspeito,'')<>'' AND dia BETWEEN ? AND ? GROUP BY suspeito ORDER BY n DESC", de, ate),
    q("SELECT origem nome, COUNT(*) n FROM cliques WHERE loja='WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY origem ORDER BY n DESC LIMIT 12", de, ate),
    q("SELECT COALESCE(NULLIF(local,''),'vitrine') nome, COUNT(*) n FROM cliques WHERE loja='WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY nome ORDER BY n DESC LIMIT 12", de, ate),
    q("SELECT dia, COUNT(*) n FROM cliques WHERE loja='WhatsApp' AND COALESCE(suspeito,'')='' AND dia BETWEEN ? AND ? GROUP BY dia", serieDe, ate),
    q("SELECT COUNT(*) n FROM visitas WHERE pagina IN ('/grupo','/grupo/','/grupo.html') AND dia BETWEEN ? AND ?", de, ate),
  ]);
  const cat = await catalogo();
  const vis = Object.fromEntries(prodVis.results.map((r) => [r.pagina.split("/")[2], r.n]));
  const vendidos = Object.fromEntries(prodVend.results.map((r) => [r.num, r.n]));
  const completar = ({ deal_id, ...r }) => ({ ...r, num: numero(deal_id) });
  const listaProdutos = produtos.results.map(completar).map((r) => ({
    ...r, ...(({ data, foto, video }) => ({ data, foto, video }))(cat[r.num] || {}),
    visitas: vis[r.slug] || 0, vendidos: vendidos[r.num] || 0,
    origens: prodOrig.results.filter((o) => o.slug === r.slug).map(({ origem, n }) => ({ origem, n })),
  }));
  const mapa = Object.fromEntries(porDia.results.map((r) => [r.dia, r.n]));
  const mapaVis = Object.fromEntries(visPorDia.results.map((r) => [r.dia, r.n]));
  const mapaGrupo = Object.fromEntries(grupoPorDia.results.map((r) => [r.dia, r.n]));
  const serie = [], serieVis = [], serieGrupo = [];
  for (let t = Date.parse(serieDe + "T00:00:00Z"); t <= Date.parse(ate + "T00:00:00Z"); t += DIA_MS) {
    const d = new Date(t).toISOString().slice(0, 10);
    serie.push({ dia: d, n: mapa[d] || 0 });
    serieVis.push({ dia: d, n: mapaVis[d] || 0 });
    serieGrupo.push({ dia: d, n: mapaGrupo[d] || 0 });
  }
  const grupoPag = (grupoLoc.results.find((r) => r.nome === "pagina-grupo") || { n: 0 }).n;
  return json({ ok: true, agora, hoje, de, ate, total: tot.results[0].n, qtdProdutos: tot.results[0].p, grupo: grupo.results[0].n, grupoVis: grupoVis.results[0].n, grupoPag, grupoOrig: grupoOrig.results, grupoLoc: grupoLoc.results, serieGrupo, visitas: visitas.results[0].n, cliquesComVisita: comVisita.results[0].n, visOrigens: visOrigens.results, serieVis, produtos: listaProdutos, origens: origens.results, suspeitos: susp.results, lojas: lojas.results, serie, ultimos: ultimos.results.map(completar), vendas: vend.results, vendasTot: vendTot.results[0], resumos: resumos.results.map((r) => ({ ...JSON.parse(r.valor), pedidos: r.pedidos })) });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    try {
      if (url.pathname === "/track") {
        if (req.method !== "POST") return json({ ok: false }, 405);
        return await registrar(req, env);
      }
      if (url.pathname === "/vendas") return req.method === "POST" ? await vendas(req, env) : json({ ok: false }, 405);
      if (url.pathname === "/stats" && req.method === "GET") return await stats(req, env);
      if (url.pathname === "/mais-clicados" && req.method === "GET") return await maisClicados(env);
      if (url.pathname.startsWith("/api/")) return await api(req, env, url);
    } catch (e) {
      console.error(e);
      return json({ ok: false, erro: "Falha temporária. Tente de novo." }, 500);
    }
    const r = new Response((await env.ASSETS.fetch(req)).body, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    r.headers.set("X-Robots-Tag", "noindex, nofollow");
    r.headers.set("X-Frame-Options", "DENY");
    r.headers.set("Referrer-Policy", "no-referrer");
    r.headers.set("Cache-Control", "no-cache");
    return r;
  },
};
