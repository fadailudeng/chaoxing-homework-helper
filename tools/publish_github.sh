#!/usr/bin/env bash
# 推送当前仓库已提交的 main，不创建提交，也不修改远端配置。
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 0 )); then
    echo '此脚本只推送当前仓库的 origin/main。请先用 git remote -v 核对地址，再无参数运行。' >&2
    exit 2
fi
if [[ "$(git branch --show-current)" != main ]]; then
    echo '请切换到 main 分支。' >&2
    exit 1
fi
if [[ -n "$(git status --porcelain)" ]]; then
    echo '还有未提交的改动。请核对并提交要发布的文件。' >&2
    exit 1
fi
bash tools/pre_publish_check.sh
git push origin HEAD:refs/heads/main
