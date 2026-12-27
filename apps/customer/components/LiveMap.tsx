// The live map on tracking, as the website's LiveMap: MapLibre (native) over
// OpenFreeMap's free vector tiles (no key, no account), © OpenStreetMap
// contributors shown on the map. Markers for the kitchen, home and the delivery
// partner; where the partner has been on this leg drawn solid (after pickup from
// the kitchen on: lib/route.ts, the website's code), a dashed line on to the next
// stop. The partner's marker moves on every location_update from the tracking socket.
//
// MapLibre is native code: an APK built before it was added (Metro + an older
// dev build) has no MLRN modules, and importing the package would throw. So it
// is loaded only when its native module is there; otherwise (or if the style
// can't load) the route is drawn on a plain ground as before.
import { allInside, fitCamera, fitPadding, fitPoints, MapPins, mapShowsId, roadRoute, Text, uncovered, color, space, type, size, type LngLatBounds } from "@bhojango/mobile-core";
import { useEffect, useMemo, useRef, useState } from "react";
import { Linking, TurboModuleRegistry, View, type StyleProp, type ViewStyle } from "react-native";
import Svg, { Circle, Path, Polyline, Rect } from "react-native-svg";

import { type Pt } from "../lib/contract";
import { GLIDE_MS, glidePoint, shouldSnap } from "../lib/glide";
import { routeLines } from "../lib/route";

type MapLibre = typeof import("@maplibre/maplibre-react-native");

const STYLE = "https://tiles.openfreemap.org/styles/liberty";
// The tiles' credits; OSM's own wording first (a legal notice, the same in every language).
const ATTRIBUTION = "© OpenStreetMap contributors · OpenMapTiles · OpenFreeMap";
const COPYRIGHT = "https://www.openstreetmap.org/copyright";

let loaded: MapLibre | null | undefined;
/** The MapLibre module, or null when this build has no MapLibre native code. */
export function mapLibre(): MapLibre | null {
  if (loaded !== undefined) return loaded;
  try {
    loaded = TurboModuleRegistry.get("MLRNMapViewModule")
      ? // eslint-disable-next-line @typescript-eslint/no-require-imports -- loaded only when the native module exists
        (require("@maplibre/maplibre-react-native") as MapLibre)
      : null;
  } catch {
    loaded = null;
  }
  return loaded;
}

export interface LiveMapProps {
  pickup: Pt | null;
  dropoff: Pt | null;
  rider: Pt | null;
  trail: Pt[];
  /** Where the partner goes next: the kitchen before pickup, home after; null when finished. */
  leg: "kitchen" | "home" | null;
  labels: { map: string; kitchen: string; home: string; rider: string };
  height: number;
  /** Room at the bottom covered by the sheet, so the markers stay in view. */
  coverBottom?: number;
  /** Room at the top taken by the status bar and the floating back button. */
  coverTop?: number;
  /** R68: the credit in the top band beside the back button (a phone: at its foot it sat on the pins above the sheet). */
  creditTop?: { top: number; left: number } | null;
  style?: StyleProp<ViewStyle>;
}

const ll = (p: Pt): [number, number] => [p[1], p[0]];

function line(points: Pt[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: points.length > 1 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: points.map(ll) } }] : [],
  };
}

// R68: the credit in a phone's top band stays two lines at most (at text 2.0 it grew to four over the pins)
const CREDIT_FONT_SCALE = 1.15;

export function LiveMap(props: LiveMapProps) {
  const ML = mapLibre();
  const [failed, setFailed] = useState(false);
  return (
    <View testID="track-map" accessibilityLabel={props.labels.map} style={[{ height: props.height, backgroundColor: color.mapGround }, props.style]}>
      {ML && !failed ? <NativeMap ML={ML} {...props} onFail={() => setFailed(true)} /> : <DrawnMap {...props} />}
    </View>
  );
}

/** R59: the position to draw: glides from the last drawn point to each new fix (about 25 frames a second). */
function useGlide(target: Pt | null | undefined): Pt | null {
  const lat = target?.[0], lng = target?.[1];
  const [pos, setPos] = useState<Pt | null>(target ?? null);
  const drawn = useRef<Pt | null>(target ?? null);
  useEffect(() => {
    if (lat == null || lng == null) {
      drawn.current = null;
      const id = requestAnimationFrame(() => setPos(null));
      return () => cancelAnimationFrame(id);
    }
    const to: Pt = [lat, lng];
    const from = drawn.current;
    if (shouldSnap(from, to) || !from) {
      drawn.current = to;
      const id = requestAnimationFrame(() => setPos(to));
      return () => cancelAnimationFrame(id);
    }
    const started = Date.now();
    let id = 0, lastDraw = 0;
    const step = () => {
      const now = Date.now();
      const k = (now - started) / GLIDE_MS;
      if (k >= 1 || now - lastDraw >= 40) {
        const p = glidePoint(from, to, k);
        drawn.current = p;
        lastDraw = now;
        setPos(p);
      }
      if (k < 1) id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [lat, lng]);
  return pos;
}

function NativeMap({ ML, pickup, dropoff, rider, trail, leg, labels, coverBottom = 0, coverTop = 0, creditTop = null, onFail }: LiveMapProps & { ML: MapLibre; onFail: () => void }) {
  const { Map, Camera, GeoJSONSource, Layer, Marker } = ML;
  const glided = useGlide(rider);
  const route = useMemo(() => routeLines({ pickup, dropoff, rider, trail, leg }), [pickup, dropoff, rider, trail, leg]);
  // R67: the way still to go follows the roads when a routing server is set (mobile-core roads.ts, as the rider's map), else the
  // straight line as before.
  const road = useRoad(route.ahead[0], route.ahead[1]);
  // R67: fitted to what matters now: before pickup the kitchen and the partner, after it the partner and home (with no partner
  // yet, the kitchen and home). The same camera until those change (not on every step, so panning isn't undone).
  const pts = useMemo(() => {
    const stops = leg === "kitchen" ? [pickup] : leg === "home" ? [dropoff] : [pickup, dropoff];
    return rider ? fitPoints(stops, rider) : fitPoints([pickup, dropoff]);
  }, [leg, pickup, dropoff, rider]);
  const [size2, setSize2] = useState({ w: 0, h: 0 });
  const fitKey = JSON.stringify([pts.map((p) => [p[0].toFixed(4), p[1].toFixed(4)]), leg, coverTop, coverBottom, size2]);
  const camera = useMemo(() => {
    // a plain centre and zoom worked out here (mobile-core fitCamera): MapLibre's bounds-with-padding left pins under the sheet
    // or out of view
    const padding = fitPadding({ top: 40 + coverTop, right: 48, bottom: 48 + coverBottom, left: 48 }, size2.h, size2.w);
    const cam = fitCamera(pts, size2.w, size2.h, padding);
    return cam ? { ...cam, duration: 600 } : { zoom: 1 };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey]);
  const done = useMemo(() => line(route.done), [route.done]);
  const ahead = useMemo(() => line(road && route.ahead[0] ? [route.ahead[0], ...road] : route.ahead), [route.ahead, road]);
  // R67: what the map drew, for the screen pipeline (tools/mobile/map_check.py): the pins laid out, a route, the places in view
  const [laid, setLaid] = useState<Record<string, boolean>>({});
  const [view, setView] = useState<LngLatBounds | null>(null);
  const pin = (k: string) => () => setLaid((l) => (l[k] ? l : { ...l, [k]: true }));
  const shown = [pickup && laid.kitchen ? "kitchen" : null, dropoff && laid.home ? "home" : null, rider && glided && laid.rider ? "rider" : null]
    .filter((x): x is string => !!x);
  // every place inside the part of the map that is seen (not under the back button's band or the sheet's edge)
  const fit = pts.length > 0 && allInside(uncovered(view, size2.h, size2.w, { top: coverTop, right: 0, bottom: coverBottom, left: 0 }), pts);

  return (
    <View testID="live-map" style={{ flex: 1 }} onLayout={(e) => setSize2({ w: Math.round(e.nativeEvent.layout.width), h: Math.round(e.nativeEvent.layout.height) })}>
      <Map
        style={{ flex: 1 }}
        mapStyle={STYLE}
        attribution={false}
        logo={false}
        compass={false}
        touchRotate={false}
        touchPitch={false}
        onDidFailLoadingMap={onFail}
        onRegionDidChange={(e) => setView(e.nativeEvent.bounds)}
      >
        <Camera {...camera} maxZoom={16} />
        <GeoJSONSource id="done" data={done}>
          <Layer id="done" type="line" layout={{ "line-cap": "round", "line-join": "round" }} paint={{ "line-color": color.peacock, "line-width": 5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="ahead" data={ahead}>
          <Layer id="ahead" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
            paint={{ "line-color": color.peacockDeep, "line-width": 4, "line-opacity": 0.75 }} />
        </GeoJSONSource>
        {pickup ? (
          <Marker id="kitchen" lngLat={ll(pickup)} anchor="center">
            <View testID="map-kitchen" collapsable={false} onLayout={pin("kitchen")} accessibilityLabel={labels.kitchen}><KitchenPin /></View>
          </Marker>
        ) : null}
        {dropoff ? (
          <Marker id="home" lngLat={ll(dropoff)} anchor="center">
            <View testID="map-home" collapsable={false} onLayout={pin("home")} accessibilityLabel={labels.home}><HomePin /></View>
          </Marker>
        ) : null}
        {rider && glided ? (
          <Marker id="rider" lngLat={ll(glided)} anchor="center">
            <View testID="map-rider" collapsable={false} onLayout={pin("rider")} accessibilityLabel={labels.rider}><RiderPin /></View>
          </Marker>
        ) : null}
      </Map>
      <View testID={mapShowsId(shown, route.done.length > 1 || route.ahead.length > 1, fit)} collapsable={false} pointerEvents="none"
        style={{ position: "absolute", left: 0, top: 0, width: size.hair, height: size.hair }} />
      <MapPins bounds={view} width={size2.w} height={size2.h} pins={{ kitchen: pickup, home: dropoff, rider: rider && glided ? glided : null }} />
      <Text
        testID="map-attribution"
        accessibilityRole="link"
        onPress={() => void Linking.openURL(COPYRIGHT).catch(() => undefined)}
        maxFontSizeMultiplier={creditTop ? CREDIT_FONT_SCALE : undefined}
        style={[type.small, {
          // bottom right, just above the sheet: clear of the back button and the status bar
          // (a map's credit sits at its foot); readable size, not the uppercase caption. R68: on a phone in the top band.
          position: "absolute", right: 8, maxWidth: "80%", color: color.kohl, textAlign: "right",
          ...(creditTop ? { top: creditTop.top, left: creditTop.left, maxWidth: undefined } : { bottom: coverBottom + 8 }),
          backgroundColor: `${color.white}D9`, paddingHorizontal: space[2], paddingVertical: space[1], borderRadius: space[1], overflow: "hidden",
        }]}
      >
        {ATTRIBUTION}
      </Text>
    </View>
  );
}

/** R67: the road route between two places (null until it arrives, or with no routing server: the straight line stays). */
function useRoad(a: Pt | undefined, b: Pt | undefined): Pt[] | null {
  const [road, setRoad] = useState<Pt[] | null>(null);
  const k = a && b ? `${a[0].toFixed(3)},${a[1].toFixed(3)},${b[0].toFixed(4)},${b[1].toFixed(4)}` : null;
  useEffect(() => {
    if (!k || !a || !b) return;
    let live = true;
    void roadRoute(a, b).then((r) => live && setRoad(r));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [k]);
  return k ? road : null;
}

function KitchenPin() {
  return (
    <Svg width={size.marker} height={size.marker} viewBox="-18 -18 36 36">
      <Circle r={16} fill={color.white} stroke={color.kohl} strokeWidth={3} />
      <Path d="M-5 -8v16M-8 -8v5a3 3 0 0 0 6 0v-5M5 -8c-3 2-3 7 0 9v7" stroke={color.kohl} strokeWidth={2.4} fill="none" strokeLinecap="round" />
    </Svg>
  );
}

function HomePin() {
  return (
    <Svg width={size.marker} height={size.marker} viewBox="-19 -19 38 38">
      <Circle r={17} fill={color.peacock} stroke={color.white} strokeWidth={3} />
      <Path d="M-8 1 0-7 8 1v8h-16z" fill={color.white} />
    </Svg>
  );
}

function RiderPin() {
  return (
    <Svg width={size.avatarLg} height={size.avatarLg} viewBox="-26 -26 52 52">
      <Circle r={24} fill={color.plate} fillOpacity={0.9} />
      <Circle r={14} fill={color.kesarBright} stroke={color.white} strokeWidth={3} />
    </Svg>
  );
}

/** No MapLibre in this build (or no tiles): the route drawn over a plain ground. */
function DrawnMap({ pickup, dropoff, rider, trail, leg, labels, height }: LiveMapProps) {
  const { done, ahead } = routeLines({ pickup, dropoff, rider, trail, leg });
  const pts = [pickup, dropoff, rider, ...done].filter(Boolean) as Pt[];
  const W = 390, H = height, pad = 60;
  if (pts.length === 0) return <View testID="drawn-map" style={{ flex: 1 }} />;
  const lats = pts.map((p) => p[0]), lngs = pts.map((p) => p[1]);
  const [minLat, maxLat, minLng, maxLng] = [Math.min(...lats), Math.max(...lats), Math.min(...lngs), Math.max(...lngs)];
  const span = Math.max(maxLat - minLat, maxLng - minLng, 0.004);
  const xy = (p: Pt): [number, number] => [pad + ((p[1] - minLng) / span) * (W - 2 * pad), H - pad - ((p[0] - minLat) / span) * (H - 2 * pad)];
  const drawn = [pickup ? "kitchen" : null, dropoff ? "home" : null, rider ? "rider" : null].filter((x): x is string => !!x);
  return (
    <>
    <View testID={mapShowsId(drawn, done.length > 1 || ahead.length > 1, true)} collapsable={false} pointerEvents="none"
      style={{ position: "absolute", left: 0, top: 0, width: size.hair, height: size.hair }} />
    <Svg testID="drawn-map" width="100%" height={H} viewBox={`0 0 ${W} ${H}`}>
      <Rect width={W} height={H} fill={color.mapGround} />
      {[80, 160, 240, 320].map((y) => <Path key={y} d={`M0 ${y} H${W}`} stroke={color.line} strokeWidth={10} />)}
      {[70, 190, 310].map((x) => <Path key={x} d={`M${x} 0 V${H}`} stroke={color.line} strokeWidth={10} />)}
      {ahead.length === 2 ? <Path d={`M${xy(ahead[0]!).join(" ")} L${xy(ahead[1]!).join(" ")}`} stroke={color.peacockDeep} strokeWidth={4} strokeDasharray="8 8" /> : null}
      {done.length > 1 ? <Polyline points={done.map((p) => xy(p).join(",")).join(" ")} fill="none" stroke={color.peacock} strokeWidth={5} strokeLinecap="round" /> : null}
      {pickup ? <Circle accessibilityLabel={labels.kitchen} cx={xy(pickup)[0]} cy={xy(pickup)[1]} r={10} fill={color.kohl} /> : null}
      {dropoff ? <Circle accessibilityLabel={labels.home} cx={xy(dropoff)[0]} cy={xy(dropoff)[1]} r={10} fill={color.peacock} stroke={color.white} strokeWidth={3} /> : null}
      {rider ? <Circle accessibilityLabel={labels.rider} cx={xy(rider)[0]} cy={xy(rider)[1]} r={12} fill={color.kesar} stroke={color.white} strokeWidth={4} /> : null}
    </Svg>
    </>
  );
}
