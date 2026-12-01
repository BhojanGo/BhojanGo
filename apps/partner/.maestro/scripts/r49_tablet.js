// R49 (Maestro runScript, on the host): the restaurant app's round 49 screens checked against the API, US or India
// (MARKET=us|in). Local stack only. Each STEP throws on a mismatch.
//   week    output.week = this week's payout so far as the tablet shows it (GET /restaurants/{id}/week-so-far: to_pay,
//           in the market's money: "$12.34" / "₹1,234.00"), output.final = "false"
//   hours   the restaurant's weekly hours before the flow into output.r49orig, then 11:00-22:00 every day (the runner
//           opens every restaurant all day, and a dish can't be served outside that)
//   restore ORIG (the hours before) put back
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var P = M === "us" ? { email: "partner.boi@example.com", rest: "Boise Bowl Co.", cur: "$", locale: "en-US" }
                   : { email: "partner.hyd@example.com", rest: "Spice Route Kitchen", cur: "₹", locale: "en-IN" };
function call(method, url, token) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R49 check failed: " + why); }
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
  must(w.body.final === false, "week so far must say it isn't final");
  var n = Number(w.body.to_pay);
  var digits = n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  if (M === "in") {  // Indian grouping: 1,23,456.00
    var parts = n.toFixed(2).split("."), x = parts[0], last3 = x.slice(-3), rest = x.slice(0, -3);
    digits = (rest ? rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," : "") + last3 + "." + parts[1];
  }
  output.week = P.cur + digits;
  output.final = "false";
}
function put(url, token, body) {
  var r = http.request(url, { method: "PUT", headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: JSON.stringify(body) });
  return r.status;
}
if (STEP === "hours") {
  output.r49orig = JSON.stringify(call("GET", API + "/restaurants/" + rid + "/hours").body.weekly);
  var week = [0, 1, 2, 3, 4, 5, 6].map(function (d) { return { weekday: d, opens: "11:00", closes: "22:00" }; });
  must(put(API + "/restaurants/" + rid + "/hours", tok, { weekly: week }) === 200, "set hours 11:00-22:00");
}
if (STEP === "restore") {
  must(put(API + "/restaurants/" + rid + "/hours", tok, { weekly: JSON.parse(ORIG) }) === 200, "restore hours");
}
