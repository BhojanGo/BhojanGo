// R43 (Maestro runScript, on the host), customer app checks against the API (MARKET=us|in). Local stack only.
//   phone    a brand-new phone number in the range the local stack answers with code 123456 (a new customer)
//   empty    that new customer (PHONE) has no orders, addresses or favourites in the API; then the account is deleted
//   setup    on the market's restaurant (as its partner): dish A at BASE, spice Medium; dish B served only at other hours
//   change   dish A's price -> NEW; output.t0 = when (the flow then reopens the restaurant until NEW shows)
//   elapsed  seconds from the change until the app showed it (must be <= 60); printed as R43_SECONDS=<s>
//   catsetup (R45) a category "R45 Brunch …" with one dish on the restaurant (the app shows its heading)
//   catdelete the restaurant deletes the dish, then the (now empty) category, as on the tablet; output.t0 = the delete
//   hrsetup  (R46) "R46 Breakfast …" (a dish; hours that aren't now, the restaurant's clock), "R46 Mains …" (a dish,
//            all day) and "R46 Empty …" (no dishes); customers' menu and the website list only Mains
//   hrnow    Breakfast's hours become the hour around now; output.t0; customers' menu and the website list it
//   dhsetup  (R47) "R47 Plain …" (all day) and "R47 Timed …" (its own hours aren't now) in the first category:
//            customers' menu and the website list only Plain
//   dhnow    Timed's hours become the hour around now; output.t0; customers' menu and the website list it
//   shsetup  (R47) seven dishes, one per case: Plain (shown), Timed (own hours not now), Brunchy (its category's hours
//            not now), Tucked (hidden category), Gone (sold out), Shy (hidden), Deleted; search finds only Plain, Gone
//   shnow    Timed's and the Brunch category's hours become now: search finds them too
//   bksetup  (R48) "R48 Snacks …" with two dishes, and an empty "R48 Specials …" (the app shows only Snacks)
//   bkmove   the restaurant moves both dishes to Specials in one go (the tablet's bulk API); output.t0
//   bkhide   the restaurant hides both in one go; output.t0 (Specials is then empty: the app drops its heading)
//   cleanup  every test dish and category ("R4x …") deleted, pass or fail
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var P = M === "us" ? { partner: "partner.boi@example.com", rest: "Boise Bowl Co.", cur: "\\$", base: "12.57", next: "13.79", cc: "+1", lat: 43.6150, lng: -116.2023 }
                   : { partner: "partner.hyd@example.com", rest: "Spice Route Kitchen", cur: "₹", base: "251", next: "283", cc: "+91", lat: 17.4483, lng: 78.3915 };
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R43 check failed: " + why); }
function priceRe(v) {
  var n = Number(v), whole = n === Math.floor(n);
  var s = n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",").replace(".", "\.");
  return ".*" + P.cur + (whole ? s.replace("\.00", "(\.00)?") : s) + ".*";
}
if (STEP === "phone") {
  output.phone = M === "us" ? "2085550" + String(Math.floor(500 + Math.random() * 400)) : "90000" + String(Math.floor(10000 + Math.random() * 89999));
}
if (STEP === "empty") {
  var full = P.cc + PHONE, cc = M === "us" ? "US" : "IN";
  var v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: cc });
  if (v.status !== 200) {  // the app's code was used: a new one (one per 30 s per number)
    var until = Date.now() + 31000;
    while (Date.now() < until) { /* wait */ }
    must(call("POST", API + "/auth/send-otp", null, { phone: full, country: cc }).status < 300, "send-otp");
    v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: cc });
  }
  must(v.status === 200, "phone sign-in " + v.status + " " + JSON.stringify(v.body).slice(0, 120));
  var tok = v.body.access_token;
  var o = call("GET", API + "/orders?limit=5", tok).body;
  must(((o && o.items) || o || []).length === 0, "orders " + JSON.stringify(o).slice(0, 100));
  must(call("GET", API + "/me/addresses", tok).body.length === 0, "addresses");
  var f = call("GET", API + "/me/favourites", tok).body;
  must(f.restaurants.length === 0 && f.items.length === 0, "favourites " + JSON.stringify(f).slice(0, 100));
  // R44: the test account goes again (the app's own Delete account), so a run leaves no test accounts
  must(call("DELETE", API + "/users/me", tok).status === 200, "deleting the test account");
}
var ptok = call("POST", API + "/auth/login", null, { email: P.partner, password: "BhojanGo123" }).body.access_token;
var rid = call("GET", API + "/restaurants?limit=100").body.items.filter(function (r) { return r.name === P.rest; })[0].id;
if (STEP === "setup") {
  var manage = call("GET", API + "/restaurants/" + rid + "/menu/manage", ptok).body;
  manage.items.forEach(function (i) { if (/^R4\d( |$)/.test(i.name)) call("DELETE", API + "/restaurants/" + rid + "/menu-items/" + i.id, ptok); });
  var tag = String(Math.floor(1000 + Math.random() * 8999));
  var h0 = Number(call("GET", API + "/restaurants/" + rid + "/availability").body.local_time.slice(11, 13));
  var pad = function (n) { return (n < 10 ? "0" : "") + n + ":00"; };
  var cat = manage.categories[0].id;
  var a = call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, { name: "R43 Aa " + tag, price: P.base, category: "R43", category_id: cat, spice_level: 2 });
  var b = call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, { name: "R43 Ab " + tag, price: P.base, category: "R43", category_id: cat,
    available_from: pad((h0 + 3) % 24), available_until: pad((h0 + 5) % 24) });
  must(a.status === 201 && b.status === 201, "dishes " + a.status + "/" + b.status);
  output.rid = rid; output.a = a.body.name; output.aid = a.body.id; output.b = b.body.name; output.bid = b.body.id;
  output.base = priceRe(P.base); output.next = priceRe(P.next);
}
if (STEP === "change") {
  must(call("PUT", API + "/restaurants/" + rid + "/menu-items/" + AID, ptok, { price: P.next }).status === 200, "price change");
  output.t0 = String(Date.now());
}
if (STEP === "elapsed") {
  var s = (Date.now() - Number(T0)) / 1000;
  console.log("R43_SECONDS=" + s.toFixed(1));
  output.seconds = s.toFixed(1);
  must(s <= 60, "the app showed the change " + s.toFixed(1) + " s after it was made (limit 60 s)");
}
if (STEP === "cleanup") {  // R44: every test dish on the restaurant ("R4x …"), pass or fail (the flows' onFlowComplete)
  call("GET", API + "/restaurants/" + rid + "/menu/manage", ptok).body.items.forEach(function (i) {
    if (/^R4\d( |$)/.test(i.name)) must(call("DELETE", API + "/restaurants/" + rid + "/menu-items/" + i.id, ptok).status === 204, "delete " + i.name);
  });
  call("GET", API + "/restaurants/" + rid + "/menu/manage", ptok).body.categories.forEach(function (c) {
    if (/^R4\d( |$)/.test(c.name)) must(call("DELETE", API + "/restaurants/" + rid + "/categories/" + c.id, ptok).status === 204, "delete " + c.name);
  });
}
if (STEP === "catsetup") {
  var cn = "R45 Brunch " + String(Math.floor(1000 + Math.random() * 8999));
  var cr = call("POST", API + "/restaurants/" + rid + "/categories", ptok, { name: cn });
  must(cr.status === 201, "category " + cr.status);
  var dr = call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, { name: "R45 Toast " + cn.slice(-4), price: P.base, category: cn, category_id: cr.body.id });
  must(dr.status === 201, "dish " + dr.status);
  output.rid = rid; output.cat = cn; output.catId = cr.body.id; output.dishId = dr.body.id;
}
if (STEP === "catdelete") {
  must(call("DELETE", API + "/restaurants/" + rid + "/menu-items/" + DISH_ID, ptok).status === 204, "delete the dish");
  must(call("DELETE", API + "/restaurants/" + rid + "/categories/" + CAT_ID, ptok).status === 204, "delete category");
  output.t0 = String(Date.now());
}

// R48: several dishes at once (the tablet's "Select dishes": POST /menu-items/bulk), then the app
function bulk(body) {
  var r = call("POST", API + "/restaurants/" + rid + "/menu-items/bulk", ptok, body);
  must(r.status === 200 && r.body.changed.length === body.item_ids.length, "bulk " + body.action + " " + r.status + " " + JSON.stringify(r.body).slice(0, 200));
  output.t0 = String(Date.now());
}
if (STEP === "bksetup") {
  var tb = String(Math.floor(1000 + Math.random() * 8999));
  var from = call("POST", API + "/restaurants/" + rid + "/categories", ptok, { name: "R48 Snacks " + tb });
  var to = call("POST", API + "/restaurants/" + rid + "/categories", ptok, { name: "R48 Specials " + tb });
  must(from.status === 201 && to.status === 201, "categories " + from.status + "/" + to.status);
  var ids = ["R48 Samosa " + tb, "R48 Tikki " + tb].map(function (n) {
    var d = call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, { name: n, price: P.base, category: from.body.name, category_id: from.body.id });
    must(d.status === 201, "dish " + d.status);
    return d.body.id;
  });
  output.rid = rid; output.from = from.body.name; output.to = to.body.name; output.toId = to.body.id; output.ids = ids.join(",");
  output.dish = "R48 Samosa " + tb;
}
if (STEP === "bkmove") bulk({ item_ids: IDS.split(","), action: "move", category_id: TO_ID });
if (STEP === "bkhide") bulk({ item_ids: IDS.split(","), action: "hide" });

// R46: category hours, on the restaurant's clock
var WEB = "http://localhost:3000", PAGE = M === "us" ? "/us/boise/boise-bowl-co-hyde-park" : "/in/hyderabad/spice-route-kitchen-madhapur";
function listed() {  // category names on customers' menu (the API the app and website read)
  return call("GET", API + "/restaurants/" + rid + "/menu").body.categories.map(function (c) { return c.name; });
}
function onWeb() { var r = http.request(WEB + PAGE, { method: "GET" }); must(r.status === 200, "website " + r.status); return r.body; }
function pad(n) { return (n < 10 ? "0" : "") + n + ":00"; }
if (STEP === "hrsetup") {
  var tg = String(Math.floor(1000 + Math.random() * 8999));
  var h0 = Number(call("GET", API + "/restaurants/" + rid + "/availability").body.local_time.slice(11, 13));
  var made = {};
  [["Breakfast", { available_from: pad((h0 + 2) % 24), available_until: pad((h0 + 3) % 24) }, true], ["Mains", null, true], ["Empty", null, false]].forEach(function (k) {
    var name = "R46 " + k[0] + " " + tg;
    var c = call("POST", API + "/restaurants/" + rid + "/categories", ptok, { name: name });
    must(c.status === 201, "category " + name);
    if (k[1]) must(call("PUT", API + "/restaurants/" + rid + "/categories/" + c.body.id, ptok, k[1]).status === 200, "hours");
    if (k[2]) must(call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, { name: "R46 " + k[0] + " dish " + tg, price: P.base, category: name, category_id: c.body.id }).status === 201, "dish");
    made[k[0]] = { name: name, id: c.body.id };
  });
  var names = listed(), page = onWeb();
  must(names.indexOf(made.Mains.name) >= 0 && names.indexOf(made.Breakfast.name) < 0, "customers' menu: " + names.join(", "));
  must(page.indexOf(made.Mains.name) >= 0, "the website doesn't show the all-day category");
  must(page.indexOf(made.Breakfast.name) < 0, "the website shows the category outside its hours");
  must(page.indexOf(made.Empty.name) < 0, "the website shows the empty category");
  output.rid = rid; output.bf = made.Breakfast.name; output.bfId = made.Breakfast.id; output.mains = made.Mains.name; output.empty = made.Empty.name;
  output.hours = pad((h0 + 2) % 24) + "-" + pad((h0 + 3) % 24);
}
if (STEP === "hrnow") {
  var h1 = Number(call("GET", API + "/restaurants/" + rid + "/availability").body.local_time.slice(11, 13));
  must(call("PUT", API + "/restaurants/" + rid + "/categories/" + BF_ID, ptok, { available_from: pad(h1), available_until: pad((h1 + 1) % 24) }).status === 200, "hours now");
  output.t0 = String(Date.now());
  output.hours = pad(h1) + "-" + pad((h1 + 1) % 24);
  must(listed().indexOf(BF) >= 0, "customers' menu doesn't list it inside its hours");
  var until = Date.now() + 60000;
  while (onWeb().indexOf(BF) < 0) { must(Date.now() < until, "the website doesn't show it inside its hours after 60 s"); var w = Date.now() + 2000; while (Date.now() < w) { /* wait */ } }
  console.log("R46_WEB_SECONDS=" + ((Date.now() - Number(output.t0)) / 1000).toFixed(1));
}

// R47: dish hours, and search finding only what the menu shows now
function items() {  // dish names on customers' menu
  var m = call("GET", API + "/restaurants/" + rid + "/menu").body;
  var out = m.uncategorized_items.map(function (i) { return i.name; });
  m.categories.forEach(function (c) { c.items.forEach(function (i) { out.push(i.name); }); });
  return out;
}
function dish(name, more) {
  var body = { name: name, price: P.base, category: "R47" };
  for (var k in (more || {})) body[k] = more[k];
  var r = call("POST", API + "/restaurants/" + rid + "/menu-items", ptok, body);
  must(r.status === 201, "dish " + name + " " + r.status);
  return r.body;
}
function hourNow() { return Number(call("GET", API + "/restaurants/" + rid + "/availability").body.local_time.slice(11, 13)); }
function found(q) {
  var r = call("GET", API + "/discover/search?q=" + encodeURIComponent(q) + "&lat=" + P.lat + "&lng=" + P.lng);
  must(r.status === 200, "search " + r.status);
  return r.body.dishes;
}
function names(list) { return list.map(function (d) { return d.name; }).sort().join(", "); }
if (STEP === "dhsetup") {
  var g = String(Math.floor(1000 + Math.random() * 8999)), h2 = hourNow();
  var cat0 = call("GET", API + "/restaurants/" + rid + "/menu/manage", ptok).body.categories.filter(function (c) { return c.is_active && !c.available_from; })[0];
  var plain = dish("R47 Plain " + g, { category: cat0.name, category_id: cat0.id });
  var timed = dish("R47 Timed " + g, { category: cat0.name, category_id: cat0.id, available_from: pad((h2 + 3) % 24), available_until: pad((h2 + 5) % 24) });
  var ls = items(), pg = onWeb();
  must(ls.indexOf(plain.name) >= 0 && ls.indexOf(timed.name) < 0, "customers' menu: " + ls.filter(function (n) { return /^R47/.test(n); }).join(", "));
  must(pg.indexOf(plain.name) >= 0 && pg.indexOf(timed.name) < 0, "the website shows the dish outside its hours (or not the all-day one)");
  output.rid = rid; output.plain = plain.name; output.timed = timed.name; output.timedId = timed.id;
  output.hours = pad((h2 + 3) % 24) + "-" + pad((h2 + 5) % 24);
}
if (STEP === "dhnow") {
  var h3 = hourNow();
  must(call("PUT", API + "/restaurants/" + rid + "/menu-items/" + TIMED_ID, ptok, { available_from: pad(h3), available_until: pad((h3 + 1) % 24) }).status === 200, "hours now");
  output.t0 = String(Date.now());
  output.hours = pad(h3) + "-" + pad((h3 + 1) % 24);
  must(items().indexOf(TIMED) >= 0, "customers' menu doesn't list it inside its hours");
  var until2 = Date.now() + 60000;
  while (onWeb().indexOf(TIMED) < 0) { must(Date.now() < until2, "the website doesn't show it inside its hours after 60 s"); var w2 = Date.now() + 2000; while (Date.now() < w2) { /* wait */ } }
  console.log("R47_WEB_SECONDS=" + ((Date.now() - Number(output.t0)) / 1000).toFixed(1));
}
if (STEP === "shsetup") {
  var tag = "Zq" + String(Math.floor(1000 + Math.random() * 8999)), h4 = hourNow();
  var later = { available_from: pad((h4 + 2) % 24), available_until: pad((h4 + 3) % 24) };
  var cats = {};
  ["Brunch", "Hidden"].forEach(function (k) {
    var c = call("POST", API + "/restaurants/" + rid + "/categories", ptok, { name: "R47 " + k + " " + tag });
    must(c.status === 201, "category " + k);
    cats[k] = c.body;
  });
  var d = {
    Plain: dish("R47 Plain " + tag),
    Timed: dish("R47 Timed " + tag, later),
    Brunchy: dish("R47 Brunchy " + tag, { category: cats.Brunch.name, category_id: cats.Brunch.id }),
    Tucked: dish("R47 Tucked " + tag, { category: cats.Hidden.name, category_id: cats.Hidden.id }),
    Gone: dish("R47 Gone " + tag), Shy: dish("R47 Shy " + tag), Deleted: dish("R47 Deleted " + tag),
  };
  must(call("PUT", API + "/restaurants/" + rid + "/categories/" + cats.Brunch.id, ptok, later).status === 200, "brunch hours");
  must(call("PUT", API + "/restaurants/" + rid + "/categories/" + cats.Hidden.id, ptok, { is_active: false }).status === 200, "hide category");
  must(call("PUT", API + "/restaurants/" + rid + "/menu-items/" + d.Gone.id + "/sold-out", ptok, { sold_out: true }).status === 200, "sold out");
  must(call("PUT", API + "/restaurants/" + rid + "/menu-items/" + d.Shy.id, ptok, { is_available: false }).status === 200, "hide dish");
  must(call("DELETE", API + "/restaurants/" + rid + "/menu-items/" + d.Deleted.id, ptok).status === 204, "delete dish");
  var f = found(tag);
  must(names(f) === ["R47 Gone " + tag, "R47 Plain " + tag].join(", "), "search finds " + names(f));
  must(f.filter(function (x) { return x.sold_out; }).map(function (x) { return x.name; }).join() === "R47 Gone " + tag, "sold_out flags");
  output.tag = tag; output.brunchId = cats.Brunch.id;
  for (var k2 in d) output[k2] = d[k2].id;
}
if (STEP === "shnow") {
  var h5 = hourNow(), around = { available_from: pad(h5), available_until: pad((h5 + 1) % 24) };
  must(call("PUT", API + "/restaurants/" + rid + "/menu-items/" + TIMED_ID, ptok, around).status === 200, "timed hours now");
  must(call("PUT", API + "/restaurants/" + rid + "/categories/" + BRUNCH_ID, ptok, around).status === 200, "brunch hours now");
  var f2 = found(TAG);
  must(names(f2) === ["R47 Brunchy ", "R47 Gone ", "R47 Plain ", "R47 Timed "].map(function (x) { return x + TAG; }).join(", "), "search finds " + names(f2));
  output.hours = around.available_from + "-" + around.available_until;
}
// R48: the market's restaurant, for a flow that opens it by link
if (STEP === "rid") output.rid = rid;
