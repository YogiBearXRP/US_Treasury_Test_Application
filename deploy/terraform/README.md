# Terraform deployment skeleton

This is a **starting point**, not a turnkey module — federal environments vary
too much (account structure, networking, approved modules) for a single
plug-and-play config. It encodes the parts that are constant across clouds:

- the container image is pulled by digest from the agency's hardened registry;
- non-secret config is set as plain environment variables (see `local.app_env`);
- `ANTHROPIC_API_KEY` and `API_TOKENS` are injected from the platform secret
  store at deploy time and never stored in Terraform state or tfvars;
- the task runs as non-root (uid 10001) with a read-only root filesystem.

Pick the block matching your platform (ECS/Fargate, Azure Container Apps, or
Cloud Run), complete the provider and networking wiring per your enclave's
approved patterns, then `terraform init && terraform plan`.
