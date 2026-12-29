#!/bin/bash

# Universal AI Configuration Installer
# Usage:
#   Interactive: bash install.sh
#   Non-interactive: bash install.sh --yes

set -euo pipefail

AUTO_YES=false
USE_LOCAL=false

usage() {
    echo "Usage: bash install.sh [--yes] [--local]"
    echo "  --yes, -y  answer yes to prompts"
    echo "  --local    install from the current source checkout with uv"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes|-y)
            AUTO_YES=true
            ;;
        --local)
            USE_LOCAL=true
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [[ -t 0 ]]; then
    IS_INTERACTIVE=true
else
    IS_INTERACTIVE=false
fi

if [[ "${CI:-}" == "true" ]] || [[ "${NONINTERACTIVE:-}" == "1" ]]; then
    AUTO_YES=true
fi

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

PACKAGE_NAME="universal-ai-config"
PACKAGE_VERSION="0.4.0"
PACKAGE_SPEC="${PACKAGE_NAME}==${PACKAGE_VERSION}"
INSTALL_DIR="${HOME}/.universal-ai-config"
VENV_DIR="${INSTALL_DIR}/venv"

print_success() {
    echo -e "${GREEN}✓${NC} $1"
}

print_error() {
    echo -e "${RED}✗${NC} $1" >&2
}

print_warning() {
    echo -e "${YELLOW}!${NC} $1"
}

print_info() {
    echo "ℹ $1"
}

confirm() {
    local prompt="$1"
    local default="$2"

    if [[ "$AUTO_YES" == true ]]; then
        return 0
    fi

    if [[ "$IS_INTERACTIVE" == false ]]; then
        if [[ "$default" == "Y" ]]; then
            return 0
        fi
        return 1
    fi

    read -p "$prompt (y/N) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        return 0
    fi
    return 1
}

check_python() {
    if ! command -v python3 >/dev/null 2>&1; then
        print_error "Python 3 is not installed"
        print_info "Please install Python 3.11 or higher"
        exit 1
    fi

    local python_version
    python_version=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
    print_success "Found Python $python_version"

    if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 11))'; then
        print_error "Python 3.11 or higher is required (found $python_version)"
        exit 1
    fi
}

check_pip() {
    if ! python3 -m pip --version >/dev/null 2>&1; then
        print_error "pip is not installed"
        print_info "Please install pip"
        exit 1
    fi
    print_success "Found pip"
}

remove_install_dir() {
    if [[ "$INSTALL_DIR" != "${HOME}/.universal-ai-config" ]] || [[ -z "$INSTALL_DIR" ]]; then
        print_error "Refusing unexpected installation path: $INSTALL_DIR"
        exit 1
    fi
    rm -rf "$INSTALL_DIR"
}

detect_existing_installation() {
    if [[ -d "$INSTALL_DIR" ]]; then
        print_warning "Existing installation found at $INSTALL_DIR"

        if [[ -x "$VENV_DIR/bin/python3" ]] && "$VENV_DIR/bin/python3" -c "import universal_ai_config" 2>/dev/null; then
            if confirm "Do you want to remove it and reinstall?" "N"; then
                print_info "Removing existing installation..."
                remove_install_dir
            else
                print_info "Keeping existing installation"
                exit 0
            fi
        else
            print_warning "Existing installation appears broken"
            if confirm "Remove it and reinstall?" "Y"; then
                print_info "Removing broken installation..."
                remove_install_dir
            else
                print_info "Keeping existing installation"
                exit 0
            fi
        fi
    fi
}

create_install_dir() {
    print_info "Creating installation directory..."
    mkdir -p "$INSTALL_DIR"
    print_success "Created $INSTALL_DIR"
}

resolve_local_source() {
    local source_input="$1"
    local source_dir

    if [[ -n "$source_input" ]]; then
        if ! source_dir=$(cd "$source_input" 2>/dev/null && pwd); then
            print_error "Local source directory does not exist: $source_input"
            exit 1
        fi
    else
        source_dir=$(pwd)
    fi

    if [[ ! -f "$source_dir/pyproject.toml" ]] || [[ ! -f "$source_dir/uv.lock" ]]; then
        print_error "Local source directory must contain pyproject.toml and uv.lock: $source_dir"
        exit 1
    fi

    printf '%s\n' "$source_dir"
}

install_local_source() {
    if ! command -v uv >/dev/null 2>&1; then
        print_error "uv is required for --local installs"
        print_info "Install uv, or install the released package without --local"
        exit 1
    fi

    local source_dir
    source_dir=$(resolve_local_source "${LOCAL_SOURCE_DIR:-}")

    print_info "Installing locked local source from $source_dir..."
    (
        export UV_PROJECT_ENVIRONMENT="$VENV_DIR"
        cd "$source_dir"
        uv sync --locked --group build --no-build --no-install-project
        uv sync --locked --group build --no-build --no-build-isolation
    )
    create_symlink "$VENV_DIR/bin/ai-config"
    print_success "Installed locked local source"
}

install_via_pip() {
    print_info "Installing $PACKAGE_SPEC into a managed virtual environment..."

    python3 -m venv "$VENV_DIR"
    "$VENV_DIR/bin/python" -m pip --disable-pip-version-check install \
        --only-binary=:all: "$PACKAGE_SPEC"

    print_success "Installed package"
}

install_via_tool() {
    if command -v uv >/dev/null 2>&1; then
        print_info "Installing via uv..."
        if uv tool install --force --no-build "$PACKAGE_SPEC"; then
            print_success "Installed via uv"
            return 0
        fi
        print_warning "uv install failed, trying next method..."
    fi

    if command -v pipx >/dev/null 2>&1; then
        print_info "Installing via pipx..."
        if pipx install --force --pip-args="--only-binary=:all:" "$PACKAGE_SPEC"; then
            print_success "Installed via pipx"
            return 0
        fi
        print_warning "pipx install failed, falling back to venv..."
    fi

    return 1
}

create_symlink() {
    local target="${1:-$VENV_DIR/bin/ai-config}"

    if [[ ! -x "$target" ]]; then
        print_error "ai-config executable not found: $target"
        exit 1
    fi

    print_info "Creating symlink to ai-config command..."

    BIN_DIR="${HOME}/.local/bin"
    mkdir -p "$BIN_DIR"

    ln -sf "$target" "${BIN_DIR}/ai-config"
    chmod +x "${BIN_DIR}/ai-config"

    print_success "Created symlink at ${BIN_DIR}/ai-config"
}

update_path() {
    print_info "Checking PATH configuration..."

    if [[ ":$PATH:" != *":${HOME}/.local/bin:"* ]]; then
        print_warning "${HOME}/.local/bin is not in your PATH"

        SHELL_CONFIG=""
        case "${SHELL:-}" in
            */zsh)
                SHELL_CONFIG="${HOME}/.zshrc"
                ;;
            */bash)
                SHELL_CONFIG="${HOME}/.bashrc"
                ;;
        esac

        if [[ -n "$SHELL_CONFIG" ]]; then
            print_info "Adding to $SHELL_CONFIG"
            {
                echo ""
                echo "# Universal AI Config"
                echo "export PATH=\"\$HOME/.local/bin:\$PATH\""
            } >> "$SHELL_CONFIG"
            print_success "Added to $SHELL_CONFIG"
            print_warning "Please run: source $SHELL_CONFIG"
        else
            print_warning "Please add ${HOME}/.local/bin to your PATH manually"
        fi
    else
        print_success "${HOME}/.local/bin is already in PATH"
    fi
}

detect_legacy_configs() {
    print_info "Checking for legacy configurations..."

    LEGACY_FOUND=0

    if [[ -d "${HOME}/.config/devin" ]]; then
        print_warning "Found Devin config at ~/.config/devin"
        LEGACY_FOUND=1
    fi

    if [[ -d "${HOME}/.windsurf" ]]; then
        print_warning "Found Windsurf config at ~/.windsurf"
        LEGACY_FOUND=1
    fi

    if [[ -d "${HOME}/.config/claude" ]]; then
        print_warning "Found Claude config at ~/.config/claude"
        LEGACY_FOUND=1
    fi

    return "$LEGACY_FOUND"
}

prompt_migration() {
    if detect_legacy_configs; then
        echo ""
        print_warning "Legacy configurations detected"

        if confirm "Do you want to migrate them to the new unified config?" "N"; then
            return 0
        fi
    fi
    return 1
}

run_ai_config() {
    PATH="$HOME/.local/bin:$PATH" ai-config "$@"
}

initialize_config() {
    print_info "Initializing configuration..."
    run_ai_config init
    print_success "Configuration initialized"
}

migrate_configs() {
    print_info "Migrating legacy configurations..."
    run_ai_config migrate
    print_success "Migration complete"
}

validate_installation() {
    print_info "Validating installation..."
    run_ai_config validate
    print_success "Installation validated"
}

show_status() {
    print_info "Installation status:"
    run_ai_config status
}

main() {
    echo "======================================"
    echo "Universal AI Configuration Installer"
    echo "======================================"
    echo ""

    if [[ "$USE_LOCAL" == true ]]; then
        detect_existing_installation
        create_install_dir
        install_local_source
    elif install_via_tool; then
        :
    else
        check_python
        check_pip
        detect_existing_installation
        create_install_dir
        install_via_pip
        create_symlink
    fi

    update_path

    echo ""
    print_success "Installation complete!"
    echo ""

    initialize_config

    if prompt_migration; then
        migrate_configs
    fi

    validate_installation

    echo ""
    print_success "All done!"
    echo ""
    print_info "You can now use: ai-config"
    print_info "Run 'ai-config --help' for available commands"
    echo ""

    show_status
}

main
