#!/bin/bash

# Universal AI Configuration Uninstaller
# Usage:
#   Interactive: bash uninstall.sh
#   Non-interactive: bash uninstall.sh --yes

set -euo pipefail

AUTO_YES=false
REMOVE_CONFIG=false

usage() {
    echo "Usage: bash uninstall.sh [--yes] [--remove-config]"
    echo "  --yes, -y       answer yes to prompts"
    echo "  --remove-config remove ~/.agents"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes|-y)
            AUTO_YES=true
            ;;
        --remove-config)
            REMOVE_CONFIG=true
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

INSTALL_DIR="${HOME}/.universal-ai-config"
BIN_DIR="${HOME}/.local/bin"
SYMLINK="${BIN_DIR}/ai-config"
CONFIG_DIR="${HOME}/.agents"

print_success() {
    echo -e "${GREEN}✓${NC} $1"
}

print_error() {
    echo -e "${RED}✗${NC} $1"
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

confirm_uninstall() {
    print_warning "This will remove Universal AI Configuration from your system"
    print_warning "Configuration files in ~/.agents/ will be preserved unless --remove-config is used"
    echo ""

    if confirm "Are you sure you want to continue?" "N"; then
        return 0
    fi

    print_info "Uninstall cancelled"
    exit 0
}

remove_symlink() {
    if [[ -L "$SYMLINK" ]]; then
        print_info "Removing symlink..."
        rm "$SYMLINK"
        print_success "Removed symlink"
    else
        print_info "Symlink not found (may have been removed manually)"
    fi
}

remove_tool_installs() {
    if command -v uv >/dev/null 2>&1; then
        local uv_tools
        uv_tools=$(uv tool list 2>/dev/null || true)
        if grep -q '^universal-ai-config' <<< "$uv_tools"; then
            print_info "Removing uv tool install..."
            uv tool uninstall universal-ai-config
            print_success "Removed uv tool"
        fi
    fi

    if command -v pipx >/dev/null 2>&1; then
        local pipx_tools
        pipx_tools=$(pipx list --short 2>/dev/null || true)
        if grep -q '^universal-ai-config' <<< "$pipx_tools"; then
            print_info "Removing pipx install..."
            pipx uninstall universal-ai-config
            print_success "Removed pipx install"
        fi
    fi
}

remove_installation() {
    if [[ -d "$INSTALL_DIR" ]]; then
        if [[ "$INSTALL_DIR" != "${HOME}/.universal-ai-config" ]] || [[ -z "$INSTALL_DIR" ]]; then
            print_error "Refusing unexpected installation path: $INSTALL_DIR"
            exit 1
        fi
        print_info "Removing installation directory..."
        rm -rf "$INSTALL_DIR"
        print_success "Removed $INSTALL_DIR"
    else
        print_info "Installation directory not found"
    fi
}

ask_remove_config() {
    if [[ -d "$CONFIG_DIR" ]]; then
        print_warning "Configuration files found at ~/.agents/"

        if [[ "$REMOVE_CONFIG" == true ]]; then
            if [[ "$CONFIG_DIR" != "${HOME}/.agents" ]] || [[ -z "$CONFIG_DIR" ]]; then
                print_error "Refusing unexpected configuration path: $CONFIG_DIR"
                exit 1
            fi
            print_info "Removing configuration files..."
            rm -rf "$CONFIG_DIR"
            print_success "Removed configuration files"
        else
            print_info "Configuration files preserved"
        fi
    fi
}

shell_config_path() {
    case "${SHELL:-}" in
        */zsh)
            printf '%s\n' "${HOME}/.zshrc"
            ;;
        */bash)
            printf '%s\n' "${HOME}/.bashrc"
            ;;
        *)
            printf '\n'
            ;;
    esac
}

cleanup_path() {
    print_info "Checking PATH configuration..."

    local shell_config
    shell_config=$(shell_config_path)

    if [[ -n "$shell_config" ]] && [[ -f "$shell_config" ]]; then
        if grep -q "Universal AI Config" "$shell_config"; then
            print_info "Removing PATH configuration from $shell_config"
            sed -i.bak -e '/# Universal AI Config/{' -e '$!N' -e '$!N' -e 'd' -e '}' "$shell_config"
            print_success "Removed PATH configuration"
            print_warning "Please run: source $shell_config"
        fi
    fi
}

main() {
    echo "======================================"
    echo "Universal AI Configuration Uninstaller"
    echo "======================================"
    echo ""

    confirm_uninstall

    remove_symlink
    remove_tool_installs
    remove_installation
    ask_remove_config
    cleanup_path

    echo ""
    print_success "Uninstall complete!"
    echo ""
    print_info "Thank you for using Universal AI Configuration"
}

main
