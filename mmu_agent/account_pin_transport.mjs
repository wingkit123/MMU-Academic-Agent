import path from "node:path";

// Use only from the local Ego runtime with a fixed venv interpreter.
export function readAccountPin(spawnSync, pythonPath) {
  if (typeof pythonPath !== "string" || !path.isAbsolute(pythonPath)) throw Error("account_unavailable");
  let result;
  try {
    result = spawnSync(pythonPath, ["-I", "-m", "mmu_agent._account_pin_pipe"], {
      shell:false, windowsHide:true, stdio:["ignore", "pipe", "pipe"],
      timeout:3000, maxBuffer:1024, encoding:"utf8"
    });
  } catch (_) { throw Error("account_unavailable"); }
  if (!result || result.error || result.signal || result.status !== 0 || typeof result.stdout !== "string" || !/^[1-9][0-9]{0,15}$/.test(result.stdout)) throw Error("account_unavailable");
  const id = Number(result.stdout);
  if (!Number.isSafeInteger(id) || id < 1 || String(id) !== result.stdout) throw Error("account_unavailable");
  return id;
}
