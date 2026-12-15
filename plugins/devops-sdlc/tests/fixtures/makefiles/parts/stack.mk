stack-up: ## Create the local cluster
	KUBECONFIG=target/do-sdlc/kubeconfig-local.yaml helm upgrade --kube-context k3d-dev x y
	./scripts/up.sh
stack-test: ## Test
	kubectl --context=k3d-dev get pods
stack-logs: ## Logs
	kubectl --context "k3d-dev" logs x
stack-down: ## Down
	k3d cluster delete dev
