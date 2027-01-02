#!/usr/bin/env bash
# Harness Designer — macOS package builder
# © 2025-2026 Kevin G. Schlosser
#
# Produces a signed (or unsigned) .pkg installer using Apple's native
# pkgbuild + productbuild tools (included with Xcode Command Line Tools).
#
# Prerequisites:
#   - Xcode Command Line Tools: xcode-select --install
#   - Build the app:            python -m builder  (produces builder/scripts/dist/harness_designer.app)
#   - Build the installer:      build_dependency_installer() (produces builder/scripts/dist/dep_installer)
#
# Optional (for signing and notarization):
#   - Apple Developer ID: set DEVELOPER_ID_APP and DEVELOPER_ID_INSTALLER below
#   - xcrun notarytool credentials configured
#
# Usage:
#   chmod +x build_pkg.sh
#   ./build_pkg.sh [--version 0.1.2a] [--sign]

set -euo pipefail

# ── Configuration ────────────────────────────────────────────────────────────

APP_NAME="HarnessDesigner"
APP_DISPLAY_NAME="Harness Designer"
APP_VERSION="0.1.2a"
BUNDLE_ID="com.kevinschlosser.harnessdesigner"
SIGN=""   # set to non-empty (e.g. 1) only when --sign is passed

# Code signing identities (only used when --sign is passed)
DEVELOPER_ID_APP="Developer ID Application: Kevin G. Schlosser (TEAMID)"
DEVELOPER_ID_INSTALLER="Developer ID Installer: Kevin G. Schlosser (TEAMID)"

# ── Argument parsing ─────────────────────────────────────────────────────────

while [[ $# -gt 0 ]]; do
    case "$1" in
        --version) APP_VERSION="$2"; shift 2 ;;
        --sign)    SIGN=1;           shift   ;;
        *) echo "Unknown argument: $1"; exit 1 ;;
    esac
done

# ── Paths ─────────────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
BUILD_DIR="$REPO_ROOT/builder/scripts/dist"
WORK_DIR="$SCRIPT_DIR/work"
OUTPUT_DIR="$REPO_ROOT/dist/macos"

APP_SRC="$BUILD_DIR/harness_designer.app"
INSTALLER_SRC="$BUILD_DIR/dep_installer"
LICENSE_SRC="$REPO_ROOT/LICENSE"
PAYLOAD_DIR="$WORK_DIR/payload"
INSTALL_APP="$PAYLOAD_DIR/Applications/$APP_NAME.app"
COMPONENT_PKG="$WORK_DIR/$APP_NAME-component.pkg"
FINAL_PKG="$OUTPUT_DIR/${APP_NAME}-${APP_VERSION}.pkg"

# ── Preflight checks ─────────────────────────────────────────────────────────

echo "→ Checking prerequisites..."

for tool in pkgbuild productbuild; do
    if ! command -v "$tool" &>/dev/null; then
        echo "Error: $tool not found. Install Xcode Command Line Tools: xcode-select --install"
        exit 1
    fi
done

if [[ ! -d "$APP_SRC" ]]; then
    echo "Error: App not built. Expected: $APP_SRC"
    exit 1
fi

if [[ ! -f "$INSTALLER_SRC" ]]; then
    echo "Error: Dependency installer not built. Expected: $INSTALLER_SRC"
    exit 1
fi

if [[ ! -s "$LICENSE_SRC" ]]; then
    echo "Error: LICENSE is missing or empty. Expected: $LICENSE_SRC"
    exit 1
fi

# ── Assemble payload ─────────────────────────────────────────────────────────

echo "→ Assembling payload..."

rm -rf "$WORK_DIR"
mkdir -p "$PAYLOAD_DIR/Applications"
mkdir -p "$OUTPUT_DIR"

# Copy the main app bundle
cp -R "$APP_SRC" "$INSTALL_APP"

# Embed the dependency installer inside the app bundle so the postinstall
# script can find and run it without needing a separate extraction step.
RESOURCES_DIR="$INSTALL_APP/Contents/Resources"
mkdir -p "$RESOURCES_DIR"
cp "$INSTALLER_SRC" "$RESOURCES_DIR/dep_installer"
chmod +x "$RESOURCES_DIR/dep_installer"

# ── Stage installer resources ────────────────────────────────────────────────
# resources/license.html is a template. The Installer's License pane (with its
# Agree/Disagree prompt, declared in distribution.xml) must show the real
# repo-root LICENSE, so it is HTML-escaped and substituted in here rather than
# pasted into the template, where it would drift from LICENSE.

echo "→ Staging installer resources..."

RESOURCES_WORK_DIR="$WORK_DIR/resources"
LICENSE_ESCAPED="$WORK_DIR/license_escaped.txt"

cp -R "$SCRIPT_DIR/resources" "$RESOURCES_WORK_DIR"
sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' "$LICENSE_SRC" > "$LICENSE_ESCAPED"
sed -e "/@@LICENSE_TEXT@@/r $LICENSE_ESCAPED" \
    -e "/@@LICENSE_TEXT@@/d" \
    "$SCRIPT_DIR/resources/license.html" > "$RESOURCES_WORK_DIR/license.html"

if grep -q '@@LICENSE_TEXT@@' "$RESOURCES_WORK_DIR/license.html"; then
    echo "Error: the license placeholder was not replaced in license.html"
    exit 1
fi

# ── Code sign the app (optional) ─────────────────────────────────────────────

if [[ -n "$SIGN" ]]; then
    echo "→ Signing app bundle..."
    codesign --deep --force --verify --verbose \
        --sign "$DEVELOPER_ID_APP" \
        --options runtime \
        --entitlements "$SCRIPT_DIR/entitlements.plist" \
        "$INSTALL_APP"
fi

# ── Build component package ───────────────────────────────────────────────────
# Stage a copy of scripts/ with dep_installer copied alongside preinstall --
# preinstall runs BEFORE the payload (and its embedded Contents/Resources/
# dep_installer copy) exists, so it needs its own copy to run --phase pre
# from (the running/already-installed checks + PySide6 license). Staged
# rather than writing a built binary into the committed source directory.

echo "→ Building component package..."

SCRIPTS_WORK_DIR="$WORK_DIR/scripts"
rm -rf "$SCRIPTS_WORK_DIR"
cp -R "$SCRIPT_DIR/scripts" "$SCRIPTS_WORK_DIR"
cp "$INSTALLER_SRC" "$SCRIPTS_WORK_DIR/dep_installer"
chmod +x "$SCRIPTS_WORK_DIR/dep_installer"

pkgbuild \
    --root "$PAYLOAD_DIR" \
    --identifier "$BUNDLE_ID" \
    --version "$APP_VERSION" \
    --install-location "/" \
    --scripts "$SCRIPTS_WORK_DIR" \
    "$COMPONENT_PKG"

# ── Build distribution package ────────────────────────────────────────────────

echo "→ Building distribution package..."

productbuild \
    --distribution "$SCRIPT_DIR/distribution.xml" \
    --package-path "$WORK_DIR" \
    --resources "$RESOURCES_WORK_DIR" \
    ${SIGN:+--sign "$DEVELOPER_ID_INSTALLER"} \
    "$FINAL_PKG"

# ── Notarize (optional, requires --sign and configured credentials) ───────────

if [[ -n "$SIGN" ]]; then
    echo "→ Submitting for notarization..."
    xcrun notarytool submit "$FINAL_PKG" \
        --keychain-profile "AC_PASSWORD" \
        --wait
    xcrun stapler staple "$FINAL_PKG"
fi

# ── Cleanup ───────────────────────────────────────────────────────────────────

rm -rf "$WORK_DIR"

echo ""
echo "✓ Package built: $FINAL_PKG"
