#!/usr/bin/env bash
# Read-only check of AWS QA for both countries (no sign-in, nothing written; tools/target_guard.py's rule holds).
# Resolves the 8 QA hosts to the server's Elastic IP itself, so it works before the registrar's A records exist;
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
get() {  # get <url> -> body in $BODY, status in $CODE
  local host; host=$(echo "$1" | sed -E 's#https://([^/]+).*#\1#')
  BODY=$(curl -sS $K --max-time 30 --resolve "$host:443:$IP" -w '\n%{http_code}' "$1" 2>&1); CODE=${BODY##*$'\n'}; BODY=${BODY%$'\n'*}
}
check() {  # check <name> <url> <expected status> [text the body must contain]
  get "$2"
  if [ "$CODE" = "$3" ] && { [ -z "${4:-}" ] || grep -qF -- "$4" <<<"$BODY"; }; then echo "PASS $1 ($CODE)"
  else echo "FAIL $1: $2 -> $CODE $(head -c 200 <<<"$BODY" | tr '\n' ' ')"; fail=1; fi
}
for c in com:US:US-ID-BOI:IN-TG-HYD:Boise in:IN:IN-TG-HYD:US-ID-BOI:Hyderabad; do
  IFS=: read -r tld C city other name <<<"$c"
  d=bhojango.$tld
  check "$C api ready"               "https://api.qa.$d/health/ready" 200
  check "$C api is qa"               "https://api.qa.$d/health" 200 "\"environment\":\"qa\""
  check "$C cities lists $name"      "https://api.qa.$d/api/v1/markets/cities" 200 "$city"
  check "$C restaurants (seeded)"    "https://api.qa.$d/api/v1/restaurants?limit=5" 200 '"items":[{'
  check "$C other country -> 409"    "https://api.qa.$d/api/v1/markets/cities/$other" 409 wrong_country
  check "$C realtime"                "https://rt.qa.$d/health" 200
  check "$C website home"            "https://qa.$d/" 200 BhojanGo
  check "$C website robots"          "https://qa.$d/robots.txt" 200
  check "$C admin sign-in"           "https://admin.qa.$d/login" 200
done
exit $fail
