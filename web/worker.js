// Runs Unmangle's own Python code away from the page, so that the page never freezes.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const ready = (async () => {
  // Imported here and not at the top, where the page's strict security policy would forbid it.
  const { loadPyodide } = await import(PYODIDE);
  const python = await loadPyodide();
  const response = await fetch("unmangle.zip");
  if (!response.ok) throw new Error("unmangle.zip is missing");
  python.unpackArchive(await response.arrayBuffer(), "zip");
  return python.pyimport("bridge");
})();

ready.then(
  () => postMessage({ ready: true }),
  (error) => postMessage({ failed: String(error) }),
);

addEventListener("message", async ({ data: { id, original, edited, names, answers } }) => {
  try {
    const bridge = await ready;
    postMessage({ id, result: bridge.compare(original, edited, names, JSON.stringify(answers)) });
  } catch (error) {
    postMessage({ id, failed: String(error) });
  }
});
