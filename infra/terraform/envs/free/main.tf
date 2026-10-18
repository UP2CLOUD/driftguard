# Free-tier deployment: idle cost ≈ €0.
#
# - Cloud Run scale-to-zero, request-based billing (CPU only during requests)
# - PR analyses run inside Cloud Tasks-driven requests, not post-response
#   BackgroundTasks (which get no CPU under request-based billing)
# - No Redis / Celery worker: celery_enabled=false, event stream degrades to no-op
# - Postgres on Neon Free (pgvector), migrations in a Cloud Run Job, not at boot
#
# Prereq: infra/terraform/bootstrap applied (runtime SA, queue, secrets, AR).

terraform {
  required_version = ">= 1.9"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
  backend "gcs" {}
}

provider "google" {
  project = var.gcp_project
  region  = var.region
}

data "google_project" "this" {}

locals {
  service_name = "driftguard-api"
  runtime_sa   = "driftguard-runtime@${var.gcp_project}.iam.gserviceaccount.com"
  # Cloud Run's deterministic URL is known before the service exists, so the
  # service can name itself as Cloud Tasks target/audience without a cycle.
  api_url  = "https://${local.service_name}-${data.google_project.this.number}.${var.region}.run.app"
  queue_id = "projects/${var.gcp_project}/locations/${var.region}/queues/driftguard-analysis"

  # Exactly what the PR review path needs. Every referenced secret must have
  # a version or the deploy fails; Secret Manager's free tier is 6 versions.
  core_secrets = {
    DATABASE_URL           = "driftguard-database-url"
    SECRET_KEY             = "driftguard-secret-key"
    GITHUB_APP_ID          = "driftguard-gh-app-id"
    GITHUB_APP_PRIVATE_KEY = "driftguard-gh-app-pk"
    GITHUB_WEBHOOK_SECRET  = "driftguard-gh-webhook-secret"
  }
}

module "api" {
  source = "../../modules/cloud-run"

  name            = local.service_name
  image           = var.api_image
  region          = var.region
  service_account = local.runtime_sa

  min_instances = 0
  # Cost guardrail: a webhook storm or abuse can't fan out past this.
  max_instances = 2
  # Free tier is 180k vCPU-s : 360k GiB-s, so CPU is the binding limit and
  # 1Gi per vCPU costs nothing extra while leaving headroom for infracost.
  cpu               = "1"
  memory            = "1Gi"
  cpu_idle          = true
  startup_cpu_boost = true
  timeout           = "600s"

  env_vars = {
    ENVIRONMENT                 = "prod"
    RUN_MIGRATIONS_ON_START     = "false"
    CELERY_ENABLED              = "false"
    DB_POOL_SIZE                = "5"
    API_PUBLIC_URL              = local.api_url
    CLOUD_TASKS_QUEUE           = local.queue_id
    CLOUD_TASKS_SERVICE_ACCOUNT = local.runtime_sa
    PUBLIC_BASE_URL             = var.web_url
  }

  secret_env = merge(local.core_secrets, var.extra_secret_env)
}

resource "google_cloud_run_v2_job" "migrate" {
  name                = "driftguard-migrate"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = local.runtime_sa
      max_retries     = 1
      timeout         = "600s"

      containers {
        image   = var.api_image
        command = ["alembic", "upgrade", "head"]

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
        }

        env {
          name  = "ENVIRONMENT"
          value = "prod"
        }

        dynamic "env" {
          for_each = {
            DATABASE_URL = local.core_secrets.DATABASE_URL
            SECRET_KEY   = local.core_secrets.SECRET_KEY
          }
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
      }
    }
  }
}
