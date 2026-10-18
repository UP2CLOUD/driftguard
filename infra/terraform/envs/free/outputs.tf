output "api_url" { value = module.api.url }

output "github_webhook_url" {
  description = "Set as the GitHub App webhook URL"
  value       = "${module.api.url}/api/v1/webhooks/github"
}

output "migrate_job" { value = google_cloud_run_v2_job.migrate.name }
