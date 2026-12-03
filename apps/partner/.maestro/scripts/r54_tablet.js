// R54 (Maestro runScript, on the host): the kitchen tablet's new-order takeover, US or India (MARKET=us|in). Local stack.
//   order   the market's customer orders 2 of a dish from REST and pays (the test gateway): output.orderId
//   check   that order (ORDER) has STATUS (accepted/preparing for "accepted"; cancelled by the restaurant for "rejected")
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var P = M === "us" ? { cust: "customer3.boi@example.com", dish: "Teriyaki Chicken Bowl", drop: { lat: 43.6150, lng: -116.2023 },
                       addr: { street: "1 Main St", city: "Boise", state: "ID", zip: "83702", country: "US" }, method: "card" }
                   : { cust: "customer3.hyd@example.com", dish: "Veg Dum Biryani", drop: { lat: 17.4483, lng: 78.3915 },
                       addr: { street: "Flat 302", city: "Hyderabad", state: "Telangana", zip: "500081", country: "IN" }, method: "upi" };
function call(method, url, token, body, extra) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  if (extra) for (var k in extra) headers[k] = extra[k];
  var r = http.request(url, { method: method, headers: headers, body: body === undefined ? (method === "GET" ? undefined : "{}") : JSON.stringify(body) });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R54 check failed: " + why); }
function uuid4() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
    var r = Math.floor(Math.random() * 16);
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}
var tok = call("POST", API + "/auth/login", null, { email: P.cust, password: "BhojanGo123" }).body.access_token;
must(tok, "customer login");
if (STEP === "order") {
  var rest = call("GET", API + "/restaurants?limit=100").body.items.filter(function (r) { return r.name === REST; })[0];
  var item = null;
  call("GET", API + "/restaurants/" + rest.id + "/menu").body.categories.forEach(function (c) { c.items.forEach(function (i) { if (i.name === P.dish) item = i; }); });
  must(item, "dish " + P.dish);
  var cart = [{ menu_item_id: item.id, quantity: 2 }];
  var q = call("POST", API + "/pricing/quote", tok, { restaurant_id: rest.id, items: cart, deliver_to: P.drop });
  must(q.status === 200, "quote " + q.status);
  var o = call("POST", API + "/orders", tok, { restaurant_id: rest.id, items: cart, payment_method: P.method, quote_token: q.body.token,
    delivery_address: P.addr }, { "X-Idempotency-Key": uuid4() });
  must(o.status === 201, "order " + o.status + " " + JSON.stringify(o.body).slice(0, 120));
  var init = call("POST", API + "/payments/initiate", tok, { order_id: o.body.id, payment_method_type: P.method, interactive: true });
  must(init.status === 201, "initiate " + init.status);
  must(call("POST", "http://localhost:8001" + init.body.checkout.complete_path, tok, { outcome: "succeeded" }).status === 200, "pay");
  must(call("GET", API + "/orders/" + o.body.id, tok).body.status === "placed", "not placed");
  output.orderId = o.body.id;
} else {
  var s = call("GET", API + "/orders/" + ORDER, tok).body;
  var ok = STATUS === "accepted" ? (s.status === "accepted" || s.status === "preparing") : s.status === "cancelled";
  must(ok, "order " + ORDER + " is " + s.status + ", wanted " + STATUS);
  console.log("R54_TAKEOVER " + STATUS + " " + s.status);
}
