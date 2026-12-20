# PawShield AWS Preflight & Validation Check (Read-Only - Never Deploys)
# Usage:
#   powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1
#   powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1 -ParamFile aws/infrastructure/parameters/dev.json.example

param(
  [string]$ParamFile = 'aws/infrastructure/parameters/dev.json.example'
)

$ErrorActionPreference = 'Continue'
$failures = 0

Write-Host '=== PawShield Member 4 Preflight Check ==='

$requiredPaths = @(
  'aws/infrastructure/template.yaml',
  'aws/infrastructure/samconfig.toml.example',
  'aws/.env.example',
  'aws/lambda/processing_entrypoint.py',
  'aws/scripts/smoke_test.py',
  'aws/ADR-001-aws-mvp-architecture.md',
  'aws/INTEGRATION_CHECKLIST.md',
  'shared/contracts/api-spec.yaml',
  'shared/contracts/report-schema.json',
  'shared/contracts/ai-result-schema.json',
  'docs/DATABASE_SCHEMA.md',
  'docs/OPEN_DECISIONS.md'
)

Write-Host "`n[1] Required files:"
foreach ($p in $requiredPaths) {
  if (Test-Path $p) {
    Write-Host "  OK: $p"
  } else {
    Write-Host "  MISSING: $p"
    $failures++
  }
}

Write-Host "`n[2] Parameter file validation ($ParamFile):"
$requiredParamKeys = @(
  'Environment', 'ResourcePrefix', 'OwnerTag', 'LambdaRuntime',
  'BackendLambdaMemoryMb', 'BackendLambdaTimeoutSeconds',
  'ProcessingLambdaMemoryMb', 'ProcessingLambdaTimeoutSeconds',
  'AllowedCorsOrigins', 'AuthMode', 'WeatherProvider',
  'PresignedUrlTtlSeconds', 'MaxImageSizeBytes'
)
if (Test-Path $ParamFile) {
  try {
    $params = Get-Content -Path $ParamFile -Raw | ConvertFrom-Json
    $map = @{}
    foreach ($item in $params) { $map[$item.ParameterKey] = [string]$item.ParameterValue }
    foreach ($key in $requiredParamKeys) {
      if ($map.ContainsKey($key) -and $map[$key].Trim() -ne '') {
        Write-Host "  OK: $key=$($map[$key])"
      } else {
        Write-Host "  FAIL: missing or empty required parameter '$key'"
        $failures++
      }
    }
    $envName = $map['Environment']
    $cors = $map['AllowedCorsOrigins']
    if ($cors -match '\*') {
      Write-Host "  FAIL: AllowedCorsOrigins must not contain '*'"
      $failures++
    }
    if ($envName -eq 'prod' -and ($cors -match 'localhost|127\.0\.0\.1')) {
      Write-Host "  FAIL: prod AllowedCorsOrigins must not contain localhost"
      $failures++
    }
    if ($envName -eq 'prod' -and $map['AuthMode'] -eq 'disabled') {
      Write-Host "  WARN: prod AuthMode is 'disabled' - enable jwt_hs256/cognito before public launch"
    }
  } catch {
    Write-Host "  FAIL: invalid JSON in $ParamFile : $($_.Exception.Message)"
    $failures++
  }
} else {
  Write-Host "  FAIL: parameter file not found: $ParamFile"
  $failures++
}

Write-Host "`n[3] Hardcoded secret / account-ID hygiene check (aws/infrastructure/template.yaml):"
$tpl = Get-Content -Path 'aws/infrastructure/template.yaml' -Raw
$acctHits = [regex]::Matches($tpl, '\b\d{12}\b').Count
$keyHits = [regex]::Matches($tpl, 'AKIA[0-9A-Z]{16}').Count
if ($acctHits -eq 0 -and $keyHits -eq 0) {
  Write-Host '  OK: 0 hardcoded 12-digit account IDs, 0 AWS access key patterns'
} else {
  Write-Host "  FAIL: accountIds=$acctHits, accessKeyPatterns=$keyHits"
  $failures++
}

Write-Host "`n[4] Merge readiness (needed before sam build):"
foreach ($f in @('backend/app/main.py', 'ai-service/handlers/processing_handler.py', 'frontend/package.json')) {
  if (Test-Path $f) { Write-Host "  MERGED: $f" } else { Write-Host "  NOT MERGED YET: $f" }
}
Write-Host '  Lambda bundle check (run aws/scripts/build_lambda_bundles.ps1 before sam build):'
foreach ($b in @('aws/build/backend/care_gap/aggregation.py', 'aws/build/backend/matching/distance.py', 'aws/build/backend/weather/provider.py', 'aws/build/processing/processing_entrypoint.py')) {
  if (Test-Path $b) { Write-Host "  OK: $b" } else { Write-Host "  NOT BUILT YET: $b" }
}

Write-Host "`n[5] Gitignore safety check:"
foreach ($ig in @('.env', 'aws/.env', '.aws-sam/', 'aws/build/', 'aws/infrastructure/samconfig.toml', 'aws/infrastructure/parameters/dev.json')) {
  $hit = git check-ignore $ig 2>$null
  if ($hit) { Write-Host "  OK: $ig is gitignored" } else { Write-Host "  FAIL: $ig is NOT gitignored"; $failures++ }
}

Write-Host "`n[6] CLI tools & optional AWS deployer identity check:"
foreach ($cmd in @('aws', 'sam', 'docker', 'cfn-lint', 'python', 'py', 'node')) {
  $found = Get-Command $cmd -ErrorAction SilentlyContinue
  if ($found) { Write-Host "  FOUND: $cmd ($($found.Source))" } else { Write-Host "  MISSING: $cmd" }
}
if (Get-Command 'aws' -ErrorAction SilentlyContinue) {
  Write-Host '  Checking AWS caller identity (read-only)...'
  aws sts get-caller-identity --output table 2>&1 | Out-Host
  Write-Host '  Verify IAM permissions cover: cloudformation, s3, dynamodb, lambda, apigateway, iam (CAPABILITY_NAMED_IAM), sqs, logs, cloudwatch, ssm'
} else {
  Write-Host '  SKIPPED AWS permission check (aws CLI not installed).'
}

Write-Host "`nSummary: failures=$failures (no AWS resources were created or modified)."
if ($failures -gt 0) { exit 1 }
exit 0
