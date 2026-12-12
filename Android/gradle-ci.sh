#!/usr/bin/env bash
# 从 Android/MaaFwApp 运行。Gradle 遇到 5xx 可能禁用仓库并直接结束本次构建。
set -euo pipefail

gradle=(sh ./gradlew --no-daemon --init-script ../gradle-mirrors.init.gradle.kts)
log=$(mktemp)
trap 'rm -f "$log"' EXIT

if "${gradle[@]}" "$@" 2>&1 | tee "$log"; then
    exit 0
else
    status=$?
fi

# 只对阿里云的限流或网关故障重试一次，编译、签名等错误保持原退出码。
if [[ ${MAAPVZ_SKIP_ALIYUN:-0} == 1 ]] ||
   ! grep -Eq 'https://maven\.aliyun\.com/.*status code (429|5[0-9]{2})([^0-9]|$)' "$log"; then
    exit "$status"
fi

echo "::warning::阿里云 Maven 返回 429 或 5xx，跳过阿里云并降低并发重试一次"
MAAPVZ_SKIP_ALIYUN=1 "${gradle[@]}" --max-workers=2 "$@"
