SHELL := /bin/sh
.PHONY: helm-lint helm-template kubeconform kube_linter

helm-lint:
	helm lint charts/api

helm-template:
	helm template charts/api

kubeconform:
	kubeconform -strict charts/api

kube_linter: helm-template
	kube-linter lint charts/api
