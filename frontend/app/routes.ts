import { type RouteConfig, index, route } from "@react-router/dev/routes";

export default [
  index("routes/map.tsx"),
  route("market", "routes/market.tsx"),
  route("market/ngo", "routes/ngo.tsx"),
  route("account", "routes/account.tsx"),
  route("impressum", "routes/imprint.tsx"),
  route("privacy", "routes/privacy.tsx"),
] satisfies RouteConfig;
