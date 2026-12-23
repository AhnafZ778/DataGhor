export async function register() {
  if (process.env.NEXT_PUBLIC_CLASSROOM === "1" || process.env.NEXT_RUNTIME !== "nodejs" || process.env.HELPER_SYNC_ENABLED !== "true") return;
  const { reconcile } = await import("./lib/dataghor");
  async function tick() {
    try { await reconcile(); }
    catch { console.warn("Helper reconciliation will retry."); }
    setTimeout(() => void tick(), 2500).unref();
  }
  setTimeout(() => void tick(), 2500).unref();
}
