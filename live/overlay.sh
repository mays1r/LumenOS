#!/usr/bin/env bash
# Usage: overlay.sh staging-root base-config-tree
# Compose only the additional files, preserving the main image as pseudo files.
set -euo pipefail
umask 022
stage=$(realpath -e "${1:?staging root}")
base=$(realpath -e "${2:?extracted base settings}")
[[ $stage != / && $stage != "$base" && -f $stage/usr/bin/niri ]] || exit 2
cd "$(dirname "$(realpath "$0")")/.."
install -d "$stage"/{opt/lumenos,usr/local/bin,usr/local/lib/lumen-live,etc/plasmalogin.conf.d,etc/systemd/system/multi-user.target.wants,usr/share/wayland-sessions,usr/share/applications}
touch "$stage/etc/lumen-live"
install -d "$stage/usr/lib/locale"
localedef --no-archive -i ru_RU -f "${CHARMAP:-UTF-8}" "$stage/usr/lib/locale/ru_RU.utf8"
# Export only committed content. The bundle bootstraps an offline user checkout.
[[ $(git branch --show-current) == main && -z $(git status --porcelain) ]] || {
    echo 'Use a clean checkout of the main branch.' >&2
    exit 1
}
[[ -z $(find "$stage/opt/lumenos" -mindepth 1 -print -quit) ]] || {
    echo 'Use an empty stage/opt/lumenos directory.' >&2
    exit 1
}
git archive HEAD | tar -xf - -C "$stage/opt/lumenos"
git bundle create "$stage/opt/lumenos.bundle" refs/heads/main
chmod 644 "$stage/opt/lumenos.bundle"
git bundle verify "$stage/opt/lumenos.bundle"
chmod -R a+rX,go-w "$stage/opt/lumenos"
install -m755 live/lumen-live "$stage/usr/local/bin/"
install -m755 live/prepare "$stage/usr/local/lib/lumen-live/"
install -m644 live/lumen-welcome.desktop "$stage/usr/share/applications/"
branding="$stage/usr/share/calamares/branding/lumen"
install -dm755 "$branding"
install -m644 live/branding/{branding.desc,*.qml,stylesheet.qss} assets/lumen.svg assets/coast.png "$branding/"
install -m644 assets/lumen.png "$branding/aurora.png"
install -m644 sddm/night.png "$branding/tide.png"
install -m644 live/lumen-prepare.service "$stage/etc/systemd/system/"
# The distribution's DRM generator enters emergency mode after 60 seconds.
# A slow USB stick or an emulated GPU can reach that cutoff while udev is
# still loading modules. The target still completes as soon as DRM is ready.
install -Dm644 live/drm-timeout.conf "$stage/etc/systemd/system/drm-module-load.target.d/60-lumen.conf"
install -Dm644 live/clock-live.conf "$stage/etc/systemd/system/systemd-time-wait-sync.service.d/60-lumen.conf"
ln -sfn ../lumen-prepare.service "$stage/etc/systemd/system/multi-user.target.wants/"
for file in etc/plasmalogin.conf etc/plasmalogin.conf.d/autologin.conf; do
    grep -qx Session=plasma.desktop "$base/$file"
    sed 's/^Session=plasma.desktop$/Session=lumenos.desktop/' "$base/$file" > "$stage/$file"
done
sed 's@/usr/local/bin/lumenos-session@/usr/local/bin/lumen-live@g' \
    session/lumenos.desktop > "$stage/usr/share/wayland-sessions/lumenos.desktop"
install -m755 live/configure.py "$stage/usr/local/lib/lumen-live/configure"
install -m755 live/offline.py "$stage/usr/local/lib/lumen-live/offline"
install -m755 live/local-target "$stage/usr/local/lib/lumen-live/"
install -m755 live/lumen-install-local "$stage/usr/local/bin/"
bootjob="$stage/usr/lib/calamares/modules/lumenboot"
install -dm755 "$bootjob"
install -m644 live/lumenboot/{main.py,module.desc} "$bootjob/"
install -m755 live/deploy "$stage/usr/local/lib/lumen-live/"
python3 live/online.py "$base/online.sh" "$stage/usr/local/bin/lumen-install-online"
# This passwordless, ephemeral desktop has no need for an SSH server.
ln -sfn /dev/null "$stage/etc/systemd/system/sshd.service"
