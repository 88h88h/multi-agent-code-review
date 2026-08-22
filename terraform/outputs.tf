output "api_endpoint" {
  description = "Public URL of the deployed review API (Streamlit dashboard calls this)"
  value       = aws_apigatewayv2_api.http_api.api_endpoint
}
