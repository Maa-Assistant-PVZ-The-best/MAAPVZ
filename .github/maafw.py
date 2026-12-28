"""从项目依赖生成打包版本。Android 矩阵任务只打包当前 ABI。"""

import argparse
import os
import re
from pathlib import Path

# 模型：GPT-6，思考强度：未知。桌面端、Android 原生库、Agent Core 和缓存共用同一份版本。
ROOT = Path(__file__).resolve().parents[1]


def framework_version(requirements: str) -> str:
    pins = re.findall(r"(?im)^\s*maafw\s*==\s*(\d+\.\d+\.\d+)\s*(?:#.*)?$", requirements)
    if len(pins) != 1:
        raise SystemExit("[maafw] requirements.txt 需要唯一的 maafw==X.Y.Z")
    return pins[0]


def android_profile(abi: str) -> None:
    # 模型：GPT-6，思考强度：未知。保留本地双架构配置和所有相对路径。
    src = ROOT / "Android" / "profile.yaml"
    profile = src.read_text(encoding="utf-8")
    line = "  abi: [arm64-v8a, x86_64]"
    if profile.splitlines().count(line) != 1:
        raise SystemExit("[maafw] 请核对 Android/profile.yaml 的 agent.abi")
    src.with_name("profile-ci.yaml").write_text(profile.replace(line, f"  abi: [{abi}]"), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--abi", choices=("arm64-v8a", "x86_64"))
    args = parser.parse_args()
    version = framework_version((ROOT / "requirements.txt").read_text(encoding="utf-8"))
    # 模型：GPT-6，思考强度：未知。复用原工作流的环境变量，下载步骤不需要单独解析版本。
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        print(f"MAA_FRAMEWORK_VERSION=v{version}", file=env)
        if args.abi:
            android_profile(args.abi)
            print(f"MAA_AGENT_CORE_TAG=3.13.15-maafw{version}", file=env)
