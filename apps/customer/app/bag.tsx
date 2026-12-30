// CustomerCheckout.html: your bag, the tip, the fair bill (from a quote), pay.
import { Text,
  addressLine, api, ApiError, apiErrorText, appEnv, Button, cartItems, color, type CoreSchemas, errorMessage, FairBill, priceChanges, type PriceChange, FIRST_LOAD_TIMEOUT_MS, Input, LoadError, num, quoteRefusal, type QuoteRefusal, radius, reachFetch, Screen, Segmented, serverNow, Sheet, space, textFont, timeoutFetch, Txt, type, unwrap, useBag, useCountry, useI18n, useOffline, touch, useStickyBar, size, Content, windowClassFor } from "@bhojango/mobile-core";
import { router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { useOrderingPauses } from "../components/PauseBanner";
import { Icon } from "../lib/icons";
import { payOutcome } from "../lib/notices";
import { closedWords, isFreeOrder, notTakingKey, payMode, PROVIDER_RETRY_MS, type ProviderAnswer } from "../lib/ordering";
import { useAvailability } from "../lib/restaurants";
import { hasRazorpay, paymentProvider, payWithRazorpay, payWithStripe, startPayment, waitForPayment, type PayOutcome } from "../lib/pay";
import { useWhere } from "../lib/where";

type Quote = CoreSchemas["QuoteOut"];

// The price quote is a POST that only reads: it gives up on time like a GET (R9).
// R55: the quote's own fetch (a POST that only reads, so it may time out) also tells the app whether BhojanGo answers
const quoteFetch = reachFetch(timeoutFetch(FIRST_LOAD_TIMEOUT_MS, undefined, true));

export default function Bag() {
  const bar = useStickyBar();
  const win = useWindowDimensions();
  const expanded = windowClassFor(win.width) === "expanded";
  const tight = win.fontScale >= 1.5 || win.height < 600; // R63: large text or a short screen: only Pay stays fixed
  const bag = useBag();
  const offline = useOffline(); // R55
  const { point, market, status: whereStatus, locate } = useWhere();
  // R62: the bag opened first (a test link, a notification, a cold start into it) found no address: only home looked one up,
  // so it sat on "Where should it go?" with no bill. The same look-up as home (a saved address, else the phone's location).
  useEffect(() => {
    if (whereStatus === "idle") void locate();
  }, [whereStatus, locate]);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [changes, setChanges] = useState<PriceChange[]>([]); // R43: prices changed since the dish was added
  const [error, setError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<QuoteRefusal | null>(null);
  /** The quote got no answer (offline, our servers): LoadError and Retry instead of a spinner. */
  const [unreachable, setUnreachable] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  // The city's tip buttons: from the quote, or from a refusal that knows them (a bag
  // under the minimum still tips by the city's tip_presets rule); kept while re-pricing.
  const [presets, setPresets] = useState<CoreSchemas["TipPresetsOut"] | null>(null);
  const [tipTouched, setTipTouched] = useState(false);
  const [paying, setPaying] = useState(false);
  const payingRef = useRef(false);
  const [sheet, setSheet] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const { t, money, bill, opens, time } = useI18n();
  // R18: an incident pause (the city's ordering, or the kitchen closed for now): the bag says so and can't be paid.
  // R27: so does a kitchen closed by its hours or the city's delivery hours: "Closed · opens 6:30 am", in the
  // app's words (the availability, or the quote's KITCHEN_CLOSED refusal), never the API's English.
  const pauses = useOrderingPauses();
  const avail = useAvailability(bag.restaurantId, attempt);
  const closedRefusal = refusal?.code === "KITCHEN_CLOSED" ? refusal : null;
  const blocked = pauses.length ? t("kitchen.bag_paused")
    : avail?.closed_for_now || closedRefusal?.reason_code === "closed_for_now" ? t("kitchen.bag_closed_for_now")
    : closedWords(avail, opens, t)
      ?? (closedRefusal ? closedWords({ open_now: false, reason_code: closedRefusal.reason_code, next_open_at: closedRefusal.opens_at,
        timezone: closedRefusal.time_zone }, opens, t) : null)
      // then open by its hours but its tablet isn't connected (KITCHEN_OFFLINE)
      ?? ((k) => (k ? t(k) : null))(notTakingKey(avail ?? (refusal?.code === "KITCHEN_OFFLINE"
        ? { reason_code: refusal.reason_code } : null), refusal?.code === "KITCHEN_OFFLINE"));
  // R19: the admin's note on the pause, as written (e.g. when ordering comes back).
  const notes = pauses.length ? [...new Set(pauses.map((p) => p.note?.trim()).filter((n): n is string => !!n))] : [];
  const [rest, setRest] = useState<{ id: string; pickup: boolean; name: string; street?: string; city?: string; lat?: number | null; lng?: number | null;
    min?: number; max?: number; tz?: string | null; currency?: string; country?: string } | null>(null);
  const { country: here, countries } = useCountry(); // the account's / address's country (Markets)
  // R80: the bag's money and payment are the restaurant's country's (Markets), whatever the phone's location says: with the
  // delivery point cleared, a rupee bag read in dollars, offered Card and "Couldn't check payments" (asked the other country).
  const kitchenCountry = (rest?.id === bag.restaurantId ? rest?.country : null) || bag.country;
  const country = (kitchenCountry && countries.find((c) => c.code === kitchenCountry)) || here;
  const currency = (rest?.id === bag.restaurantId ? rest?.currency : null) || bag.currency || market?.currency || country?.currency || "";
  const method: "upi" | "card" = country?.payment_methods.includes("upi") ? "upi" : "card";
  // Stripe PaymentSheet or the test sheet: the server decides (its keys for this country).
  // R19: fails closed: Pay is off without a live provider; the test sheet only ever opens in a test build.
  // R28: "Payments aren't available in this city yet" only when the server says so; a lookup that got
  // no answer is asked again (PROVIDER_RETRY_MS, then on Retry, and with every re-price).
  const [provider, setProvider] = useState<ProviderAnswer>(null);
  const [providerAsk, setProviderAsk] = useState(0);
  const mode = payMode(provider, appEnv() === "production", hasRazorpay());
  // R80 (review): the restaurant's country takes the payment, also for a pickup while the chosen point is in another country
  const payCountry = kitchenCountry || point?.country || here?.code || "";
  useEffect(() => {
    if (!payCountry) return;
    let live = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    const ask = (tries: number) => paymentProvider(payCountry).then((p) => live && setProvider(p), () => {
      if (!live) return;
      setProvider("error");
      const wait = PROVIDER_RETRY_MS[tries];
      if (wait !== undefined) again = setTimeout(() => void ask(tries + 1), wait);
    });
    void ask(0);
    return () => {
      live = false;
      clearTimeout(again);
    };
  }, [payCountry, providerAsk, attempt]);

  // R32: Delivery or Pickup, when the restaurant takes pickup orders (no delivery fee, no tip, no address).
  // R36: the choice made on the menu's switch (or here) lives in the bag
  const how = bag.fulfillment;
  const setHow = bag.setFulfillment;
  useEffect(() => {
    if (!bag.restaurantId) return;
    let live = true;
    api.core.GET("/api/v1/restaurants/{restaurant_id}", { params: { path: { restaurant_id: bag.restaurantId } } })
      .then((r) => {
        const d = r.data;
        if (live && d) setRest({ id: d.id, pickup: !!d.pickup_enabled, name: d.name, street: (d.address as { street?: string }).street, city: d.city, lat: d.lat, lng: d.lng,
          min: d.delivery_time_min, max: d.delivery_time_max, tz: (d as { time_zone?: string | null }).time_zone, currency: d.currency, country: d.country });
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [bag.restaurantId]);
  const pickup = how === "pickup" && !!rest?.pickup && rest.id === bag.restaurantId;
  // R48 (launch rehearsal): a place picked from the list (not GPS, not a saved address) has no street, and a US one
  // no ZIP: the order went out with an empty street, and a US quote couldn't calculate tax (no Pay). Asked here.
  const [street2, setStreet2] = useState("");
  const [zip2, setZip2] = useState("");
  const loose = !pickup && !!point && !point.addressId && !point.browse; // a browsing city sends them to set an address
  const needStreet = loose && !point!.street;
  // a US sales tax market (Markets: tax_regime) prices tax by ZIP (Stripe Tax)
  const needZip = loose && country?.tax_regime === "us_sales_tax" && !point!.zip;
  const zip = point?.zip || (/^\d{5}(-\d{4})?$/.test(zip2.trim()) ? zip2.trim() : "");
  const addrMissing = (needStreet && !street2.trim()) || (needZip && !zip);

  // Re-price whenever the bag or the tip changes; the quote is what gets charged.
  const lines = bag.lines;
  useEffect(() => {
    if (!bag.restaurantId || (!point && !pickup) || lines.length === 0) return;
    let live = true;
    api.core
      .POST("/api/v1/pricing/quote", {
        fetch: quoteFetch,
        body: pickup
          ? { restaurant_id: bag.restaurantId, items: cartItems(lines), tip: 0, fulfillment: "pickup" }
          : {
            restaurant_id: bag.restaurantId, items: cartItems(lines), tip: bag.tip,
            deliver_to: point!.addressId ? { address_id: point!.addressId } : { lat: point!.lat, lng: point!.lng, ...(zip ? { postal_code: zip } : {}) },
          },
      })
      .then((r) => {
        if (!live) return;
        const q = unwrap(r);
        setQuote(q);
        // R43: a price the restaurant changed since the dish went in the cart: the cart takes the quote's
        // price and says so above Pay ("Price changed: <dish> <old> → <new>")
        const found = priceChanges(lines, q.items);
        if (found.length) {
          setChanges((was) => [...was.filter((c) => !found.some((x) => x.key === c.key)),
            ...found.map((c) => ({ ...c, was: was.find((x) => x.key === c.key)?.was ?? c.was }))]);
          useBag.getState().reprice(Object.fromEntries(found.map((c) => [c.key, c.now])));
        }
        setUnreachable(null);
        setPresets(q.tip_presets ?? null);
        setError(null);
        setRefusal(null);
      })
      .catch((e) => {
        if (!live) return;
        if (!(e instanceof ApiError)) {
          setQuote(null);
          setUnreachable(e);
          return;
        }
        setUnreachable(null);
        const body = (e as { body?: unknown }).body;
        const why = quoteRefusal(body);
        setQuote(null);
        setError(apiErrorText(body, t) ?? errorMessage(body)); // R59: by error code, in the app's language
        setRefusal(why);
        if (why && "tip_presets" in why) setPresets(why.tip_presets ?? null);
      });
    return () => {
      live = false;
    };
  }, [bag.restaurantId, lines, bag.tip, point, attempt, avail?.open_now, pickup, zip]); // re-priced when the kitchen opens (R27)

  // R28: when the price hold runs out (the bag sat idle, or the app was in the background), price it
  // again, silently; Pay waits for the new quote. It said nothing and Pay stayed off.
  useEffect(() => {
    if (!quote) return;
    // R80: on the server's clock (the API's Date header): a phone whose clock is off re-prices on time
    const timer = setTimeout(() => setAttempt((a) => a + 1), Math.max(0, new Date(quote.expires_at).getTime() - serverNow()) + 500);
    return () => clearTimeout(timer);
  }, [quote]);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  // R55 (the r54 review): no address yet means no quote; the restaurant's city tips all the same, so the choices (and
  // the preselected one) are the same before and after an address is set, as on the website.
  useEffect(() => {
    if (!bag.restaurantId || presets) return;
    let alive = true;
    api.core.GET("/api/v1/pricing/tips", { params: { query: { restaurant_id: bag.restaurantId } } })
      .then((r) => { if (alive && r.data?.amounts?.length) setPresets((was) => was ?? r.data!); })
      .catch(() => undefined);
    return () => { alive = false; };
  }, [bag.restaurantId, presets]);
  // R55: "Other": an amount of the customer's own, as on the website
  const [otherTip, setOtherTip] = useState(false);

  // R42: the city's suggested tip (the rule's default_index) until the customer picks one, as the website does
  const setTip = bag.setTip;
  useEffect(() => {
    if (tipTouched || !presets || bag.tip !== 0 || presets.default_index == null) return;
    const n = Number(presets.amounts[presets.default_index]);
    if (Number.isFinite(n) && n > 0) setTip(n);
  }, [presets, tipTouched, bag.tip, setTip]);

  if (lines.length === 0) {
    // Centred: the reason (or "empty"), the pause's note, then home.
    return (
      <Screen style={[styles.screen, styles.empty]}>
        <Txt variant="h2" testID={blocked ? "bag-blocked" : undefined} style={{ textAlign: "center" }}>{blocked ?? t("checkout.empty_title")}</Txt>
        {notes.map((n) => <Txt key={n} testID="bag-pause-note" style={{ textAlign: "center", color: color.muted }}>{n}</Txt>)}
        <Button testID={blocked ? "bag-back-home" : "bag-find-food"} title={t(blocked ? "checkout.back_home" : "checkout.find_food")}
          style={{ alignSelf: "center" }} onPress={() => router.replace("/home")} />
      </Screen>
    );
  }

  // R54: when it arrives, before Pay (the website's checkout says it; the app's cart didn't)
  // on the city's clock (where it's cooked and delivered), never the phone's
  const zone = rest?.tz ?? (market as { timezone?: string | null } | null)?.timezone ?? undefined;
  const arrive = !pickup && rest?.min != null && rest.max != null
    ? t("checkout.arrives", { from: time(now + rest.min * 60000, zone ? { timeZone: zone } : undefined),
      to: time(now + rest.max * 60000, zone ? { timeZone: zone } : undefined) })
    : null;
  // Tip choices are the city's (its tip_presets rule), as on the website.
  const tips = [0, ...new Set((presets?.amounts ?? []).map(Number).filter((n) => Number.isFinite(n) && n > 0))];
  // Under the minimum: worded in the app's language, the amount in the country's format (no ".00").
  const shownError =
    refusal?.code === "MIN_ORDER" && refusal.zone && refusal.amount
      ? t("checkout.min_order", { zone: refusal.zone, amount: money(refusal.amount, refusal.currency) })
      : blocked ? null : error; // a closed or paused kitchen: the button says why
  const held = quote ? Math.max(0, Math.floor((new Date(quote.expires_at).getTime() - serverNow(now)) / 1000)) : 0; // R80: server clock
  // R36: the restaurant's own minimum (the bill still shows); how far along the food subtotal is
  const short = quote ? Number(quote.short_by ?? 0) : 0;
  const minimum = quote?.restaurant_minimum ? Number(quote.restaurant_minimum) : 0;
  const minProgress = minimum > 0 ? Math.max(0, Math.min(1, (minimum - short) / minimum)) : 1;
  // R20: nothing to pay (an app store review order): the server places it as it is made; no checkout.
  const free = isFreeOrder(quote?.total);

  async function placeOrder(): Promise<string> {
    const order = unwrap(await api.core.POST("/api/v1/orders", {
      params: { header: { "X-Idempotency-Key": quote!.quote_id } },
      body: {
        restaurant_id: bag.restaurantId!, items: cartItems(lines), payment_method: method, quote_token: quote!.token,
        ...(pickup ? {} : { delivery_address: { street: point!.street || street2.trim(), city: point!.city, state: point!.state, zip: zip || "000000", country: point!.country || country?.code || "" } }),
      },
    })) as { id: string };
    return order.id;
  }

  const payProvider = mode === "stripe" || mode === "razorpay" ? mode : "fake";

  async function settle(orderId: string) {
    const outcome = payOutcome(await waitForPayment(orderId));
    if (outcome === "paid") {
      bag.clear();
      router.replace(`/order/${orderId}`);
    } else if (outcome === "cancelled") {
      router.replace(`/order/${orderId}`); // paid, then cancelled and refunded: its page says why (the bag stays)
    } else if (outcome === "failed") {
      router.replace({ pathname: "/payment-failed", params: { orderId, method, provider: payProvider } });
    } else {
      // R71: still pending after 30 s: never "declined" until the provider says so; keep checking
      router.replace({ pathname: "/payment-confirming", params: { orderId, method, provider: payProvider } });
    }
  }

  /** R71: Razorpay Checkout: UPI apps, UPI ID, cards, netbanking, wallets. Razorpay's webhook places the order. */
  async function payRazorpay() {
    if (!quote || (!point && !pickup) || payingRef.current) return;
    payingRef.current = true;
    setPaying(true);
    setError(null);
    try {
      const orderId = await placeOrder();
      const r = await payWithRazorpay(orderId, method, bag.restaurantName ?? undefined);
      if (r.kind === "done") await settle(orderId);
      else if (r.kind === "cancelled") {
        // closed without paying; a UPI request approved just before still counts (the server says so)
        const outcome = payOutcome(await waitForPayment(orderId, 0));
        if (outcome !== "pending") await settle(orderId);
        else setError(t("checkout.payment_cancelled"));
      }
      else if (r.kind === "unavailable") setError(t("checkout.update_app_to_pay"));
      else setError(r.message || t("checkout.payment_cancelled"));
    } catch (e) {
      setError(apiErrorText((e as { body?: unknown }).body, t) ?? errorMessage((e as { body?: unknown }).body));
    } finally {
      payingRef.current = false;
      setPaying(false);
    }
  }

  /** Stripe PaymentSheet (US with Stripe keys): cards, Google Pay; 3-D Secure inside the sheet. */
  async function payStripe() {
    // R54: a pickup needs no delivery point (the r53 US pickup: Approve did nothing without one)
    if (!quote || (!point && !pickup) || payingRef.current) return;
    payingRef.current = true;
    setPaying(true);
    setError(null);
    try {
      const orderId = await placeOrder();
      const r = await payWithStripe(orderId, method);
      if (r.kind === "paid") await settle(orderId);
      else if (r.kind === "failed") {
        const reason = r.code === "payment_intent_authentication_failure" ? "authentication" : undefined;
        router.replace({ pathname: "/payment-failed", params: { orderId, method, provider: "stripe", ...(reason ? { reason } : {}) } });
      }
      else if (r.kind === "unavailable") setError(t("checkout.stripe_update_app"));
      // cancelled: stay on the bag; the order waits with its price held
    } catch (e) {
      setError(apiErrorText((e as { body?: unknown }).body, t) ?? errorMessage((e as { body?: unknown }).body));
    } finally {
      payingRef.current = false;
      setPaying(false);
    }
  }

  /** Nothing to pay: place the order, which the server places at once, then open it. */
  async function placeFree() {
    if (!quote || (!point && !pickup) || !free) return;
    setPaying(true);
    setError(null);
    try {
      await settle(await placeOrder());
    } catch (e) {
      setError(apiErrorText((e as { body?: unknown }).body, t) ?? errorMessage((e as { body?: unknown }).body));
    } finally {
      payingRef.current = false;
      setPaying(false);
    }
  }

  async function pay(outcome: PayOutcome) {
    // R54 (the r53 review): a pickup order has no delivery point; this returned silently, so Approve
    // "did nothing" for a customer who hadn't chosen a place (pickup straight from a restaurant).
    if (!quote || (!point && !pickup) || mode !== "test" || payingRef.current) return; // never outside a test build
    payingRef.current = true; // R54: one payment per tap, however fast the second tap comes
    setSheet(false);
    setPaying(true);
    setError(null);
    try {
      const orderId = await placeOrder();
      await startPayment(orderId, method, outcome);
      await settle(orderId);
    } catch (e) {
      setError(apiErrorText((e as { body?: unknown }).body, t) ?? errorMessage((e as { body?: unknown }).body));
    } finally {
      payingRef.current = false;
      setPaying(false);
    }
  }

  // R63: at large text on a short screen the header and the payment row scroll with the page; only Pay stays put (fixed,
  // they left the bill a window two lines tall on a small phone at 2.0)
  const header = (
    <View style={styles.top}>
      <Pressable accessibilityRole="button" accessibilityLabel={t("common.back")} onPress={() => router.back()} style={styles.back}>
        <Icon name="back" />
      </Pressable>
      {/* R54 (the r53 review: the cart's header said only "Your cart" and its first row the city): whose food it is */}
      <View style={{ flexGrow: 1, flexBasis: size.columnLg, minWidth: 0 }}>
        <Text style={[type.small, { color: color.muted }]}>{t("kitchen.your_bag")}</Text>
        <Txt testID="bag-restaurant" variant="h2" accessibilityRole="header">{bag.restaurantName ?? rest?.name ?? t("kitchen.your_bag")}</Txt>
      </View>
      {quote ? (
        <View style={styles.held} testID="price-held">
          <Text style={[type.small, num, { color: color.peacock }]}>
            {t("app.bag.held", { time: `${Math.floor(held / 60)}:${String(held % 60).padStart(2, "0")}` })}
          </Text>
        </View>
      ) : null}
    </View>
  );
  const methodRow = (
    <View style={styles.method}>
      <View style={styles.methodTag}><Text style={type.caption}>{t(`checkout.method_${method}`)}</Text></View>
      {/* R59G: the bar stays one line at any text size (it was four lines at 2.0 and hid the tip); the explanation is in the page, above */}
      <Text numberOfLines={1} ellipsizeMode="tail" style={[type.small, textFont("700"), { flex: 1 }]}>{t(`checkout.method_${method}`)}</Text>
    </View>
  );
  const formBlocks = (
    <>
        {rest?.pickup ? (
          <View style={styles.card} testID="how">
            <Text style={type.label}>{t("checkout.how")}</Text>
            <Segmented label={t("checkout.how")} value={how} onChange={setHow}
              options={[{ value: "delivery", label: t("checkout.delivery") }, { value: "pickup", label: t("checkout.pickup") }]} />
          </View>
        ) : null}
        <View style={styles.card}>
          {pickup && rest ? (
            <View testID="pickup-at" style={{ gap: space[1] }}>
              <Text style={[type.small, { color: color.muted }]}>{t("checkout.pickup_at")}</Text>
              <Text style={type.label}>{rest.name}</Text>
              <Text style={[type.small, { color: color.muted }]}>{[rest.street, rest.city].filter(Boolean).join(", ")}</Text>
              {rest.lat != null && rest.lng != null ? (
                <Pressable testID="open-in-maps" accessibilityRole="link" hitSlop={8}
                  onPress={() => void Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${rest.lat},${rest.lng}`)}>
                  <Text style={[type.label, { color: color.peacock }]}>{t("checkout.open_in_maps")}</Text>
                </Pressable>
              ) : null}
              <Text style={[type.small, { color: color.muted }]}>{t("checkout.pickup_note")}</Text>
            </View>
          ) : (
          <View testID="deliver-to" style={{ gap: space[1] }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space[2] }}>
              <Text style={[type.small, { color: color.muted }]}>{t("checkout.deliver_to")}</Text>
              <Pressable testID="change-address" accessibilityRole="button" accessibilityLabel={`${t("checkout.change")} · ${t("checkout.deliver_to")}`}
                style={{ minHeight: touch.min, minWidth: touch.min, paddingHorizontal: space[2], alignItems: "center", justifyContent: "center" }} onPress={() => router.push("/where")}>
                <Text style={[type.label, { color: color.peacock }]}>{t("checkout.change")}</Text>
              </Pressable>
            </View>
            <Text testID="deliver-to-place" style={type.label}>
              {point ? addressLine(point.name ?? (point.label || t("app.home.current_location")), point.street)
                : t("checkout.no_address")}
            </Text>
            {arrive ? <Text testID="arrives" style={[type.small, num, { color: color.muted }]}>{arrive}</Text> : null}
          </View>
          )}
          {needStreet ? <Input testID="bag-street" label={t("checkout.street")} value={street2} onChangeText={setStreet2} autoComplete="street-address" maxLength={200} /> : null}
          {needZip ? (
            <Input testID="bag-zip" label={t("checkout.zip")} value={zip2} keyboardType="number-pad" autoComplete="postal-code" maxLength={10}
              onChangeText={(v) => setZip2(v.replace(/[^\d-]/g, ""))} error={zip2 && !zip ? t("checkout.zip_invalid") : undefined} />
          ) : null}
          <View style={styles.rule} />
          {lines.map((l) => (
            <View key={l.key} style={styles.line}>
              <Text style={[type.small, { flex: 1 }]}>
                {l.quantity > 1 ? `${l.quantity} × ` : ""}{l.name}
                {l.summary ? <Text style={{ color: color.muted }}> · {l.summary}</Text> : null}
              </Text>
              <Text style={[type.small, num]}>{money(l.unitPrice * l.quantity, currency)}</Text>
            </View>
          ))}
        </View>
        {pickup ? null : <View style={styles.card}>
          <Text style={type.label}>
            {t("checkout.tip_title")} <Text style={[textFont("400"), { color: color.muted }]}>· {t("checkout.tip_note")}</Text>
          </Text>
          <Segmented
            label={t("checkout.tip_title")}
            value={otherTip || !tips.includes(bag.tip) ? "other" : String(bag.tip)}
            onChange={(v) => { setTipTouched(true); if (v === "other") { setOtherTip(true); return; } setOtherTip(false); bag.setTip(Number(v)); }}
            options={[...tips.map((n) => ({ value: String(n), label: n === 0 ? t("checkout.tip_none") : money(n, currency), testID: `tip-${n}` })),
              { value: "other", label: t("checkout.tip_other"), testID: "tip-other" }]}
          />
          {otherTip || !tips.includes(bag.tip) ? (
            <Input testID="tip-amount" label={t("checkout.tip_amount")} keyboardType="decimal-pad" maxLength={6}
              value={bag.tip ? String(bag.tip) : ""} onChangeText={(v) => bag.setTip(Math.max(0, Number(v.replace(",", ".")) || 0))} />
          ) : null}
        </View>}
    </>
  );
  const billBlocks = (
    <>
        {quote && short > 0 && quote.restaurant_minimum ? (
          // R36: under the restaurant's own minimum: the whole bill still shows; Pay waits until it's met.
          <View testID="restaurant-minimum" accessibilityRole="alert" style={styles.minimum}>
            <Text testID="minimum-note" style={[type.label, { color: color.kohl }]}>
              {t("checkout.add_more", { amount: money(short, quote.currency), restaurant: bag.restaurantName ?? rest?.name ?? "" })}
            </Text>
            <View style={styles.minTrack} accessibilityRole="progressbar"
              accessibilityValue={{ min: 0, max: 100, now: Math.round(minProgress * 100) }}>
              <View testID="minimum-progress" style={[styles.minFill, { width: `${Math.round(minProgress * 100)}%` }]} />
            </View>
            <Text style={[type.small, { color: color.muted }]}>{t("checkout.minimum_is", { amount: money(quote.restaurant_minimum, quote.currency) })}</Text>
          </View>
        ) : null}
        {quote ? <View testID="fair-bill"><FairBill lines={quote.lines} currency={quote.currency} /></View>
          : unreachable ? <LoadError error={unreachable} onRetry={() => setAttempt((a) => a + 1)} />
          : blocked ? <Text testID="bill-when-open" style={[type.small, { color: color.muted }]}>{t("kitchen.bill_when_open")}</Text>
          // R62: no address yet asks for none of the bill (the quote needs one): say so, never a spinner that turns for ever
          : !point && !pickup ? <Text testID="bill-needs-address" style={[type.small, { color: color.muted }]}>{t("checkout.choose_address")}</Text>
          : error ? null : <ActivityIndicator color={color.peacock} />}
        <Text testID="method-note" style={[type.small, { color: color.muted }]}>{t(`checkout.method_${method}_sub`)}</Text>
        {shownError ? <Text style={[type.label, { color: color.chili }]}>{shownError}</Text> : null}
        {blocked ? notes.map((n) => <Text key={n} testID="bag-pause-note" style={[type.small, { color: color.muted }]}>{n}</Text>) : null}
        {tight ? methodRow : null}
    </>
  );
  const footerBar = (
      <View style={[styles.footer, { paddingBottom: bar.padBottom(space[6]) }]}>
        {tight || expanded ? null : methodRow}
        {changes.length ? (
          <View testID="price-changed" accessibilityRole="alert" style={styles.changed}>
            {changes.map((c) => (
              <Text key={c.key} style={[type.label, num, { color: color.kesarInk }]}>
                {t("checkout.price_changed", { name: c.name, was: bill(c.was, quote?.currency), now: bill(c.now, quote?.currency) })}
              </Text>
            ))}
          </View>
        ) : null}
        {point?.browse && !pickup ? (
          // A city picked on "Change city" is for browsing: the order needs a real address.
          <Button testID="set-location" title={t("location.set")} size="lg" block onPress={() => router.push("/where")} />
        ) : (
          <>
          {/* R55: offline, Pay and Place order wait until BhojanGo answers again (the bar at the top says why) */}
          {offline ? <Txt testID="pay-offline" variant="small" style={{ color: color.chili, textAlign: "center" }}>{t("app.offline.pay")}</Txt> : null}
          <Button
            testID={blocked ? "pay-blocked" : free ? "place-free" : mode === "unavailable" ? "pay-unavailable" : mode === "retry" ? "pay-retry" : "pay"}
            title={blocked ?? (free ? t("checkout.place_free") : mode === "unavailable" ? t("checkout.payments_unavailable")
              : mode === "retry" ? t("checkout.payments_retry")
              : quote ? t("checkout.pay_amount", { amount: bill(quote.total, quote.currency) }) : t("checkout.pay"))}
            size="lg"
            block
            loading={paying}
            disabled={offline || !!blocked || !quote || addrMissing || short > 0 || held === 0 || (!free && mode !== "stripe" && mode !== "razorpay" && mode !== "test" && mode !== "retry")}
            onPress={() => (free ? void placeFree() : mode === "stripe" ? void payStripe() : mode === "razorpay" ? void payRazorpay() : mode === "test" ? setSheet(true)
              : mode === "retry" ? (setProvider(null), setProviderAsk((n) => n + 1)) : undefined)}
          />
          </>
        )}
      </View>
  );
  const tightHeader = tight ? <View style={{ marginHorizontal: -space[5] }}>{header}</View> : null;
  return (
    <Screen style={styles.screen}>
      {tight ? null : header}
      {expanded ? (
        // R66: a tablet on its side: the form beside the bill, the whole bill and Pay always in view on the right
        <View style={{ flex: 1, flexDirection: "row" }}>
          <ScrollView testID="bag" style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space[5], paddingVertical: space[2], gap: space[3] }}>
            {tightHeader}
            {formBlocks}
            {/* the payment method with the form: the bill pane keeps its height for the bill and its total */}
            {tight ? null : methodRow}
          </ScrollView>
          <View style={styles.billPane}>
            <ScrollView testID="bill-pane" style={{ flex: 1 }} contentContainerStyle={{ padding: space[5], gap: space[3] }}>{billBlocks}</ScrollView>
            {footerBar}
          </View>
        </View>
      ) : (
        <>
          <ScrollView testID="bag" contentContainerStyle={{ paddingHorizontal: space[5], paddingVertical: space[2] }}>
            {tightHeader}
            <Content measure={size.content} style={{ gap: space[3] }}>
              {formBlocks}
              {billBlocks}
            </Content>
          </ScrollView>
          <Content measure={size.content}>{footerBar}</Content>
        </>
      )}
      <Sheet visible={sheet && mode === "test"} onClose={() => setSheet(false)} title={t("checkout.test_title")}
        footer={
          <View style={{ gap: space[2] }}>
            <Button testID="pay-approve" disabled={offline} title={t("checkout.test_approve", { amount: quote ? bill(quote.total, quote.currency) : "" })} size="lg" block onPress={() => pay("approve")} />
            <Button testID="pay-decline" title={t("checkout.test_decline")} variant="secondary" block onPress={() => pay("decline")} />
          </View>
        }>
        <Txt variant="small" style={{ color: color.muted }}>{t("checkout.test_body")}</Txt>
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  billPane: { width: size.pane, borderLeftWidth: 1, borderLeftColor: color.line, backgroundColor: color.porcelain },
  minimum: { gap: space[2], padding: space[4], borderRadius: radius.card, backgroundColor: color.white, borderWidth: 1, borderColor: color.line },
  minTrack: { height: size.dot, borderRadius: space[1], backgroundColor: color.porcelain, overflow: "hidden" },
  minFill: { height: size.dot, borderRadius: space[1], backgroundColor: color.peacock },
  screen: { flex: 1, backgroundColor: color.porcelain },
  empty: { alignItems: "center", justifyContent: "center", gap: space[4], paddingHorizontal: space[6] },
  top: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space[1], paddingLeft: space[2], paddingRight: space[5], paddingTop: space[3], paddingBottom: space[2] },
  back: { width: touch.min, height: touch.min, alignItems: "center", justifyContent: "center" },
  changed: { borderRadius: radius.card, backgroundColor: color.kesarTint, paddingHorizontal: space[4], paddingVertical: space[3], gap: space[1] },
  held: { borderRadius: radius.pill, backgroundColor: color.white, borderWidth: 1, borderColor: color.peacockTint, paddingHorizontal: space[3], paddingVertical: space[2] },
  card: { backgroundColor: color.white, borderRadius: radius.card, padding: space[4], gap: space[3] },
  rule: { height: 1, backgroundColor: color.divider },
  line: { flexDirection: "row", justifyContent: "space-between", gap: space[3] },
  footer: { paddingHorizontal: space[5], paddingTop: space[2], paddingBottom: space[6], gap: space[2] },
  method: { flexDirection: "row", alignItems: "center", gap: space[3], minHeight: touch.min, paddingHorizontal: space[1] },
  methodTag: { minHeight: size.iconLg, paddingHorizontal: space[2], borderRadius: radius.chip, borderWidth: 1, borderColor: color.lineStrong, backgroundColor: color.white, justifyContent: "center" },
});
