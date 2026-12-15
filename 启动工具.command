#!/bin/zsh -f
# Finder starts Terminal with a different working directory and a minimal PATH.
main_dir=${0:A:h}
if [[ ! -r "$main_dir/run.py" ]]; then
    print -u2 "无法读取 run.py。请保留工具目录结构，并允许终端访问该文件夹。"
    exit 1
fi
case "$#" in
    0) args=(--latest) ;;
    1)
        if [[ $1 == --check ]]; then
            args=(--latest --no-browser --help)
        else
            args=(--rom "${1:a}")
        fi ;;
    *) print -u2 "用法：启动工具.command [ROM 文件路径 | --check]"; exit 1 ;;
esac

# Keep this order in sync with macos/Launcher.m.
typeset -aU candidates
if [[ -n "$GBA_TOOL_PYTHON" ]]; then
    override=$GBA_TOOL_PYTHON
    if [[ "$override" == '~/'* ]]; then
        override="$HOME/${override#\~/}"
    elif [[ "$override" != */* ]]; then
        override=$(whence -p -- "$override")
    fi
    [[ -n "$override" ]] && candidates+=("${override:a}")
fi
candidates+=(
    "$main_dir/.venv/bin/python3"
    /opt/homebrew/bin/python3
    /usr/local/bin/python3
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3
    "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
)
for directory in "${path[@]}"; do
    [[ "$directory" == /* ]] && candidates+=("$directory/python3")
done

cd -- "$main_dir" || exit 1
for py in "${candidates[@]}"; do
    [[ -f "$py" && -x "$py" ]] || continue
    if "$py" -I -S -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        print -r -- "Python: $py"
        exec "$py" -I -B -X utf8 run.py web "${args[@]}"
    fi
done
print -u2 "请安装 Python 3.11 或更高版本，或通过 GBA_TOOL_PYTHON 指定解释器的完整路径。"
exit 1
