import { defineConfig, loadEnv } from "vite";
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "CHAPINO_");
  const target = env.CHAPINO_API || "http://127.0.0.1:8000";
  const proxy = { "/api/": { target, changeOrigin: true } };
  return {
    server: { proxy, port: 5188 }, preview: { proxy }
  };
});
