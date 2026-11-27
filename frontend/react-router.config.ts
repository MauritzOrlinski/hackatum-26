import type { Config } from "@react-router/dev/config";

export default {
  // SPA mode: the app is a client-only map, the data comes from the FastAPI backend.
  ssr: false,
} satisfies Config;
