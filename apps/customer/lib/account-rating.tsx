// "Rate this order" after delivery (the website's RateOrder): 1-5 stars and an
// optional comment -> POST /orders/{id}/rating. Once rated, "Your rating" is
// shown, with a change button until the API's editable_until (7 days).
import { Text, Button, color, Input, inZone, space, type, useI18n, size, touch } from "@bhojango/mobile-core";
import { useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { getRating, rateOrder, type Order, type Rating } from "./account";
import { LinkButton, Section, Stars, ui } from "./account-ui";
import { Icon } from "./icons";

export function RateOrder({ order }: { order: Order }) {
  const { t, date } = useI18n();
  // The order says whether it's rated (newer API); otherwise ask.
  const known = order.rating && order.rating.stars ? order.rating : null;
  const [rating, setRating] = useState<Rating | null | undefined>(known ?? (order.rated === false ? null : undefined));
  const [editing, setEditing] = useState(false);
  const [stars, setStars] = useState(0);
  const [delivery, setDelivery] = useState(0); // R86: the delivery partner's stars (delivery orders only)
  const rider = order.fulfillment !== "pickup";
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (rating !== undefined) return;
    let live = true;
    getRating(order.id).then((r) => live && setRating(r)).catch(() => live && setRating(null));
    return () => {
      live = false;
    };
  }, [order.id, rating]);

  if (rating === undefined) return null;

  // The API says whether it can still be changed (7 days after rating).
  const editable = !!rating && rating.editable;

  if (rating && !editing) {
    return (
      <Section title={t("rating.your_rating")} testID="your-rating">
        <View accessible accessibilityLabel={t("rating.stars", { count: rating.stars })}>
          <Stars value={rating.stars} />
        </View>
        {rating.delivery_stars ? (
          <View accessible accessibilityLabel={`${t("rating.delivery_label")}: ${t("rating.stars", { count: rating.delivery_stars })}`} testID="your-delivery-rating">
            <Text style={ui.small}>{t("rating.delivery_label")}</Text>
            <Stars value={rating.delivery_stars} />
          </View>
        ) : null}
        {rating.comment ? <Text testID="your-rating-comment" style={[type.body, { color: color.muted }]}>“{rating.comment}”</Text> : null}
        <Text style={ui.small}>{t("rating.thanks")}</Text>
        {editable ? (
          <>
            <Text style={ui.small}>{t("app.rating.until", { date: date(rating.editable_until, { weekday: "short", ...inZone(order.time_zone) }) })}</Text>
            <LinkButton testID="change-rating" title={t("app.rating.change")}
              onPress={() => { setStars(rating.stars); setDelivery(rating.delivery_stars ?? 0); setComment(rating.comment ?? ""); setError(null); setEditing(true); }} />
          </>
        ) : null}
      </Section>
    );
  }

  async function submit() {
    if (!stars) return;
    setBusy(true);
    setError(null);
    try {
      setRating(await rateOrder(order.id, stars, comment, rider ? delivery : 0));
      setEditing(false);
    } catch {
      setError(t("rating.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title={t("rating.title")} note={t(order.fulfillment === "pickup" ? "rating.sub_pickup" : "rating.sub")} testID="rate-order">
      <StarPick label={t("rating.stars_label")} id="star" value={stars} onPick={setStars} />
      {rider && stars > 0 ? (
        <>
          <Text style={[type.label, { color: color.kohl }]}>{t("rating.delivery_label")}</Text>
          <StarPick label={t("rating.delivery_label")} id="delivery-star" value={delivery} onPick={setDelivery} />
        </>
      ) : null}
      {stars > 0 ? (
        <>
          <Input testID="rating-comment" label={t("rating.comment")} placeholder={t("rating.comment_placeholder")} value={comment}
            onChangeText={setComment} maxLength={500} multiline />
          <Button testID="send-rating" title={busy ? t("rating.saving") : t("rating.submit")} loading={busy} onPress={submit} />
        </>
      ) : null}
      {editing ? <LinkButton title={t("common.cancel")} onPress={() => setEditing(false)} /> : null}
      {error ? <Text accessibilityRole="alert" style={[type.label, { color: color.chili }]}>{error}</Text> : null}
    </Section>
  );
}

function StarPick({ label, id, value, onPick }: { label: string; id: string; value: number; onPick: (n: number) => void }) {
  const { t } = useI18n();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={{ flexDirection: "row", flexWrap: "wrap", gap: space[1] }}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Pressable key={n} testID={`${id}-${n}`} accessibilityRole="radio" accessibilityState={{ checked: value === n }}
          accessibilityLabel={t("rating.stars", { count: n })} onPress={() => onPick(n)} hitSlop={4}
          style={{ width: touch.min, height: touch.min, alignItems: "center", justifyContent: "center" }}>
          <Icon name="star" size={size.iconXl} stroke={n <= value ? color.kesar : color.lineStrong} fill={n <= value ? color.kesar : "none"} />
        </Pressable>
      ))}
    </View>
  );
}
