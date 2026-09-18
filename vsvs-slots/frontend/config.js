/* Deployed backend URL. Local dev (docker-compose, localhost/127.0.0.1) is
   left alone so common.js falls back to location.hostname:8000. */
if (!["localhost", "127.0.0.1"].includes(location.hostname)) {
  window.API_BASE_URL = "https://vsvs-slots-api.fly.dev";
}
