variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-south-1" # Mumbai -- matches the account's console region
}

variable "google_api_key" {
  description = "Gemini API key for the deployed Lambda -- set in terraform.tfvars, never committed"
  type        = string
  sensitive   = true
}

variable "database_url" {
  description = "Neon Postgres connection string (pooled endpoint) for the deployed Lambda"
  type        = string
  sensitive   = true
}

variable "api_key" {
  description = "Shared-secret key the deployed API checks against the X-API-Key header"
  type        = string
  sensitive   = true
}
