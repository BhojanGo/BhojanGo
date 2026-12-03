// R55 (the r54 review, Maestro runScript on the host): what the trip just delivered paid, from the API the app reads
// (GET /finance/earnings/me: today's newest line). output.trip_re: "This trip paid <total>" as the Delivered screen must
// show it; output.parts_re: "<delivery pay> delivery pay + <tip> tip" (delivery pay = total - tip).
var API = "http://localhost:8001/api/v1";
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var opts = { headers: headers };
  if (body !== undefined) opts.body = JSON.stringify(body);
  var r = method === "GET" ? http.get(url, opts) : http.post(url, opts);
  return { status: r.status, body: r.body ? json(r.body) : null };
}
function money(n) { return Number(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",").replace(/\./g, "[.]"); }
var tok = call("POST", API + "/auth/login", null, { email: RIDER || "rider1.hyd@example.com", password: "BhojanGo123" }).body.access_token;
var w = call("GET", API + "/finance/earnings/me", tok).body;
var lines = ((w.today && w.today.lines) || []).slice().sort(function (a, b) { return a.delivered_at < b.delivered_at ? 1 : -1; });
if (!lines.length) throw new Error("no trip today");
var l = lines[0];
var tip = Number(l.tip || 0), fee = Number(l.total) - tip;
output.trip_re = "This trip paid .*" + money(l.total);
output.parts_re = ".*" + money(fee) + " delivery pay [+] .*" + money(tip) + " tip";
console.log("R55_TRIP " + l.order_id + " total " + l.total + " fee " + fee + " tip " + tip);
