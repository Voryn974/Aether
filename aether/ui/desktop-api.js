export async function api(action, data = {}) {
  let res;
  try {
    res = await fetch("/api/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
    });
  } catch {
    throw Error("Aether cannot reach its desktop service. Restart the app.");
  }
  if (action === "media" && res.headers.get("content-type") !== "application/json") return res.blob();
  const result = await res.json();
  if (result.error) throw Error(result.error);
  return result;
}
