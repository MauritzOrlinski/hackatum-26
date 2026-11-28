import { AFRICA_OUTLINE } from "./africaOutline";
import { AFRICA, AFRICA_PADDING, MAP_BACKGROUND, MAP_LAND } from "./zoom";

/** Web Mercator, the projection of the map, in units of the earth's radius. */
const mercatorY = (lat: number) =>
  Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
const mercatorX = (lon: number) => (lon * Math.PI) / 180;

const [WEST, SOUTH, EAST, NORTH] = AFRICA;
const LEFT = mercatorX(WEST);
const TOP = mercatorY(NORTH);
const WIDTH = mercatorX(EAST) - LEFT;
const HEIGHT = TOP - mercatorY(SOUTH);
// one closed path per ring, with y pointing down as on screen
const PATH = AFRICA_OUTLINE.map(
  (ring) =>
    "M" +
    ring
      .map(
        ([lon, lat]) =>
          `${(mercatorX(lon) - LEFT).toFixed(4)},${(TOP - mercatorY(lat)).toFixed(4)}`,
      )
      .join("L") +
    "Z",
).join("");

/**
 * What is on screen before the map is: the outline of Africa where the map will put it.
 * It lies over the map (whose canvas is black until its style has loaded) and fades away
 * once the map has drawn the same outline itself.
 */
export function MapPlaceholder({ gone }: { gone: boolean }) {
  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none absolute inset-0 z-[1] transition-opacity duration-500 ${gone ? "opacity-0" : "opacity-100"}`}
      style={{ backgroundColor: MAP_BACKGROUND, padding: AFRICA_PADDING }}
    >
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="xMidYMid meet"
        className={`h-full w-full ${gone ? "" : "animate-pulse"}`}
      >
        <path d={PATH} fill={MAP_LAND} />
      </svg>
    </div>
  );
}
