"""Wire a disposable ESPHome 2026.11.2 generated project to cached IDF components."""
import argparse
import json
from pathlib import Path
import re
import subprocess

import yaml

NODE_PIN = "9d905d30e5499e7d0d42a566b0f6bbf5c08c42f6"
WEBSOCKET_PIN = "b7f3de500a4fd4b58e4248093067058959833260"
SIGNING = (
    "libsodium/src/libsodium/crypto_sign/crypto_sign.c",
    "libsodium/src/libsodium/crypto_sign/ed25519/sign_ed25519.c",
    "libsodium/src/libsodium/crypto_sign/ed25519/ref10/keypair.c",
    "libsodium/src/libsodium/crypto_sign/ed25519/ref10/sign.c",
)


def fail(message):
    raise SystemExit(message)


def checked_pin(repo, sha, subtree):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()
    if git("rev-parse", "HEAD") != sha or git("status", "--porcelain", "--", subtree):
        fail(f"Expected clean {subtree} at {sha}")


def metadata(path):
    return yaml.safe_load((path / "idf_component.yml").read_text())


def swap_once(text, old, new):
    if new in text:
        return text
    if text.count(old) != 1:
        fail(f"Generated CMake changed, expected one instance of {old!r}")
    return text.replace(old, new)


def stage(source, dest, cmake=None):
    if not (source / "CMakeLists.txt").is_file():
        fail(f"Missing IDF component sources at {source}")
    if cmake is None:
        if not dest.exists():
            dest.symlink_to(source, target_is_directory=True)
        if dest.resolve() != source:
            fail(f"Unexpected staged component at {dest}")
        return
    if dest.is_symlink() or (dest / "CMakeLists.txt").is_symlink():
        fail(f"Staged component must not redirect its CMake file: {dest}")
    dest.mkdir(exist_ok=True)
    for entry in source.iterdir():
        if entry.name == "CMakeLists.txt":
            continue
        link = dest / entry.name
        if not link.exists():
            link.symlink_to(entry, target_is_directory=entry.is_dir())
        if link.resolve() != entry.resolve():
            fail(f"Unexpected staged component file at {link}")
    (dest / "CMakeLists.txt").write_text(cmake)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generated", type=Path, help="disposable ESPHome --only-generate output")
    parser.add_argument("--idf-path", type=Path, required=True, help="ESPHome's ESP-IDF 5.5.6 checkout")
    parser.add_argument("--managed-components", type=Path, required=True,
                        help="local managed source cache with pinned ESPHome dependencies")
    parser.add_argument("--upstream", type=Path, required=True, help="pinned OpenClaw ESP-IDF checkout")
    parser.add_argument("--cjson", type=Path, required=True, help="unmodified cJSON component 1.7.19~2")
    opts = parser.parse_args()
    app, idf, managed, upstream, cjson = map(Path.resolve, (
        opts.generated, opts.idf_path, opts.managed_components, opts.upstream, opts.cjson
    ))
    local = app / "claw-offline-components"
    if any(ch in str(local) for ch in ('"', ';', '\n', '\\', '$')):
        fail("Choose an offline build directory without CMake metacharacters")
    node = upstream / "components/esp-openclaw-node"
    protocols = upstream / "third_party/esp-protocols"
    websocket = protocols / "components/esp_websocket_client"
    checked_pin(upstream, NODE_PIN, "components/esp-openclaw-node")
    checked_pin(protocols, WEBSOCKET_PIN, "components/esp_websocket_client")

    direct = metadata(app / "src")["dependencies"]
    if Path(direct["esp-openclaw-node"]["path"]).resolve() != node:
        fail("The generated project points to a different native dependency checkout")
    native = metadata(node)["dependencies"]
    components = {"esp-openclaw-node": node}
    for name, path in (("espressif/cjson", cjson), ("espressif/esp_websocket_client", websocket)):
        if metadata(path)["version"] != native[name]["version"]:
            fail(f"Wrong cached version for {name}")
        components["espressif__cjson" if name.endswith("/cjson") else "esp_websocket_client"] = path
    for name, spec in direct.items():
        if name == "esp-openclaw-node":
            continue
        short = name.replace("/", "__")
        path = managed / short
        if str(metadata(path)["version"]) != str(spec["version"]):
            fail(f"Wrong cached version for {name}")
        components[short] = path

    sodium = managed / "esphome__libsodium"
    if metadata(sodium)["version"] != "1.10021.12":
        fail("Expected ESPHome libsodium 1.10021.12")
    if any(not (sodium / file).is_file() for file in SIGNING):
        fail("The ESPHome sodium cache lacks its Ed25519 signing sources")
    patch = {"esphome__libsodium": swap_once(
        (sodium / "CMakeLists.txt").read_text(), '  "port/ed25519_ref10_hinit.c"',
        "\n".join(f'  "{file}"' for file in SIGNING),
    )}
    components["esphome__libsodium"] = sodium
    if "espressif__esp-tflite-micro" in components:
        tflite = components["espressif__esp-tflite-micro"]
        if "espressif__esp-nn" not in components or metadata(tflite)["version"] != "1.3.3~1":
            fail("This offline microWakeWord recipe expects TFLite 1.3.3~1 and ESP-NN")
        patch["espressif__esp-tflite-micro"] = swap_once(
            (tflite / "CMakeLists.txt").read_text(), "PRIV_REQUIRES ${priv_req})",
            "PRIV_REQUIRES ${priv_req} espressif__esp-nn)",
        )

    if local.is_symlink():
        fail("The offline component directory must not be a symlink")
    local.mkdir(exist_ok=True)
    for name, path in components.items():
        stage(path, local / name, patch.get(name))
    alias = local / "libsodium"
    if alias.is_symlink() or (alias / "CMakeLists.txt").is_symlink():
        fail("The sodium alias must not redirect its CMake file")
    alias.mkdir(exist_ok=True)
    (alias / "CMakeLists.txt").write_text("idf_component_register(REQUIRES esphome__libsodium)\n")

    cmake = app / "CMakeLists.txt"
    text = cmake.read_text()
    text = swap_once(text, "set(EXTRA_COMPONENT_DIRS ${CMAKE_SOURCE_DIR}/src)",
                     f'set(EXTRA_COMPONENT_DIRS ${{CMAKE_SOURCE_DIR}}/src "{local}")\nset(COMPONENTS src)')
    excluded = re.search(r'set\(EXCLUDE_COMPONENTS "([^"]*)"\)', text)
    project = re.search(r"(?m)^project\([a-z0-9-]+\)$", text)
    if not excluded or not project:
        fail("Unexpected ESPHome-generated project")
    builtins = json.loads((idf / ".esphome_component_lists/esp32s3.json").read_text())
    names = sorted(set(builtins) - set(excluded[1].split(";")))
    if not names or not all((idf / "components" / name).is_dir() for name in names):
        fail("Missing or stale ESPHome ESP-IDF component list")
    properties = "\n".join(
        f"idf_build_set_property(ESPHOME_PROJECT_BUILTIN_COMPONENTS {name} APPEND)"
        for name in names
    )
    text = swap_once(text, project[0], f"{properties}\n\n{project[0]}")
    cmake.write_text(text)
    src = app / "src/CMakeLists.txt"
    requirement = "    REQUIRES ${ESPHOME_PROJECT_BUILTIN_COMPONENTS}"
    src.write_text(swap_once(src.read_text(), requirement,
                             f"{requirement}\n    PRIV_REQUIRES "
                             + " ".join(name.replace("/", "__") for name in direct)))
    print("Generated project prepared for CMake with IDF_COMPONENT_MANAGER=0")


if __name__ == "__main__":
    main()
