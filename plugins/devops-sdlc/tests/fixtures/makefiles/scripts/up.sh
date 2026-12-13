#!/bin/sh
# KUBECONFIG=/tmp/ignored.yaml in a comment is not a command
kubectl --kubeconfig target/do-sdlc/kubeconfig-local.yaml --context k3d-dev apply -f x.yaml
