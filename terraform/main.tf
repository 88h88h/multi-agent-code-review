# Deploys api.py (via lambda_handler.py) to AWS Lambda behind an HTTP API
# Gateway. HTTP API (aws_apigatewayv2_*), not the older REST API
# (aws_api_gateway_*), chosen deliberately: cheaper per request and needs
# fewer resources to wire up (no separate resource/method/deployment
# dance) -- this project has no need for REST API's extra features
# (request validators, usage plans, etc).
#
# Secrets (Gemini key, Neon connection string, the API's own shared-secret
# key) are Terraform variables, never hardcoded here -- see variables.tf
# and terraform.tfvars.example. Real values go in a gitignored
# terraform.tfvars, same "you provide it, it's never committed" pattern
# as .env everywhere else in this project.

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Zips ../build (staged by build_lambda.sh, which pip-installs the
# trimmed requirements-lambda.txt plus this project's own code into it)
# -- Terraform doesn't run pip itself, that's a deliberate separation
# between "package the code" and "provision infrastructure".
data "archive_file" "lambda_package" {
  type        = "zip"
  source_dir  = "${path.module}/../build"
  output_path = "${path.module}/build.zip"
}

resource "aws_iam_role" "lambda_exec" {
  name = "multi-agent-review-lambda-exec"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

# AWS-managed policy covering exactly what a basic Lambda needs (write to
# CloudWatch Logs) -- not a broad admin-style policy, least-privilege by
# using the narrowest managed policy that fits rather than hand-rolling one.
resource "aws_iam_role_policy_attachment" "lambda_basic_execution" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_lambda_function" "review_api" {
  function_name    = "multi-agent-code-review"
  role             = aws_iam_role.lambda_exec.arn
  handler          = "lambda_handler.handler"
  runtime          = "python3.12"
  filename         = data.archive_file.lambda_package.output_path
  source_code_hash = data.archive_file.lambda_package.output_base64sha256
  timeout          = 30
  memory_size      = 512

  environment {
    variables = {
      GOOGLE_API_KEY = var.google_api_key
      DATABASE_URL   = var.database_url
      API_KEY        = var.api_key
    }
  }
}

resource "aws_apigatewayv2_api" "http_api" {
  name          = "multi-agent-code-review-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "lambda_integration" {
  api_id                 = aws_apigatewayv2_api.http_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.review_api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "default_route" {
  api_id    = aws_apigatewayv2_api.http_api.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.lambda_integration.id}"
}

resource "aws_apigatewayv2_stage" "default_stage" {
  api_id      = aws_apigatewayv2_api.http_api.id
  name        = "$default"
  auto_deploy = true
}

resource "aws_lambda_permission" "api_gateway_invoke" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.review_api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/*"
}
