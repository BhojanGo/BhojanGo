// R54 (Maestro runScript, on the host): the first-name question after a new customer's code. Local stack only.
//   phone   a brand-new phone number (the local stack answers 123456): output.phone
//   named   that customer's account has full_name NAME and needs_name false; then the account is deleted
//   skipped that customer's account has no name ("", never "BhojanGo customer") and needs_name false; then deleted
var API = "http://localhost:8001/api/v1";
var M = (typeof MARKET !== "undefined" && MARKET) || "in";
var CC = M === "us" ? "+1" : "+91";
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var r = http.request(url, { method: method, headers: headers, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: r.body && (r.body.charAt(0) === "{" || r.body.charAt(0) === "[") ? json(r.body) : r.body };
}
function must(cond, why) { if (!cond) throw new Error("R54 check failed: " + why); }
if (STEP === "phone") {
  output.phone = M === "us" ? "2085550" + String(Math.floor(500 + Math.random() * 400)) : "90000" + String(Math.floor(10000 + Math.random() * 89999));
} else {
  var full = CC + PHONE, cc = M === "us" ? "US" : "IN";
  var v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: cc });
  if (v.status !== 200) {  // the app's code was used: a new one (one per 30 s per number)
    var until = Date.now() + 31000;
    while (Date.now() < until) { /* wait */ }
    must(call("POST", API + "/auth/send-otp", null, { phone: full, country: cc }).status < 300, "send-otp");
    v = call("POST", API + "/auth/phone", null, { phone: full, otp: "123456", country: cc });
  }
  must(v.status === 200, "phone sign-in " + v.status);
  var tok = v.body.access_token;
  var me = call("GET", API + "/users/me", tok).body;
  if (STEP === "named") must(me.full_name === NAME && me.needs_name === false, "named: " + JSON.stringify([me.full_name, me.needs_name]));
  if (STEP === "skipped") must(me.full_name === "" && me.needs_name === false, "skipped: " + JSON.stringify([me.full_name, me.needs_name]));
  output.r54 = "R54_NAME " + STEP + " " + JSON.stringify(me.full_name) + " needs_name=" + me.needs_name;
  console.log(output.r54);
  must(call("DELETE", API + "/users/me", tok).status === 200, "deleting the test account");
}
