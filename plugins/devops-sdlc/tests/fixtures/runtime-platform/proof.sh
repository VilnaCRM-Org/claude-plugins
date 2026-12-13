#!/bin/sh
# One step of the runtime proofs for the fixture platform (Story 8.52). Variables: ADDON,
# ADDON_STEP, ADDON_VERSION, QA_CLUSTER, QA_LABEL, CLUSTER_SERVER. The add-on proof
# installs the fixture chart under platform/addons/<name>. The cluster proof (ADDON=cluster)
# runs on three k3d server nodes with embedded etcd. The fixture stands in for the platform
# operations that k3d cannot do: an upgrade restarts the server node, and a restore checks
# the saved snapshot and restarts the first server. The real platform supplies its own steps.
set -eu

node="k3d-${QA_CLUSTER}-${CLUSTER_SERVER:-server-0}"
first="k3d-${QA_CLUSTER}-server-0"

cluster_step() {
	case "$ADDON_STEP" in
	create) k3d cluster create "$QA_CLUSTER" --servers 3 --wait --runtime-label "$QA_LABEL@all" ;;
	snapshot) docker exec "$first" k3s etcd-snapshot save --name qa ;;
	restore)
		docker exec "$first" k3s etcd-snapshot ls | grep -q qa
		docker restart "$first" ;;
	upgrade) docker restart "$node" ;;
	state)
		holder="$(kubectl --context "k3d-${QA_CLUSTER}" -n kube-system get lease kube-controller-manager -o jsonpath='{.spec.holderIdentity}' | cut -d_ -f1)"
		memory="$(awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} END {printf "%.2f", (t-a)/1048576}' /proc/meminfo)"
		printf '{"leaders": ["%s"], "memory_gb": %s}\n' "$holder" "$memory" ;;
	delete) k3d cluster delete "$QA_CLUSTER" ;;
	*) echo "the fixture platform does not implement $ADDON_STEP" >&2; exit 1 ;;
	esac
}

addon_step() {
	case "$ADDON_STEP" in
	create) k3d cluster create "$QA_CLUSTER" --wait --runtime-label "$QA_LABEL@all" ;;
	install|upgrade) helm upgrade --install "$ADDON" "platform/addons/$ADDON" --kube-context "k3d-$QA_CLUSTER" --wait ;;
	delete) k3d cluster delete "$QA_CLUSTER" ;;
	*) echo "the fixture platform does not implement $ADDON_STEP" >&2; exit 1 ;;
	esac
}

if [ "$ADDON" = cluster ]; then cluster_step; else addon_step; fi
