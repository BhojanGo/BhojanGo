// R55 (Maestro runScript on the host): the demo partner's restaurants (GET /restaurants/mine, signed in with the
// partner's phone), A–Z as the tablet sorts them: output.first, output.second, output.third. Throws unless the flow's
// FIRST is the first one.
var API = "http://localhost:8001/api/v1";
var phone = COUNTRY === "US" ? "+12085550910" : "+919000000910";
function call(method, url, token, body) {
  var headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  var opts = { headers: headers };
  if (body !== undefined) opts.body = JSON.stringify(body);
  var r = method === "GET" ? http.get(url, opts) : http.post(url, opts);
  return { status: r.status, body: r.body ? json(r.body) : null };
}
var v = call("POST", API + "/auth/phone", null, { phone: phone, otp: "123456", country: COUNTRY });
if (v.status !== 200) {
  var until = Date.now() + 31000;
  while (Date.now() < until) { /* one code per 30 s per number */ }
  call("POST", API + "/auth/send-otp", null, { phone: phone, country: COUNTRY });
  v = call("POST", API + "/auth/phone", null, { phone: phone, otp: "123456", country: COUNTRY });
}
if (v.status !== 200) throw new Error("sign-in " + v.status);
var names = call("GET", API + "/restaurants/mine", v.body.access_token).body.map(function (r) { return r.name; });
var fold = function (s) { return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); };
names.sort(function (a, b) { return fold(a) < fold(b) ? -1 : fold(a) > fold(b) ? 1 : 0; });
// as Maestro regexes: metacharacters escaped, non-ASCII as "." (Maestro on Windows mangles it)
var re = function (n) { return n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/[^ -~]/g, "."); };
if (!new RegExp("^" + FIRST + "$").test(names[0])) throw new Error("A-Z first is " + names[0] + ", the flow expects " + FIRST);
output.first = re(names[0]);
output.second = re(names[1]);
output.third = re(names[2]);
console.log("R55_KITCHENS " + COUNTRY + " " + names.length + ": " + names.slice(0, 4).join(" | "));
