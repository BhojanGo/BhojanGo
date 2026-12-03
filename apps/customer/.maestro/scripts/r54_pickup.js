// R54 (Maestro runScript, on the host): the pickup payment in the customer app (MARKET=us|in). Local stack only.
//   rid     the market's pickup restaurant's id: output.rid
//   check   the signed-in customer's (PHONE) newest order is a paid pickup order from it (placed or later)
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var P = M === "us" ? { rest: "Boise Bowl Co.", cc: "+1", country: "US" } : { rest: "Spice Route Kitchen", cc: "+91", country: "IN" };
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R54 check failed: " + why); }
var rest = call("GET", API + "/restaurants?limit=100").body.items.filter(function (r) { return r.name === P.rest; })[0];
must(rest, P.rest);
if (STEP === "rid") {
  output.rid = rest.id;
} else {
  var full = P.cc + PHONE;
  var v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: P.country });
  if (v.status !== 200) {
    var until = Date.now() + 31000;
    while (Date.now() < until) { /* one code per 30 s per number */ }
    must(call("POST", API + "/auth/send-otp", null, { phone: full, country: P.country }).status < 300, "send-otp");
    v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: P.country });
  }
  must(v.status === 200, "sign-in " + v.status);
  var o = (call("GET", API + "/orders?limit=5", v.body.access_token).body.items || [])[0];
  must(o && o.restaurant_id === rest.id && o.fulfillment === "pickup", "newest order " + JSON.stringify(o && [o.restaurant_id, o.fulfillment]));
  must(["placed", "accepted", "preparing", "almost_ready", "ready", "delivered"].indexOf(o.status) >= 0, "not paid: " + o.status);
  console.log("R54_PICKUP " + M + " " + o.id + " " + o.status);
}
