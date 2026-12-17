# Image registries are not in this state (as SaaradhiGo, 16 Dec alignment): the release creates them before the
# apply with infra/scripts/ensure-registry.sh <region> bhojango (bhojango/<image>, immutable tags, scan on push,
# keep-last-10 lifecycle), then copies the digests that passed QA from bhojango-qa/* in us-west-2
# (infra/scripts/promote-images.sh). QA's role can neither read nor write bhojango/*. No registry replication:
# that is an account-wide setting and the account is shared with SaaradhiGo.
