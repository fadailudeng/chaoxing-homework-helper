#!/usr/bin/env bash
# 读取 Git 暂存区，不改动文件或暂存内容。
set -euo pipefail
cd "$(dirname "$0")/.."

git rev-parse --is-inside-work-tree >/dev/null
git diff --cached --check
for path in data/login_state.json data/browser_profile/Preferences data/homework.json \
    data/题目/示例.md debug/raw_html/sample.html debug/new.txt web/作业看板.html \
    .pyfound .env build/tmp dist/XXT.exe 学习通作业助手.exe; do
    if ! git check-ignore -q --no-index -- "$path"; then
        printf '缺少忽略规则  %s\n' "$path" >&2
        exit 1
    fi
done

failed=0
while IFS= read -r -d '' path; do
    case "$path" in
        data/*|debug/*|build/*|dist/*|web/作业看板.html|.pyfound|.env|.env.*|*.pem|*.key|*.exe|*.zip|*.log|*.lnk|PushToGitHub.bat|step1b-login-web.bat)
            printf '暂存区含本地文件  %s\n' "$path" >&2
            failed=1
            ;;
    esac
done < <(git ls-files --cached -z)

# 仅打印文件名，避免在终端回显疑似密钥或作业链接。
pattern='(github_pat_[A-Za-z0-9_]{24,}|gh[pousr]_[A-Za-z0-9]{24,}|BEGIN [A-Z ]*PRIVATE KEY|Bearer [A-Za-z0-9._-]{12,}|[?&](enc|workEnc|token|cpi)=[a-zA-Z0-9_-]{12,}|[A-Z]:[\\/]Users[\\/][^\\/]+[\\/]|([[:digit:]]{11})@|[A-Z0-9_]*(PASSWORD|API_KEY|ACCESS_TOKEN)[[:blank:]]*=[[:blank:]]*[^[:blank:]]{12,})'
if git -c core.quotepath=false grep --cached -IlEi "$pattern" -- .; then
    printf '请检查上面文件中的凭据、个人链接或本机路径。\n' >&2
    failed=1
else
    status=$?
    if (( status != 1 )); then exit "$status"; fi
fi
if (( failed )); then exit 1; fi
git diff --cached --shortstat
printf '已检查暂存文件、忽略规则和常见的敏感信息格式。\n'
