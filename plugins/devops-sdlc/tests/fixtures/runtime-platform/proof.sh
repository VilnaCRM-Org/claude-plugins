#!/bin/sh
# One step of the runtime proofs for the fixture platform (Story 8.52). Variables: ADDON,
# ADDON_STEP, ADDON_VERSION, QA_CLUSTER, QA_LABEL, CLUSTER_SERVER. The add-on proof
# installs the fixture chart under platform/addons/<name> with the requested pin, so a pin change
# rolls the workload. The cluster proof (ADDON=cluster)
# runs on three k3d server nodes with embedded etcd; its state step reads the leader from the
# etcd metrics of each server. The fixture stands in for the platform
# operations that k3d cannot do: an upgrade restarts the server node, and a restore checks
# the saved snapshot and restarts the first server. The real platform supplies its own steps.
set -eu

node="k3d-${QA_CLUSTER}-${CLUSTER_SERVER:-server-0}"
first="k3d-${QA_CLUSTER}-server-0"

cluster_step() {
	case "$ADDON_STEP" in
	create) k3d cluster create "$QA_CLUSTER" --servers 3 --k3s-arg "--etcd-expose-metrics=true@server:*" --wait --runtime-label "$QA_LABEL@all" ;;
	snapshot) docker exec "$first" k3s etcd-snapshot save --name qa ;;
	restore)
		docker exec "$first" k3s etcd-snapshot ls | grep -q qa
		docker restart "$first" ;;
	upgrade) docker restart "$node" ;;
	state)
		leaders=""
		for name in server-0 server-1 server-2; do
			metrics="$(docker exec "k3d-${QA_CLUSTER}-$name" wget -qO- http://127.0.0.1:2381/metrics)"
			if printf '%s\n' "$metrics" | grep -q '^etcd_server_is_leader 1$'; then leaders="$leaders\"$name\", "; fi
		done
		memory="$(awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} END {printf "%.2f", (t-a)/1048576}' /proc/meminfo)"
		printf '{"leaders": [%s], "memory_gb": %s}\n' "${leaders%, }" "$memory" ;;
	delete) k3d cluster delete "$QA_CLUSTER" ;;
	*) echo "the fixture platform does not implement $ADDON_STEP" >&2; exit 1 ;;
	esac
}

addon_step() {
	case "$ADDON_STEP" in
	create) k3d cluster create "$QA_CLUSTER" --wait --runtime-label "$QA_LABEL@all" ;;
	install|upgrade)
		if [ -z "${ADDON_VERSION:-}" ]; then echo "ADDON_VERSION is not set" >&2; exit 1; fi
		helm upgrade --install "$ADDON" "platform/addons/$ADDON" --kube-context "k3d-$QA_CLUSTER" --set-string "pin=$ADDON_VERSION" --wait ;;
	delete) k3d cluster delete "$QA_CLUSTER" ;;
	*) echo "the fixture platform does not implement $ADDON_STEP" >&2; exit 1 ;;
	esac
}

if [ "$ADDON" = cluster ]; then cluster_step; else addon_step; fi
