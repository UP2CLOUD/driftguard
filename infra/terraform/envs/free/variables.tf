variable "gcp_project" { type = string }

variable "region" {
  type        = string
  default     = "europe-west1"
  description = "Tier 1 region — the Cloud Run free tier is applied at Tier 1 pricing."
}

variable "api_image" {
  type        = string
  description = "Container image tag (e.g. europe-west1-docker.pkg.dev/PROJECT/driftguard/api:sha)"
}

variable "web_url" {
  type        = string
  default     = "https://driftguard-blue.vercel.app"
  description = "Frontend origin used in PR comment links."
}

variable "extra_secret_env" {
  type        = map(string)
  default     = { ANTHROPIC_API_KEY = "driftguard-anthropic-key" }
  description = "Optional env var -> Secret Manager id. Each needs a populated version; beyond 6 total versions costs ~$0.06/version/month."
}
