/** Runs once when the website starts. */
export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs" || process.env.NEXT_PHASE === "phase-production-build") return;
  const { keepPricesFresh } = await import("./lib/prices");
  keepPricesFresh();
}
