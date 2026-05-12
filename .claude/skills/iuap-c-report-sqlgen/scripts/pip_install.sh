#!/usr/bin/env bash
# 智能环境安装脚本 - 检查虚拟环境和依赖是否已存在，避免重复安装
set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/.venv"
VENV_PY="${VENV_DIR}/bin/python"
VENV_PIP="${VENV_DIR}/bin/pip"

# 使用精简的依赖文件（不含难以安装的驱动）
REQS_FILE="${SCRIPT_DIR}/requirements-minimal.txt"

# 基础依赖（用于检测）
CORE_DEPS="PyYAML requests sqlparse pymysql"

check_venv_exists() {
    [[ -x "${VENV_PY}" ]]
}

check_deps_installed() {
    local py="$1"
    local deps="$2"
    for dep in $deps; do
        # 提取包名（去掉版本号）
        local pkg_name
        pkg_name=$(echo "$dep" | sed 's/>=.*//' | tr '-' '_' | tr '[:upper:]' '[:lower:]')
        # 包名到 import 名的映射
        case "$pkg_name" in
            "pyyaml") pkg_name="yaml" ;;
            "pymysql") pkg_name="pymysql" ;;
            "sqllint") pkg_name="sqlparse" ;;
            "requests") pkg_name="requests" ;;
            "cx_oracle") pkg_name="cx_Oracle" ;;
            "dm_python") pkg_name="dmPython" ;;
            "pymssql") pkg_name="pymssql" ;;
            "psycopg2_binary") pkg_name="psycopg2" ;;
            *) ;;
        esac
        if ! "$py" -c "import ${pkg_name}" 2>/dev/null; then
            return 1
        fi
    done
    return 0
}

ensure_venv() {
    if check_venv_exists; then
        if check_deps_installed "${VENV_PY}" "${CORE_DEPS}"; then
            echo "[INFO] Virtual environment already exists and dependencies are installed. Skipping installation."
            return 0
        else
            echo "[INFO] Virtual environment exists but some dependencies are missing. Installing..."
            "${VENV_PIP}" install --quiet -r "${REQS_FILE}"
            return 0
        fi
    fi

    echo "[INFO] Creating virtual environment..."
    python3 -m venv "${VENV_DIR}"
    echo "[INFO] Installing dependencies from ${REQS_FILE}..."
    "${VENV_PIP}" install --quiet -r "${REQS_FILE}"
}

# 执行模式：./pip_install.sh run <script.py> [args...]
if [[ "${1:-}" == "run" ]] && [[ $# -ge 2 ]]; then
    ensure_venv
    cd "${SCRIPT_DIR}/.."
    shift  # 移除 run
    # 构建完整脚本路径（支持 scripts/fetch_metadata.py 或 fetch_metadata.py 两种写法）
    RUN_SCRIPT_PATH="$1"
    if [[ "$RUN_SCRIPT_PATH" != /* ]]; then
        # 相对路径，转换为绝对路径
        RUN_SCRIPT_PATH="$(pwd)/${RUN_SCRIPT_PATH}"
    fi
    shift  # 移除脚本名，保留剩余参数
    exec "${VENV_PY}" "${RUN_SCRIPT_PATH}" "$@"
else
    ensure_venv
    echo "[INFO] Environment ready. Activate with: source ${VENV_DIR}/bin/activate"
    echo "[INFO] Or run scripts directly: ./pip_install.sh run <script.py> [args...]"
fi
