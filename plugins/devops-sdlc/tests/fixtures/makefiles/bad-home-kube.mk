.PHONY: stack-up stack-test stack-logs stack-down

stack-up: ## Create the local cluster and deploy the service
	k3d cluster create dev
stack-test: ## Run the stack tests
	tilt ci
stack-logs: ## Show logs of SERVICE
	kubectl --context k3d-dev logs deploy/$(SERVICE)
stack-down: ## Delete the local cluster
	kubectl --kubeconfig ~/.kube/config get pods
	k3d cluster delete dev
