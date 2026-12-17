"""Build only the patched MaaIOSControlUnit from locked upstream sources.

Requires Windows x64, Python 3.12, Git, curl, and the documented MSVC/SDK.
The official binary package and the xdb server are not built or modified.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile

HERE=Path(__file__).resolve().parent
LOCK=json.loads((HERE/"windows-x64-lock.json").read_text(encoding="utf8"))
OUTPUT_DLL="MaaIOSControlUnit.dll"
HOST_DLL=Path("maafw")/OUTPUT_DLL
PYTHON_DLL=Path("python/Lib/site-packages/maa/bin")/OUTPUT_DLL
EXPORTS=("MaaIOSControlUnitGetVersion","MaaIOSControlUnitCreate","MaaIOSControlUnitDestroy")


def checked(value, reason):
    if not value:
        raise RuntimeError(reason)


def hash_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def run(*argv, cwd=None, env=None, capture=False, timeout=600):
    args=[str(s) for s in argv]
    return subprocess.run(args,cwd=cwd,env=env,check=True,text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.STDOUT if capture else None,
                          encoding=locale_encoding(),errors="replace",timeout=timeout).stdout


def locale_encoding():
    # VSDevCmd and 'set' emit the active Windows ANSI code page.
    return "mbcs" if os.name=="nt" else "utf-8"


def git(source,*args):
    return run("git","-C",source,*args,capture=True).strip()


def safe_member(name):
    p=PurePosixPath(name)
    checked(not p.is_absolute() and ".." not in p.parts and "\\" not in name and ":" not in name,
            f"Unexpected archive member: {name}")


def unpack(asset, path):
    path.mkdir(exist_ok=True,parents=True)
    if asset.suffix==".zip":
        with zipfile.ZipFile(asset) as archive:
            for name in archive.namelist(): safe_member(name)
            archive.extractall(path)
    else:
        with tarfile.open(asset,mode="r:xz") as archive:
            archive.extractall(path,filter="data")


def require_safe_write_tree(path):
    actual=path.resolve()
    checked(actual==path and not path.is_symlink(), f"Unexpected output path: {path}")
    checked(not any(part.lower().startswith("install-mxu") for part in path.parts),
            "Do not build under the normal MXU installation")
    return actual


def get_asset(row, cache):
    target=cache/row["file"]
    checked(target.parent==cache and target.resolve()==target, "Unsafe dependency output")
    if not target.exists():
        partial=target.with_suffix(target.suffix+".partial")
        run("curl.exe","--proto","=https","--fail","--silent","--show-error","--location",
            "--retry","2","--connect-timeout","20","--max-time","240",
            row["url"],"-o",partial,timeout=400)
        checked(hash_file(partial)==row["sha256"],f"SHA-256 mismatch: {row['file']}")
        partial.replace(target)
    checked(target.is_file() and hash_file(target)==row["sha256"],f"SHA-256 mismatch: {row['file']}")
    return target


def ms_environment(profile):
    config=LOCK["toolsets"][profile]
    vswhere=(Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio"/"Installer"/"vswhere.exe")
    checked(vswhere.is_file(),"Visual Studio with the x64 C++ toolset is required")
    root=run(vswhere,"-latest","-products","*","-version",config["vs_range"],
             "-requires","Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
             "-property","installationPath",capture=True).strip()
    checked(root,"Pinned Visual Studio generation is not installed")
    developer=Path(root)/"Common7"/"Tools"/"VsDevCmd.bat"
    checked(developer.is_file(),"Visual Studio developer shell missing")
    cmd=(f'call "{developer}" -no_logo -arch=x64 -host_arch=x64 '
         f'-vcvars_ver={config["msvc_series"]} -winsdk={LOCK["windows_sdk"]} && set')
    # cmd.exe parses /c itself; Python's list escaping is not its quoting.
    # Keep the fixed command string and never expose the temporary environment.
    comspec=Path(os.environ.get("ComSpec",r"C:\Windows\System32\cmd.exe"))
    checked('"' not in str(comspec) and '"' not in str(developer),"Unexpected Visual Studio path")
    raw=subprocess.run(f'"{comspec}" /d /s /c "{cmd}"',check=True,capture_output=True,
                       text=True,encoding=locale_encoding(),errors="replace",timeout=80).stdout
    env={k.upper():v for l in raw.splitlines() if "=" in l and not l.startswith("=")
         for k,v in [l.split("=",1)] if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_()]*",k)}
    # A child with missing PATH may silently use an unrelated compiler.
    ck=env.get("VCTOOLSVERSION","").strip()
    sdk=env.get("WINDOWSSDKVERSION","").rstrip("\\/")
    arch=env.get("VSCMD_ARG_TGT_ARCH","").lower()
    checked(ck.startswith(config["msvc_series"]+".") and sdk==LOCK["windows_sdk"] and arch=="x64",
            f"Wrong native toolchain: MSVC={ck}, SDK={sdk}, target={arch}")
    checked(bool(shutil.which("cl",path=env.get("PATH",""))),"MSVC not available")
    return env,{"profile":profile,"msvc_tools":ck,"windows_sdk":sdk,"target":arch}


def machine(path):
    with path.open("rb") as f:
        checked(f.read(2)==b"MZ",f"Not a Windows PE: {path.name}")
        f.seek(0x3c)
        pe=struct.unpack("<I",f.read(4))[0]
        f.seek(pe)
        checked(f.read(4)==b"PE\0\0",f"Invalid Windows PE: {path.name}")
        return struct.unpack("<H",f.read(2))[0]


def build(args):
    checked(sys.platform=="win32" and platform.machine().lower() in ("amd64","x86_64"),
            "Patched iOS dependency only builds on Windows x64")
    work=require_safe_write_tree(args.workspace.resolve())
    work.mkdir(parents=True,exist_ok=True)
    source=work/"MaaFramework"
    recipe=LOCK["maafw"]
    output=work/"release"/OUTPUT_DLL
    receipt=work/"native-build.json"
    checked(not source.exists() and not output.exists() and not receipt.exists(),
            "Use a new dependency workspace; reuse only the hash-checked asset cache")
    env,toolchain=ms_environment(args.profile)
    cache=require_safe_write_tree((args.download_cache or work/"downloads").resolve())
    cache.mkdir(parents=True,exist_ok=True)
    assets={key:get_asset(row,cache) for key,row in LOCK["assets"].items()}
    tools=work/"tools"
    for key in ("cmake","ninja"): unpack(assets[key],tools/key)
    cmake=tools/"cmake"/"cmake-4.3.3-windows-x86_64"/"bin"/"cmake.exe"
    ninja=tools/"ninja"/"ninja.exe"
    checked(LOCK["assets"]["cmake"]["version"] in run(cmake,"--version",capture=True),
            "Pinned CMake executable does not match its version")
    checked(LOCK["assets"]["ninja"]["version"]==run(ninja,"--version",capture=True).strip(),
            "Pinned Ninja executable does not match its version")
    run("git","-c","advice.detachedHead=false","clone","--depth","1","--branch",recipe["tag"],recipe["url"],source)
    checked(git(source,"rev-parse","HEAD")==recipe["commit"],"Official MaaFramework tag changed")
    listing=git(source,"ls-tree","-r","HEAD")
    actual={k:v for v,k in re.findall(r"(?m)^160000 commit ([0-9a-f]{40})\t(.+)$",listing)}
    checked(actual==recipe["gitlinks"],"Official submodule gitlinks differ from the lock")
    required=recipe["build_gitlinks"]
    run("git","-C",source,"submodule","update","--init","--depth","1","--jobs","2","--",*required)
    for name in required:
        checked(git(source/name,"rev-parse","HEAD")==actual[name],f"Unpinned submodule {name}")
        checked("160000 commit " not in git(source/name,"ls-tree","-r","HEAD"),
                f"New transitive gitlinks in {name}; inspect and pin before building")
    deps=source/"source/MaaUtils/MaaDeps"
    unpack(assets["maadeps"],deps)
    deps_tree=deps/"vcpkg/installed/maa-x64-windows"
    json_share=deps_tree/"share/nlohmann_json"
    ver=json_share/"nlohmann_jsonConfigVersion.cmake"
    checked(ver.is_file() and f'PACKAGE_VERSION "{LOCK["nlohmann_json"]}"' in ver.read_text(encoding="utf8"),
            "Pinned client JSON dependency missing")
    patch=HERE/LOCK["patch"]["file"]
    patch_data=patch.read_bytes().replace(b"\r\n",b"\n")
    checked(hashlib.sha256(patch_data).hexdigest()==LOCK["patch"]["lf_sha256"],"Native patch SHA-256 differs")
    verified_patch=work/"verified-source.patch"
    verified_patch.write_bytes(patch_data)
    run("git","-C",source,"apply","--check",verified_patch)
    run("git","-C",source,"apply",verified_patch)
    verified_build=work/"build-x64-ios"
    run(cmake,"-S",source,"-B",verified_build,"-G","Ninja",
        f"-DCMAKE_MAKE_PROGRAM={ninja.as_posix()}","-DCMAKE_BUILD_TYPE=RelWithDebInfo",
        "-DMAADEPS_TRIPLET=maa-x64-windows","-DWITH_IOS_CONTROLLER=ON",
        "-DWITH_ADB_CONTROLLER=OFF","-DWITH_NODEJS_BINDING=OFF","-DWITH_NCNN=OFF",
        "-DENABLE_CCACHE=OFF","-DXDB_BUILD_SERVER=OFF","-DXDB_BUILD_CLI=OFF",
        f"-DMAA_HASH_VERSION={recipe['tag']}", "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
        f"-Dnlohmann_json_DIR={json_share.as_posix()}",
        env=env)
    run(cmake,"--build",verified_build,"--target","MaaIOSControlUnit","--parallel","4",env=env)
    candidates=list(verified_build.rglob(OUTPUT_DLL))
    checked(len(candidates)==1 and machine(candidates[0])==0x8664,"Missing or ambiguous AMD64 native module")
    dumpbin=shutil.which("dumpbin",path=env["PATH"])
    checked(dumpbin,"MSVC dumpbin is required for the ABI check")
    exports=run(dumpbin,"/exports",candidates[0],env=env,capture=True)
    checked(all(re.search(r"\b"+name+r"\b",exports) for name in EXPORTS),
            "Required MaaIOSControlUnit exports missing")
    output.parent.mkdir(parents=True,exist_ok=False)
    shutil.copy2(candidates[0],output)
    proof={"framework":recipe["tag"],"source_commit":recipe["commit"],
           "gitlinks":actual,"build_gitlinks":required,"assets":LOCK["assets"],
           "patch_sha256":LOCK["patch"]["lf_sha256"],"toolchain":toolchain,
           "nlohmann_json":LOCK["nlohmann_json"],"consumer":LOCK["consumer"],
           "exports":list(EXPORTS),"dll":"release/"+OUTPUT_DLL,"dll_sha256":hash_file(output)}
    receipt.write_text(json.dumps(proof,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Patched MaaIOSControlUnit built, SHA-256 {proof['dll_sha256']}",flush=True)


def verify_package(package, receipt, framework):
    checked(sys.platform=="win32","Windows DLL load check requires Windows")
    proof=json.loads(receipt.read_text(encoding="utf8"))
    expected=proof["dll_sha256"]
    checked(re.fullmatch(r"[a-f0-9]{64}",expected),"Missing native checksum")
    for key,val in (("framework",LOCK["maafw"]["tag"]),("source_commit",LOCK["maafw"]["commit"]),
                    ("gitlinks",LOCK["maafw"]["gitlinks"]),("patch_sha256",LOCK["patch"]["lf_sha256"])):
        checked(proof.get(key)==val,f"Native receipt does not match {key}")
    version=LOCK["consumer"]["maafw"]
    checked(framework==LOCK["maafw"]["tag"],"Stock MaaFramework package differs from patch version")
    md=package/f"python/Lib/site-packages/maafw-{version}.dist-info/METADATA"
    checked(any(l.lower() in (f"version: v{version}",f"version: {version}") for l in md.read_text(encoding="utf8").splitlines()),
            "Package Python maafw metadata is not 5.16.1")
    found={p.relative_to(package) for p in package.rglob(OUTPUT_DLL)}
    checked(found=={HOST_DLL,PYTHON_DLL},"Expected exactly the MXU and Python DLL copies")
    for rel in sorted(found):
        p=package/rel
        checked(machine(p)==0x8664 and hash_file(p)==expected,f"Different or unpatched copy: {rel}")
    pi=json.loads((package/"interface.json").read_text(encoding="utf8"))
    controllers=[c for c in pi["controller"] if c["type"]=="IOS"]
    checked(len(controllers)==1 and controllers[0]["ios"]["config"]["normalize_scaled_video"] is True,
            "Native MXU iOS video configuration missing")
    cfg=json.loads((package/"ios/config.json").read_text(encoding="utf8"))
    checked(cfg["controller"]["normalize_scaled_video"] is True,"Native Python iOS video configuration missing")
    manifest=json.loads((package/"ios/native-runtime.json").read_text(encoding="utf8"))
    checked(manifest.get("sha256")==expected and manifest.get("maafw")==version,"Stale native runtime manifest")
    # Load each origin in a separate Python process: Windows otherwise caches
    # DLL imports by name and a successful first folder could mask the second.
    # GetVersion is a pure ABI call; Create is never invoked and no device or
    # real xdb server is contacted.
    probe=(
        "import ctypes,os,sys;from pathlib import Path;"
        "dll=Path(sys.argv[1]).resolve();"
        "scope=os.add_dll_directory(str(dll.parent));"
        "core=ctypes.WinDLL(str(dll.parent/'MaaFramework.dll'));"
        "lib=ctypes.WinDLL(str(dll));"
        "assert lib.MaaIOSControlUnitCreate and lib.MaaIOSControlUnitDestroy;"
        "core.MaaVersion.restype=ctypes.c_char_p;"
        "lib.MaaIOSControlUnitGetVersion.restype=ctypes.c_char_p;"
        "print(core.MaaVersion().decode(),lib.MaaIOSControlUnitGetVersion().decode())"
    )
    for rel in sorted(found):
        value=run(package/"python/python.exe","-B","-X","utf8","-c",probe,package/rel,
                  cwd=package,capture=True,timeout=15).strip()
        checked(value.split()==[framework,framework],
                f"iOS control module and official core must both identify as {framework} at {rel}: {value}")
        print(f"Verified patched {rel.as_posix()}, core/module {value}, SHA-256={expected}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="mode",required=True)
    b=subs.add_parser("build")
    b.add_argument("--workspace",type=Path,required=True)
    b.add_argument("--download-cache",type=Path)
    b.add_argument("--profile",choices=tuple(LOCK["toolsets"]),default="ci")
    v=subs.add_parser("verify-package")
    v.add_argument("--package",type=Path,required=True)
    v.add_argument("--receipt",type=Path,required=True)
    v.add_argument("--framework-version",required=True)
    args=parser.parse_args()
    if args.mode=="build":
        build(args)
    else:
        verify_package(args.package.resolve(),args.receipt,args.framework_version)


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print(f"iOS native dependency: {exc}",file=sys.stderr)
        sys.exit(1)
