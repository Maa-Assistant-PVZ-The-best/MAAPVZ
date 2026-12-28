"""检查单架构 APK 实际打入的 MaaFramework 和 Agent Core。"""

import argparse
import io
import json
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile

# 模型：GPT-6，思考强度：未知。直接读取 ELF64 小端文件头，避免只检查目录名。
MACHINES = {"arm64-v8a": 183, "x86_64": 62}
LIBS = ("MaaFramework", "MaaUtils", "MaaAndroidNativeControlUnit", "MaaAgentClient", "MaaAgentServer")


def check_elf(archive: ZipFile, path: str, abi: str) -> None:
    with archive.open(path) as f:
        header = f.read(20)
    if (len(header) != 20 or not header.startswith(b"\x7fELF\x02\x01")
            or int.from_bytes(header[18:20], "little") != MACHINES[abi]):
        raise ValueError(f"{path} 不是 {abi} 可执行文件")


def check_apk(path: Path, abi: str, core_tag: str) -> None:
    # 模型：GPT-6，思考强度：未知。按实际打包内容检查，不能只读下载时写入的版本文件。
    python, version = core_tag.split("-maafw")
    with ZipFile(path) as apk:
        abis = {p.split("/")[1] for p in apk.namelist() if p.startswith("lib/") and p.endswith(".so")}
        if abis != {abi}:
            raise ValueError(f"原生库架构为 {sorted(abis)}，预期 {abi}")
        for lib in LIBS:
            check_elf(apk, f"lib/{abi}/lib{lib}.so", abi)
        if f"v{version}\0".encode() not in apk.read(f"lib/{abi}/libMaaFramework.so"):
            raise ValueError(f"libMaaFramework.so 未找到版本 v{version}")

        with ZipFile(io.BytesIO(apk.read("assets/agent/bundle.zip"))) as bundle:
            abis = {p.partition("/")[0] for p in bundle.namelist()}
            if abis != {abi}:
                raise ValueError(f"Agent 架构为 {sorted(abis)}，预期 {abi}")
            check_elf(bundle, f"{abi}/bin/python3", abi)
            manifest = json.loads(bundle.read(f"{abi}/agent-core.json"))
            actual = (manifest["abi"], manifest["python"], manifest["provides"]["maafw"])
            if actual != (abi, python, version):
                raise ValueError(f"Agent Core 为 {actual}，预期 {abi} / {core_tag}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("variant", choices=("debug", "release"))
    parser.add_argument("abi", choices=MACHINES)
    parser.add_argument("core_tag")
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent / "MaaFwApp/app/build/outputs/apk" / args.variant
    apks = list(directory.glob("*.apk"))
    if len(apks) != 1:
        raise SystemExit(f"[APK] {directory} 应有一个 APK，实际有 {len(apks)} 个")
    try:
        check_apk(apks[0], args.abi, args.core_tag)
    except (BadZipFile, KeyError, OSError, TypeError, ValueError) as exc:
        raise SystemExit(f"[APK] {apks[0].name} 校验失败，{exc}") from exc
    print(f"[APK] {apks[0].name} 通过校验，{args.abi} / {args.core_tag}", file=sys.stderr)
