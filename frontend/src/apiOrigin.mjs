export function validatedApiBase(apiBase) {
  let url;
  try {
    url = new URL(apiBase);
  } catch {
    throw new Error("The configured JARVIS API URL is invalid; use a loopback address such as http://127.0.0.1:8000.");
  }
  const host = url.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  if (
    !["http:", "https:"].includes(url.protocol)
    || !["127.0.0.1", "localhost", "::1"].includes(host)
    || url.username !== ""
    || url.password !== ""
    || url.search !== ""
    || url.hash !== ""
  ) {
    throw new Error("JARVIS will only send its bearer token to a loopback API URL. Check VITE_API_URL and reload.");
  }
  return url.toString().replace(/\/$/, "");
}
