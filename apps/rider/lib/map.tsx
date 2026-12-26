// The map on Drive and on a delivery (R8): a real map, the same as the customer
// app's tracking map (MapLibre over OpenFreeMap's free vector tiles, no key, no
// account), in OpenFreeMap's dark style to match the app. The delivery partner's
// position, the kitchen and the drop-off, the leg to the kitchen solid and the
// leg on to the drop-off dashed (after pickup: the partner to the drop-off). With
// no stops it is centred on the partner's position when known, else on the city
// (Markets' centre). © OpenStreetMap contributors shown just above the sheet.
//
// MapLibre is native code: an APK built before it was added has no MLRN modules,
// and importing the package would throw. Then (or if the style can't load) the
// route is drawn on a plain dark ground, with no made-up streets.
import { useEffect, useMemo, useRef, useState } from "react";
import { Linking, TurboModuleRegistry, View } from "react-native";
import Svg, { Circle, Path, Rect } from "react-native-svg";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { roadRoute } from "./roads";
import { night, size } from "./theme";


import { allInside, boundsAround, fitPadding, fitPoints, mapShowsId, Text, space, type, type LngLatBounds } from "@bhojango/mobile-core";
type Pt = [number, number] | null | undefined; // [lat, lng]
type MapLibre = typeof import("@maplibre/maplibre-react-native");
type CameraRef = import("@maplibre/maplibre-react-native").CameraRef;

const STYLE = "https://tiles.openfreemap.org/styles/dark";
// The tiles' credits; OSM's own wording first (a legal notice, the same in every language).
const ATTRIBUTION = "© OpenStreetMap contributors · OpenMapTiles · OpenFreeMap";
const COPYRIGHT = "https://www.openstreetmap.org/copyright";
const TOP = 128; // the status pills over the map

let loaded: MapLibre | null | undefined;
/** The MapLibre module, or null when this build has no MapLibre native code. */
function mapLibre(): MapLibre | null {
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

const ll = (p: [number, number]): [number, number] => [p[1], p[0]];
const ok = (p: Pt): p is [number, number] => !!p && Number.isFinite(p[0]) && Number.isFinite(p[1]);

function line(points: Pt[]): GeoJSON.FeatureCollection {
  const pts = points.filter(ok);
  return {
    type: "FeatureCollection",
    features: pts.length > 1 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts.map(ll) } }] : [],
  };
}

/** R59: the road route between two stops (null until it arrives, or with no routing server: the straight line stays). */
function useRoad(a: Pt, b: Pt): [number, number][] | null {
  const [road, setRoad] = useState<[number, number][] | null>(null);
  const k = ok(a) && ok(b) ? `${a[0].toFixed(3)},${a[1].toFixed(3)},${b[0].toFixed(4)},${b[1].toFixed(4)}` : null;
  useEffect(() => {
    if (!k || !ok(a) || !ok(b)) return;
    let live = true;
    void roadRoute(a, b).then((r) => live && setRoad(r));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [k]);
  return k ? road : null;
}

interface Props {
  rider: Pt; pickup: Pt; dropoff: Pt; height: number;
  /** The accessibility label, in the rider's language (rider.map.label). */
  label: string;
  /** How much of the map shows above the sheet: the route is fitted between the top pills and it. */
  visible?: number;
  /** After pickup: the leg to the restaurant is gone, the rider heads to the drop-off. */
  done?: boolean;
  /** Where to look with no position and no stops: the partner's city (Markets' centre). */
  center?: Pt;
  /** R61: "panel" when the map above the sheet is too short for the credit line (large text): the screen shows <MapCredit /> in the sheet instead. */
  credit?: "map" | "panel";
  /** R67: how much of the map's right side a pane covers (a tablet's offer card over the map): the route is fitted left of it. */
  coverRight?: number;
}

export function RouteMap(props: Props) {
  const ML = mapLibre();
  const [failed, setFailed] = useState(false);
  return (
    <View testID="route-map" accessibilityLabel={props.label} style={{ height: props.height, backgroundColor: night.map }}>
      {ML && !failed ? <NativeMap ML={ML} {...props} onFail={() => setFailed(true)} /> : <DrawnMap {...props} />}
    </View>
  );
}

function NativeMap({ ML, rider, pickup, dropoff, height, visible, done = false, center, credit = "map", coverRight = 0, onFail }: Props & { ML: MapLibre; onFail: () => void }) {
  const insets = useSafeAreaInsets();
  const { Map, Camera, GeoJSONSource, Layer, Marker } = ML;
  const covered = height - Math.min(height, visible ?? height); // under the sheet
  // R66: a map down to the window's foot (a tablet's pane beside it): the credit clears the navigation bar or taskbar
  const foot = covered === 0 ? insets.bottom : 0;
  // R59: along the roads when a routing server is set (lib/roads.ts), else the straight line as before.
  const roadToKitchen = useRoad(done ? null : rider, done ? null : pickup);
  const roadOnward = useRoad(done ? rider : pickup, dropoff);
  const toKitchen = useMemo(() => line(!done ? (roadToKitchen ? [rider, ...roadToKitchen] : [rider, pickup]) : []), [done, rider, pickup, roadToKitchen]);
  const onward = useMemo(() => line(roadOnward ?? (done ? [rider, dropoff] : [pickup, dropoff])), [done, rider, pickup, dropoff, roadOnward]);
  const route = toKitchen.features.length + onward.features.length > 0;
  // R67: the camera fits the stops (and the partner when near them: an old or far fix zoomed the map out to the city or the
  // world), and the same camera is kept until the places change: a new camera on every render (the offer's countdown, a
  // measured sheet) restarted its animation each time and the map never left the city.
  const [width, setWidth] = useState(0);
  const pts = fitPoints([done ? null : pickup, dropoff], rider);
  const me = ok(rider) ? rider : null;
  const city = ok(center) ? center : null;
  // with no stops the camera follows the partner (to ~100 m), else the city
  const fitKey = JSON.stringify([pts.map((p) => [p[0].toFixed(4), p[1].toFixed(4)]), me?.map((v) => v.toFixed(3)), city, covered, coverRight, height, width]);
  // R67: the camera is moved by its ref once the map has loaded and whenever the places change. As a prop, the first stop (the
  // city, before the offer came) stayed: the offer's bounds never took and the pins sat off-screen (R67's first run).
  const cam = useRef<CameraRef>(null);
  const [loaded, setLoaded] = useState(false);
  // the first view only: a new initialViewState after load put the camera back on the city as the fit began
  const [start] = useState(() => (me ? { center: ll(me), zoom: 14.5 } : city ? { center: ll(city), zoom: 11.5 } : { zoom: 1 }));
  useEffect(() => {
    if (!loaded || !cam.current) return;
    const padding = fitPadding({ top: TOP, right: 48 + coverRight, bottom: covered + 48, left: 48 }, height, width);
    const fit = boundsAround(pts);
    const move = () => {
      try {
        if (fit) cam.current?.fitBounds(fit, { padding, duration: 0 });
        else if (me) cam.current?.jumpTo({ center: ll(me), zoom: 14.5, padding });
        else if (city) cam.current?.jumpTo({ center: ll(city), zoom: 11.5, padding });
      } catch {
        // the native camera isn't attached yet: the next try fits
      }
    };
    // now, and again once the first frames are drawn (a move asked for in the same frame as the load was dropped)
    move();
    const timers = [400, 1500, 4000].map((ms) => setTimeout(move, ms));
    return () => timers.forEach(clearTimeout);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey, loaded]);
  // R67: what the map drew, for the screen pipeline (tools/mobile/map_check.py): the pins laid out, a route, every place in view
  const [laid, setLaid] = useState<Record<string, boolean>>({});
  const [view, setView] = useState<LngLatBounds | null>(null);
  const pin = (k: string) => () => setLaid((l) => (l[k] ? l : { ...l, [k]: true }));
  const shown = [ok(pickup) && !done && laid.pickup ? "pickup" : null, ok(dropoff) && laid.dropoff ? "dropoff" : null, ok(rider) && laid.me ? "me" : null]
    .filter((x): x is string => !!x);
  const fit = pts.length > 0 && allInside(view, pts);
  return (
    <View style={{ flex: 1 }} onLayout={(e) => setWidth(Math.round(e.nativeEvent.layout.width))}>
      <Map style={{ flex: 1 }} mapStyle={STYLE} attribution={false} logo={false} compass={false} touchRotate={false} touchPitch={false}
        onDidFailLoadingMap={onFail} onDidFinishLoadingMap={() => setLoaded(true)} onDidFinishLoadingStyle={() => setLoaded(true)} onDidFinishRenderingMapFully={() => setLoaded(true)} onRegionDidChange={(e) => setView(e.nativeEvent.bounds)}>
        <Camera ref={cam} initialViewState={start} maxZoom={16} />
        <GeoJSONSource id="to-kitchen" data={toKitchen}>
          <Layer id="to-kitchen" type="line" layout={{ "line-cap": "round", "line-join": "round" }} paint={{ "line-color": night.link, "line-width": 5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="onward" data={onward}>
          <Layer id="onward" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
            paint={done ? { "line-color": night.link, "line-width": 5 } : { "line-color": night.kesar, "line-width": 4, "line-dasharray": [1, 2] }} />
        </GeoJSONSource>
        {ok(pickup) && !done ? (
          <Marker id="pickup" lngLat={ll(pickup)} anchor="center">
            <View testID="map-pickup" collapsable={false} onLayout={pin("pickup")}><Pin kind="pickup" /></View>
          </Marker>
        ) : null}
        {ok(dropoff) ? (
          <Marker id="dropoff" lngLat={ll(dropoff)} anchor="center">
            <View testID="map-dropoff" collapsable={false} onLayout={pin("dropoff")}><Pin kind="dropoff" /></View>
          </Marker>
        ) : null}
        {ok(rider) ? (
          <Marker id="me" lngLat={ll(rider)} anchor="center">
            <View testID="map-me" collapsable={false} onLayout={pin("me")}><Pin kind="me" /></View>
          </Marker>
        ) : null}
      </Map>
      <View testID={mapShowsId(shown, route, fit)} collapsable={false} pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, width: size.hair, height: size.hair }} />
      {credit === "map" ? (
        <MapCredit style={{ position: "absolute", right: 16 + coverRight, bottom: covered + foot + 8, maxWidth: "80%", textAlign: "right" }} />
      ) : null}
    </View>
  );
}


function Pin({ kind }: { kind: "me" | "pickup" | "dropoff" }) {
  if (kind === "me") {
    return (
      <Svg width={size.avatar} height={size.avatar} viewBox="-20 -20 40 40">
        <Circle r={18} fill={night.link} fillOpacity={0.25} />
        <Circle r={9} fill={night.link} stroke={night.ground} strokeWidth={3} />
      </Svg>
    );
  }
  return kind === "pickup" ? (
    <Svg width={size.iconLg} height={size.iconLg} viewBox="-14 -14 28 28"><Circle r={11} fill={night.kesar} stroke={night.ground} strokeWidth={3} /></Svg>
  ) : (
    <Svg width={size.iconLg} height={size.iconLg} viewBox="-14 -14 28 28"><Rect x={-10} y={-10} width={20} height={20} rx={5} fill={night.text} stroke={night.ground} strokeWidth={2} /></Svg>
  );
}

/** The tiles' credit line (a legal notice): over the map, or in the sheet when the map is too short (R61). */
export function MapCredit({ style }: { style?: object }) {
  return (
    <Text
      testID="map-attribution"
      accessibilityRole="link"
      maxFontSizeMultiplier={1.2} // a credit line: it never grows with the text-size setting (it sat across the controls at 2.0)
      onPress={() => void Linking.openURL(COPYRIGHT).catch(() => undefined)}
      style={[type.small, {
        color: night.muted, backgroundColor: `${night.map}CC`, paddingHorizontal: space[2], paddingVertical: space[1], borderRadius: space[1], overflow: "hidden", alignSelf: "flex-start",
      }, style]}
    >
      {ATTRIBUTION}
    </Text>
  );
}

/** No MapLibre in this build (or no tiles): the route drawn on a plain dark ground. */
function DrawnMap({ rider, pickup, dropoff, height, visible, done = false, label }: Props) {
  const W = 390, H = height;
  const bottom = Math.min(H, visible ?? H) - 28;
  const pts = [rider, pickup, dropoff].filter(ok);
  const lats = pts.map((p) => p[0]), lngs = pts.map((p) => p[1]);
  const [minLat, maxLat, minLng, maxLng] = [Math.min(...lats), Math.max(...lats), Math.min(...lngs), Math.max(...lngs)];
  const span = Math.max(maxLat - minLat, maxLng - minLng, 0.004);
  const xy = (p: Pt): [number, number] | null => {
    if (!ok(p)) return null;
    return [60 + ((p[1] - minLng) / span) * (W - 120), bottom - ((p[0] - minLat) / span) * Math.max(40, bottom - TOP)];
  };
  const r = xy(rider), a = xy(pickup), b = xy(dropoff);
  const seg = (p: [number, number], q: [number, number]) => `M${p[0]} ${p[1]} L${q[0]} ${q[1]}`;
  const drawn = [a && !done ? "pickup" : null, b ? "dropoff" : null, r ? "me" : null].filter((x): x is string => !!x);
  const route = (!!r && !!a && !done) || (!!a && !!b) || (done && !!r && !!b);
  return (
    <>
    <View testID={mapShowsId(drawn, route, drawn.length > 0)} collapsable={false} pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, width: size.hair, height: size.hair }} />
    <Svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid slice" accessibilityLabel={label}>
      <Rect width={W} height={H} fill={night.map} />
      {r && a && !done ? <Path d={seg(r, a)} stroke={night.link} strokeWidth={4} strokeLinecap="round" fill="none" /> : null}
      {a && b ? (
        <Path d={seg(done && r ? r : a, b)} stroke={done ? night.link : night.kesar} strokeWidth={4} strokeLinecap="round"
          strokeDasharray={done ? undefined : "1 9"} fill="none" />
      ) : null}
      {r ? <Circle cx={r[0]} cy={r[1]} r={8} fill={night.link} /> : null}
      {a ? <Circle cx={a[0]} cy={a[1]} r={11} fill={night.kesar} stroke={night.ground} strokeWidth={3} /> : null}
      {b ? <Rect x={b[0] - 10} y={b[1] - 10} width={20} height={20} rx={5} fill={night.text} /> : null}
    </Svg>
    </>
  );
}
