import { type RouteConfig, index, route } from "@react-router/dev/routes";

export default [
  index("routes/home.tsx"),
  route("ngos", "routes/ngos.tsx"),
  route("ngo", "routes/ngo.tsx"),
] satisfies RouteConfig;
