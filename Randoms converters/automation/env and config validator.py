"""Env & Config Validator: compare .env vs .env.example and validate syntax of JSON, INI, and TOML config files."""

import configparser
import json
from pathlib import Path
import importlib.util
import sys


def _load_utils():
    if "_pdftool_pdf_utils" in sys.modules:
        return sys.modules["_pdftool_pdf_utils"]
    utils_path = Path(__file__).resolve().parents[1] / "pdf utils.py"
    spec = importlib.util.spec_from_file_location("_pdftool_pdf_utils", utils_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_pdftool_pdf_utils"] = mod
    spec.loader.exec_module(mod)
    return mod


utils = _load_utils()

try:
    import tomllib  # Python 3.11+
except ImportError:
    tomllib = None


def parse_env(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def validate_config_file(path: Path) -> str | None:
    ext = path.suffix.lower()
    try:
        if ext == ".json":
            json.loads(path.read_text(encoding="utf-8"))
        elif ext in (".ini", ".cfg"):
            cp = configparser.ConfigParser()
            cp.read(str(path), encoding="utf-8")
        elif ext == ".toml":
            if tomllib is None:
                return "TOML validation requires Python 3.11+"
            tomllib.loads(path.read_text(encoding="utf-8"))
        return None
    except Exception as exc:
        return str(exc)


def main() -> None:
    print("\n=== ENV & CONFIG VALIDATOR ===")
    print("1. Compare .env against .env.example")
    print("2. Validate JSON / INI / CFG / TOML syntax across a folder")
    mode = input("Choose (1/2) [1]: ").strip() or "1"

    if mode == "1":
        env_path = utils.prompt_path(".env file path: ")
        ex_path = utils.prompt_path(".env.example file path: ")
        if not env_path or not ex_path or not env_path.is_file() or not ex_path.is_file():
            print("Error: Both files must exist.")
            return
        env_map = parse_env(env_path)
        ex_map = parse_env(ex_path)
        missing = sorted(set(ex_map) - set(env_map))
        extra = sorted(set(env_map) - set(ex_map))
        empty = sorted(k for k, v in env_map.items() if v == "")

        print(f"\nKeys in {env_path.name}: {len(env_map)} | Keys in {ex_path.name}: {len(ex_map)}")
        print(f"  Missing keys : {missing or 'None'}")
        print(f"  Extra keys   : {extra or 'None'}")
        print(f"  Empty values : {empty or 'None'}")
    elif mode == "2":
        folder = utils.prompt_dir("Folder to validate: ")
        if not folder:
            return
        rec = utils.confirm("Include subfolders?", default=True)
        it = folder.rglob("*") if rec else folder.iterdir()
        exts = {".json", ".ini", ".cfg", ".toml"}
        files = sorted(p for p in it if p.is_file() and p.suffix.lower() in exts and ".venv" not in p.parts)
        if not files:
            print("No JSON/INI/CFG/TOML files found.")
            return
        failures = 0
        for f in files:
            err = validate_config_file(f)
            if err:
                failures += 1
                print(f"  [FAIL] {f.relative_to(folder)} -> {err}")
        print(f"\nChecked {len(files)} config file(s): {len(files) - failures} valid, {failures} invalid.")
    else:
        print("Invalid selection.")


if __name__ == "__main__":
    main()
