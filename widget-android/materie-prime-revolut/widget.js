// Watchlist: last price, change of the day and the day's range of the commodities that Revolut offers as CFDs, from Yahoo Finance (futures).
// Change of the day: against the previous daily close (range=1mo, interval=1d), kept for an hour or until the session changes.
// Price and day range: range=7d, interval=30m (short ranges can come back empty).
const LIST = [
  { sym: "GC=F", name: "Oro", short: "Oro" },
  { sym: "SI=F", name: "Argento", short: "Argento" },
  { sym: "PL=F", name: "Platino", short: "Platino" },
  { sym: "PA=F", name: "Palladio", short: "Palladio" },
  { sym: "CL=F", name: "Petrolio WTI", short: "WTI" },
  { sym: "BZ=F", name: "Petrolio Brent", short: "Brent" },
  { sym: "NG=F", name: "Gas naturale", short: "Gas" },
  { sym: "RB=F", name: "Benzina", short: "Benzina" },
  { sym: "HO=F", name: "Gasolio", short: "Gasolio" },
  { sym: "LBR=F", name: "Legname", short: "Legname" },
];
const TITLE = "Materie prime", REFRESH = 5, BASE = "https://query1.finance.yahoo.com/v8/finance/chart/", HOUR = 3600000;
// Closed: no trade for an hour while others trade, or none for 3 hours (Yahoo's own times can lag by up to an hour).
const CLOSED_BEHIND = HOUR, CLOSED_ALL = 3 * HOUR;
const M = Modifier, { Normal, SemiBold, Bold } = FontWeight, middle = Alignment.CenterVertically, gap = Arrangement.spacedBy;
const K = { ground: ColorProvider("#F3D350", "#2F2601"), ink: ColorProvider("#261F01", "#F7F2DF"), soft: ColorProvider("#564802", "#C4BDA1"), accent: ColorProvider("#564700", "#E2C65B"), track: ColorProvider("#C8AD3F", "#5F5736") };
const say = (text, size, weight, color, m = M, more) => Text(String(text), m, { fontSize: size, fontWeight: weight, color, letterSpacing: 0, maxLines: 1, overflow: TextOverflow.Ellipsis, ...more });
const fits = (room, pitch, ctx) => Math.max(1, Math.floor(room / (pitch * Math.min(ctx.fontScale, 1.2)) + (ctx.fontScale > 1 ? 0.15 : 0)));
// Rough width of a text in dp: letters 0.55, capitals 0.7, digits and signs 0.6 of the font size.
const textW = (s, size) => [...String(s)].reduce((w, c) => w + (/[A-Z]/.test(c) ? 0.7 : /[a-z]/.test(c) ? 0.55 : c === " " ? 0.3 : 0.6), 0) * size + 2;

const chart = async url => { const r = await fetch(url); if (!r.ok) throw new Error("HTTP " + r.status); return (await r.json())?.chart?.result?.[0]; };
// Last daily close of a session before today's (start in ms); null if Yahoo has none.
const prevClose = (res, start) => { const ts = res?.timestamp ?? [], cl = res?.indicators?.quote?.[0]?.close ?? []; let p = null; ts.forEach((t, i) => { if (start && t * 1000 < start && cl[i] > 0) p = cl[i]; }); return p; };
// Low and high of today's session; for a market with no trade today, of the last 24 hours that traded.
const dayRange = (res, start, price) => {
  const q = res?.indicators?.quote?.[0] ?? {}, pts = (res?.timestamp ?? []).map((t, i) => [t * 1000, q.low?.[i], q.high?.[i]]).filter(p => p[1] > 0 && p[2] > 0);
  let day = pts.filter(p => start && p[0] >= start);
  if (!day.length && pts.length) { const last = pts[pts.length - 1][0]; day = pts.filter(p => p[0] > last - 24 * HOUR); }
  return [Math.min(price, ...day.map(p => p[1])), Math.max(price, ...day.map(p => p[2]))];
};

widget = {
  initialState: { rows: [], at: 0, failed: 0, daily: null }, refreshMinutes: REFRESH,
  async load(ctx) {
    const daily = { ...(ctx.state.daily ?? {}) };
    const rows = await Promise.all(LIST.map(async it => {
      const res = await chart(BASE + encodeURIComponent(it.sym) + "?range=7d&interval=30m"), meta = res?.meta;
      if (!(meta?.regularMarketPrice > 0)) throw new Error("no price");
      const start = (meta.currentTradingPeriod?.regular?.start ?? 0) * 1000, price = meta.regularMarketPrice;
      let d = daily[it.sym];
      if (!d || d.start !== start || ctx.now - d.at > HOUR) {
        let prev = d && d.start === start ? d.prev : null;
        try { prev = prevClose(await chart(BASE + encodeURIComponent(it.sym) + "?range=1mo&interval=1d"), start) ?? prev; } catch (e) { /* keep the last one of this session, else none */ }
        d = daily[it.sym] = { prev, start, at: ctx.now };
      }
      const [lo, hi] = dayRange(res, start, price);
      return { sym: it.sym, price, prev: d.prev > 0 ? d.prev : null, t: (meta.regularMarketTime ?? 0) * 1000, lo, hi, currency: meta.currency ?? null };
    }));
    ctx.state.rows = rows; ctx.state.daily = daily; ctx.state.at = ctx.now;
  },
  actions: { async refresh(ctx) { try { await widget.load(ctx); ctx.state.failed = 0; } catch (e) { ctx.state.failed = (ctx.state.failed || 0) + 1; } } },
  render(ctx) {
    const W = ctx.width, H = ctx.height, fs = Math.min(ctx.fontScale, 1.5), E = W < 150 || H < 130 ? 16 : 20, V = H < 160 ? 12 : E;
    const newest = Math.max(0, ...ctx.state.rows.map(r => r.t || 0));
    const rows = ctx.state.rows.map(r => ({ ...r, ...LIST.find(l => l.sym === r.sym), pct: r.prev > 0 ? (r.price / r.prev - 1) * 100 : null,
      closed: !!r.t && (newest - r.t > CLOSED_BEHIND || ctx.now - r.t > CLOSED_ALL) })).filter(r => r.name);
    const nf = d => new Intl.NumberFormat(ctx.locale, { minimumFractionDigits: d, maximumFractionDigits: d });
    const p3 = nf(3), p2 = nf(2), p0 = nf(0), price = (v, tight) => (v < 10 ? p3 : tight && v >= 1000 ? p0 : p2).format(v);
    const known = r => r.pct !== null, dir = r => Math.sign(+r.pct.toFixed(2)) + 1;
    const pctText = r => known(r) ? ["\u2212", "", "+"][dir(r)] + p2.format(Math.abs(r.pct)) + "%" : "\u2014";
    const says = r => r.name + ", " + (known(r) ? ["in calo", "invariato", "in rialzo"][dir(r)] + " " + p2.format(Math.abs(r.pct)) + "%" : "variazione non disponibile");
    const top = Math.max(...rows.filter(known).map(r => Math.abs(r.pct)), 0), lit = r => known(r) && Math.abs(r.pct) === top;
    const stale = ctx.state.at && ctx.now - ctx.state.at > 2 * REFRESH * 60000;
    const age = stale ? "alle " + new Intl.DateTimeFormat(ctx.locale, { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: ctx.timeZone }).format(new Date(ctx.state.at)) : "";
    // Title row: the title, the age when the prices are old, refresh.
    const rowW = W - 2 * E, ts = rowW < 200 ? 15 : 17, showAge = stale && rowW >= 230 * fs;
    const titleRoom = rowW - 40 - (showAge ? textW(age, 13) * fs + 8 : 0), titleLines = textW(TITLE, ts) * fs > titleRoom ? 2 : 1;
    const head = Row(M.fillMaxWidth().heightIn({ min: 36 }), { verticalAlignment: middle, horizontalArrangement: gap(8) },
      say(TITLE, ts, Bold, K.ink, M.weight(1), { maxLines: titleLines, lineHeight: ts * 1.2 }),
      showAge ? say(age, 13, Normal, K.soft) : null,
      FilledIconButton(M.size(32), { onClick: action("refresh"), colors: IconButtonDefaults.filledIconButtonColors({ containerColor: K.track, contentColor: K.ink }) }, Icon("arrowClockwise", M.size(18), { bold: true, contentDescription: "Aggiorna" })));
    const headH = Math.max(36, titleLines * ts * 1.2 * fs + 4);
    // Rows: name, price, change (one line where it fits, else name over price and change), then the day's range.
    const one = rowW >= 200 * fs, rs = one && rowW < 300 * fs ? 13 : one ? 15 : 13, tight = !one && rowW < 170 * fs;
    const priceW = Math.ceil(textW("88,888.88", rs) * fs), pctW = Math.ceil(textW("+88.88%", rs) * fs), g = one && rs === 15 ? 12 : 8;
    const nameRoom = one ? rowW - priceW - pctW - 2 * g : rowW;
    const nameOf = r => textW(r.name, rs) * fs <= nameRoom ? r.name : r.short;
    const ends = rowW >= 300 * fs, endW = Math.ceil(textW("max 88,888.88", 13) * fs);
    const chg = (r, m = M) => say(pctText(r), rs, lit(r) ? Bold : Normal, lit(r) ? K.accent : K.soft, m.semantics({ contentDescription: says(r) }), { textAlign: TextAlign.End, fontFeatureSettings: "tnum" });
    const value = (r, m) => say(price(r.price, tight), rs, SemiBold, K.ink, m, { textAlign: one ? TextAlign.End : TextAlign.Start, fontFeatureSettings: "tnum" });
    const bar = r => {
      const f = r.hi > r.lo ? Math.min(1, Math.max(0, (r.price - r.lo) / (r.hi - r.lo))) : 0.5, a = Math.max(f, 0.001), b = Math.max(1 - f, 0.001);
      const track = (w, side) => Box(M.weight(w).height(4).background(K.track, RoundedCornerShape(side === "s" ? { topStart: 2, bottomStart: 2 } : { topEnd: 2, bottomEnd: 2 })));
      return Row(M.weight(1).height(12).semantics({ contentDescription: (r.closed ? "Ultima seduta" : "Oggi") + " tra " + price(r.lo) + " e " + price(r.hi) }), { verticalAlignment: middle },
        track(a, "s"), Box(M.size(10).background(r.closed ? K.soft : K.accent, CircleShape)), track(b, "e"));
    };
    const range = r => Row(M.fillMaxWidth(), { horizontalArrangement: gap(8), verticalAlignment: middle },
      r.closed ? say("Chiuso", 13, SemiBold, K.soft) : null,
      ends && !r.closed ? say("min " + price(r.lo), 13, Normal, K.soft, M.width(endW), { textAlign: TextAlign.End, fontFeatureSettings: "tnum" }) : null,
      r.lo > 0 && r.hi > 0 ? bar(r) : Spacer(M.weight(1)),
      ends ? say("max " + price(r.hi), 13, Normal, K.soft, M.width(endW), { fontFeatureSettings: "tnum" }) : null);
    // Small and wide: no room for the range under each row; "Chiuso" takes the place of the change there.
    const withRange = H >= 280, pitch = !withRange ? (one ? (rs === 15 ? 40 : 34) : 46) : one ? (rs === 15 ? 52 : 46) : 64;
    // Column headings over the list; where the range has no numbers and there is room, a second line names its ends.
    const col = (t, m = M, end) => say(t, 13, SemiBold, K.soft, m, { textAlign: end ? TextAlign.End : TextAlign.Start });
    const second = withRange && !ends && H >= 380;
    const first = textW("Strumento", 13) * fs <= nameRoom - 8 ? "Strumento" : "Nome";
    // Prices are in dollars when every row says USD (Yahoo's currency field).
    const priceHead = rows.length && rows.every(r => r.currency === "USD") ? "Prezzo ($)" : "Prezzo";
    const columns = rows.length && H >= 130 ? Column(M.fillMaxWidth(), { verticalArrangement: gap(2) },
      one ? Row(M.fillMaxWidth(), { horizontalArrangement: gap(g), verticalAlignment: middle }, col(first, M.weight(1)), col(priceHead, M.width(priceW), true), col("Var. %", M.width(pctW), true))
        : Row(M.fillMaxWidth(), { horizontalArrangement: gap(6), verticalAlignment: middle }, col(priceHead, M.weight(1)), col("%", M, true)),
      second ? Row(M.fillMaxWidth(), { verticalAlignment: middle }, col("min oggi", M.weight(1)), col("max", M, true)) : null,
      HorizontalDivider({ thickness: 1, color: K.track })) : null;
    const colH = columns ?(second ? 2 : 1) * 13 * 1.17 * fs + (second ? 2 : 0) + 7 : 0;
    const k = Math.min(rows.length || 1, fits(H - 2 * V - headH - 4 - colH, pitch, ctx));
    const row = r => Column(M.fillMaxWidth().fillParentMaxHeight(1 / k), { verticalArrangement: gap(2, Alignment.CenterVertically) },
      one ? Row(M.fillMaxWidth(), { horizontalArrangement: gap(g), verticalAlignment: middle }, say(nameOf(r), rs, SemiBold, K.ink, M.weight(1)), value(r, M.width(priceW)),
          !withRange && r.closed ? say("Chiuso", rs, SemiBold, K.soft, M.width(pctW).semantics({ contentDescription: "Chiuso, " + says(r) }), { textAlign: TextAlign.End }) : chg(r, M.width(pctW)))
        : [say(nameOf(r), rs, SemiBold, K.ink, M.fillMaxWidth()), Row(M.fillMaxWidth(), { horizontalArrangement: gap(6), verticalAlignment: middle }, value(r, M.weight(1)),
          !withRange && r.closed ? say("Chiuso", rs, SemiBold, K.soft, M.semantics({ contentDescription: "Chiuso, " + says(r) })) : chg(r))],
      withRange ? range(r) : null);
    const body = rows.length ? LazyColumn(M.weight(1).fillMaxWidth(), items(rows, { key: r => r.sym }, row))
      : Box(M.weight(1).fillMaxWidth(), { contentAlignment: Alignment.CenterStart }, say(ctx.loadError || ctx.state.failed ? "Prezzi non disponibili" : "Carico i prezzi", 15, Normal, K.soft, M, { maxLines: 2 }));
    return Surface({ color: K.ground, contentColor: K.ink }, Column(M.fillMaxSize().padding({ horizontal: E, vertical: V }), { verticalArrangement: gap(4) }, head, columns, body));
  },
};
