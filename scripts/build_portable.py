"""Build the x64 runtime from pinned upstream archives and binary-only wheels."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "dist/release/runtime"
PYTHON = "https://www.python.org/ftp/python/3.15.2/python-3.15.2-embed-amd64.zip"
NODE = "https://nodejs.org/dist/v26.13.1/node-v26.13.1-win-x64.zip"


def archive(name, url, digest):
    path = CACHE / name
    if not path.exists():
        with urlopen(url, timeout=120) as response, path.open("xb") as output:
            shutil.copyfileobj(response, output)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {name}")
    return ZipFile(path)


def build(bundle):
    if sys.version_info[:2] != (3, 15) or sys.maxsize < 2**32:
        raise RuntimeError("Use 64-bit Python 3.15 to build the Windows bundle.")
    CACHE.mkdir(parents=True, exist_ok=True)
    runtime = bundle / "portable"
    runtime.mkdir()
    with archive("python.zip", PYTHON, "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62") as src:
        src.extractall(runtime)
    with archive("node.zip", NODE, "e2edda75bfb089654705cf65a13b58933bfd5f57148e8ebda916f58a2474f1f7") as src:
        for name, dest in [("node.exe", "node.exe"), ("LICENSE", "NODE-LICENSE.txt")]:
            (runtime / dest).write_bytes(src.read("node-v26.13.1-win-x64/" + name))
    packages = runtime / "packages"
    wheels = CACHE / "wheels"
    wheels.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile",
                    "--only-binary=:all:", "--find-links", str(wheels), "--target", str(packages),
                    "--require-hashes", "-r", str(ROOT / "requirements-portable.lock")], check=True)
    # The package launchers embed the build-machine interpreter path. Only library imports are used.
    if (packages / "bin").is_dir():
        shutil.rmtree(packages / "bin")
    for config in [".mcp.json.example", ".agents/plugins/mmu-academic-agent/mcp_config.json", "config.example.toml"]:
        path = bundle / config
        text = path.read_text(encoding="utf-8")
        for slash in ("\\", "\\\\"):
            text = text.replace(".venv" + slash + "Scripts" + slash, "portable" + slash)
        path.write_text(text, encoding="utf-8")
    for dll in (packages / "pywin32_system32").glob("*.dll"):
        shutil.copy2(dll, runtime)
    (runtime / "python315._pth").write_text(
        "python315.zip\n.\npackages\npackages/win32\npackages/win32/lib\npackages/pythonwin\n..\n", encoding="ascii")
    shutil.copytree(ROOT / "node_modules/playwright-core", bundle / "node_modules/playwright-core")
    subprocess.run([runtime / "python.exe", "-I", "-B", "-c",
                    "import win32crypt, pypdf, scrapling, markdownify, mmu_agent.server, mmu_agent.deep_sync, keyring; "
                    "assert keyring.get_keyring().__class__.__module__ == 'keyring.backends.Windows'; "
                    "assert win32crypt.CryptUnprotectData(win32crypt.CryptProtectData(b'check','',None,None,None,1),None,None,None,1)[1] == b'check'"],
                   cwd=bundle, check=True)
    subprocess.run([runtime / "node.exe", "-e", "require('playwright-core')"], cwd=bundle, check=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
