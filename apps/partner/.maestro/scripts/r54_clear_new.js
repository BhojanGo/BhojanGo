// R54: a new order now takes over the whole tablet, so a flow that expects an empty board first clears new orders
// left on its restaurant (REST, default Spice Route Kitchen) by an earlier try: rejected through the API, as the
// tablet's Reject does. Local stack only.
var API = "http://localhost:8001/api/v1";
var NAME = (typeof REST !== "undefined" && REST) ? REST : "Spice Route Kitchen";
var EMAILS = { "Spice Route Kitchen": "partner.hyd@example.com", "Boise Bowl Co.": "partner.boi@example.com" };
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
var tok = call("POST", API + "/auth/login", null, { email: EMAILS[NAME] || "partner.hyd@example.com", password: "BhojanGo123" }).body.access_token;
var rest = call("GET", API + "/restaurants?limit=100").body.items.filter(function (r) { return r.name === NAME; })[0];
var board = call("GET", API + "/orders/restaurant/" + rest.id + "?limit=50", tok).body;
var cleared = 0;
((board && board.items) || []).forEach(function (o) {
  if (o.status === "placed") {
    call("POST", API + "/orders/" + o.id + "/cancel", tok, { reason: "restaurant_cancelled", note: "Cleared before a test" });
    cleared++;
  }
});
console.log("R54_CLEARED " + NAME + " " + cleared);
