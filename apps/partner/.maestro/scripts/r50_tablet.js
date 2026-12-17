// R50 (Maestro runScript, on the host): the restaurant app's round 50 screens checked against the API, US or India
// (MARKET=us|in). Local stack only. Throws on a mismatch.
//   week  GET /restaurants/{id}/week-so-far: each breakdown line as the tablet shows it (output.food_sales,
//         output.card_fees, output.refunds, output.disputes, output.carried_in, output.total, output.to_pay:
//         "$12.34", "− $29.00", "₹1,234.00"), after checking the lines add up to the amount
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var P = M === "us" ? { email: "partner.boi@example.com", rest: "Boise Bowl Co.", cur: "$" }
                   : { email: "partner.hyd@example.com", rest: "Spice Route Kitchen", cur: "₹" };
function call(method, url, token) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R50 check failed: " + why); }
function money(v) {
  var n = Math.abs(Number(v)), parts = n.toFixed(2).split("."), x = parts[0], digits;
  if (M === "in") {  // Indian grouping: 1,23,456.00
    var last3 = x.slice(-3), rest = x.slice(0, -3);
    digits = (rest ? rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," : "") + last3 + "." + parts[1];
  } else {
    digits = x.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "." + parts[1];
  }
  return (Number(v) < 0 ? "− " : "") + P.cur + digits;
}
var tok = (function () {
  var r = http.request(API + "/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: P.email, password: "BhojanGo123" }) });
  must(r.status === 200, "login " + P.email + " -> " + r.status);
  return json(r.body).access_token;
})();
var rid = call("GET", API + "/restaurants?limit=100").body.items.filter(function (r) { return r.name === P.rest; })[0].id;
if (STEP === "week") {
  var w = call("GET", API + "/restaurants/" + rid + "/week-so-far", tok);
  must(w.status === 200, "week-so-far -> " + w.status);
  var cents = 0, total = null;
  w.body.breakdown.forEach(function (l) {
    output[l.code] = money(l.amount);
    if (l.code === "total") total = Math.round(Number(l.amount) * 100); else cents += Math.round(Number(l.amount) * 100);
  });
  must(total === cents, "the lines add up to " + cents + ", the total is " + total);
  must(total === Math.round(Number(w.body.amount) * 100), "total " + total + " = amount " + w.body.amount);
  must(Number(w.body.to_pay) === Math.max(0, total / 100), "to_pay is the total, or 0 below zero");
  output.to_pay = money(w.body.to_pay);
  output.lines = String(w.body.breakdown.length);
  output.codes = w.body.breakdown.map(function (l) { return l.code; }).join(" ");
}
