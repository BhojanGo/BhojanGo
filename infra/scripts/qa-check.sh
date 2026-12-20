#!/usr/bin/env bash
# Read-only check of AWS QA for both countries (no sign-in, nothing written; tools/target_guard.py's rule holds).
# Resolves the 8 QA hosts (qa., admin.qa., api.qa., rt.qa. on bhojango.com and in.bhojango.com) to the server's Elastic IP itself, so it works before the registrar's A records exist;
# -k until then (Caddy's own certificate, tls_fallback_internal), strict TLS once DNS_READY=true.
#   usage: qa-check.sh            prints one line per check, exits 1 if any failed
set -uo pipefail
REGION=us-west-2
IP=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
[ -n "$IP" ] && [ "$IP" != None ] || { echo "::error::no running QA server"; exit 1; }
K=-k; [ "${DNS_READY:-}" = true ] && K=
fail=0
get() {  # get <url> [json to POST] -> body in $BODY, status in $CODE
  local host; host=$(echo "$1" | sed -E 's#https://([^/]+).*#\1#')
  local data=(); [ -n "${2:-}" ] && data=(-H 'Content-Type: application/json' --data "$2")
  BODY=$(curl -sS $K --max-time 30 --resolve "$host:443:$IP" "${data[@]}" -w '\n%{http_code}' "$1" 2>&1); CODE=${BODY##*$'\n'}; BODY=${BODY%$'\n'*}
}
check() {  # check <name> <url> <expected status> [text the body must contain] [json to POST]
  get "$2" "${5:-}"
  if [ "$CODE" = "$3" ] && { [ -z "${4:-}" ] || grep -qF -- "$4" <<<"$BODY"; }; then echo "PASS $1 ($CODE)"
  else echo "FAIL $1: $2 -> $CODE $(head -c 200 <<<"$BODY" | tr '\n' ' ')"; fail=1; fi
}
# Each country's QA hosts end in its own suffix (config/markets.json "qa"): qa.bhojango.com, qa.in.bhojango.com.
for c in qa.bhojango.com:US:US-ID-BOI:IN:+919000000101:Boise qa.in.bhojango.com:IN:IN-TG-HYD:US:+12085550105:Hyderabad; do
  IFS=: read -r q C city other phone name <<<"$c"
  check "$C api ready"               "https://api.$q/health/ready" 200
  check "$C api is qa"               "https://api.$q/health" 200 "\"environment\":\"qa\""
  check "$C cities lists $name"      "https://api.$q/api/v1/markets/cities" 200 "$city"
  check "$C restaurants (seeded)"    "https://api.$q/api/v1/restaurants?limit=5" 200 '"items":[{'
  # Spec 03: the other country's sign-in code request is refused (409) before anything is sent.
  check "$C other country -> 409"    "https://api.$q/api/v1/auth/send-otp" 409 wrong_country "{\"phone\":\"$phone\",\"country\":\"$other\"}"
  check "$C realtime"                "https://rt.$q/health" 200
  check "$C website home"            "https://$q/" 200 BhojanGo
  check "$C website robots"          "https://$q/robots.txt" 200
  check "$C admin sign-in"           "https://admin.$q/login" 200
done
# Location routing (apps/web/src/lib/countryRoute.ts), from this runner's US address: an IN browser language goes on
# to the IN site; the country cookie (the header switch) keeps the visitor on the US site; a search bot never moves.
route() {  # route <name> <expected status> <expected Location prefix or ""> [curl options...]
  local name="$1" want="$2" loc="$3"; shift 3
  local out; out=$(curl -sS $K --max-time 30 --resolve "qa.bhojango.com:443:$IP" -o /dev/null -w '%{http_code} %{redirect_url}' "$@" https://qa.bhojango.com/cities 2>&1)
  if [ "${out%% *}" = "$want" ] && [[ "${out#* }" == "$loc"* ]]; then echo "PASS routing: $name ($out)"
  else echo "FAIL routing: $name: $out (want $want $loc)"; fail=1; fi
}
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36'
route "US visitor stays"              200 "" -A "$UA" -H 'Accept-Language: en-US,en;q=0.9'
route "IN language -> IN site"        302 "https://qa.in.bhojango.com/cities" -A "$UA" -H 'Accept-Language: en-IN,en;q=0.9'
route "cookie US overrides language"  200 "" -A "$UA" -H 'Accept-Language: en-IN' -b 'bg_country_qa=US'
route "bot never redirected"          200 "" -A 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)' -H 'Accept-Language: en-IN'
exit $fail
