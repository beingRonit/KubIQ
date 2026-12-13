import path from "node:path";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Tunnel host used for shared development sessions. It stays the default so
// existing workflows do not change. Add more hosts with the comma-separated
// VITE_KUBIQ_ALLOWED_HOSTS variable instead of editing this file.
const DEFAULT_ALLOWED_HOSTS = ["dove-jukebox-pectin.ngrok-free.dev"];

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, __dirname, "");
  const extraHosts = (process.env.VITE_KUBIQ_ALLOWED_HOSTS ?? env.VITE_KUBIQ_ALLOWED_HOSTS ?? "")
    .split(",")
    .map((host) => host.trim())
    .filter((host) => host && !DEFAULT_ALLOWED_HOSTS.includes(host));

  return {
    plugins: [react()],
    resolve: {
      alias: {
        "@": path.resolve(__dirname, "./src"),
      },
    },
    server: {
      allowedHosts: [...DEFAULT_ALLOWED_HOSTS, ...extraHosts],
    },
  };
});
