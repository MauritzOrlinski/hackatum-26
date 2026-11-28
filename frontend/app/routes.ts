import { type RouteConfig, index, route } from "@react-router/dev/routes";

export default [
  index("routes/map.tsx"),
  route("organisations", "routes/organisations.tsx"),
  route("organisation", "routes/organisation.tsx"),
] satisfies RouteConfig;
