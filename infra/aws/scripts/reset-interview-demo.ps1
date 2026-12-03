param(
    [string]$Profile = "default",
    [string]$Region = "ap-southeast-1"
)

# Restores only the disposable CS-DEMO-001 case in this project's dedicated RDS.
# The Python command refuses a database containing other organizations or cases.
. "$PSScriptRoot/common.ps1"
Assert-AwsSession -Profile $Profile -Region $Region | Out-Null
$runtime = Get-StackOutputs -StackName CaseResolutionRuntime -Profile $Profile -Region $Region
if ($runtime.ClusterName -ne "case-resolution-copilot-portfolio-cluster") {
    throw "Unexpected demo cluster."
}
$services = @($runtime.ApiServiceName, $runtime.WorkerServiceName, $runtime.SchedulerServiceName)
$temporaryOverride = New-TemporaryFile
try {
    foreach ($service in $services) {
        aws ecs update-service --cluster $runtime.ClusterName --service $service --desired-count 0 --profile $Profile --region $Region --query service.serviceName --output text | Out-Null
    }
    aws ecs wait services-stable --cluster $runtime.ClusterName --services $services --profile $Profile --region $Region
    @{
        containerOverrides = @(@{
            name = "migration"
            command = @(".venv/bin/python", "-m", "scripts.seed_interview_demo", "--reset")
            environment = @(@{name="SUPPORT_COPILOT_INTERVIEW_DEMO_MAINTENANCE";value="true"})
        })
    } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $temporaryOverride.FullName
    $network = "awsvpcConfiguration={subnets=[$($runtime.RuntimeSubnetIds)],securityGroups=[$($runtime.MigrationSecurityGroupId)],assignPublicIp=ENABLED}"
    $task = aws ecs run-task --cluster $runtime.ClusterName --task-definition $runtime.MigrationTaskDefinitionArn --launch-type FARGATE --network-configuration $network --overrides "file://$($temporaryOverride.FullName)" --profile $Profile --region $Region --query 'tasks[0].taskArn' --output text
    if (-not $task -or $task -eq "None") { throw "Reset task did not start." }
    aws ecs wait tasks-stopped --cluster $runtime.ClusterName --tasks $task --profile $Profile --region $Region
    $exitCode = aws ecs describe-tasks --cluster $runtime.ClusterName --tasks $task --profile $Profile --region $Region --query 'tasks[0].containers[0].exitCode' --output text
    if ($exitCode -ne "0") { throw "Reset failed; inspect migration task $task." }
}
finally {
    Remove-Item -LiteralPath $temporaryOverride.FullName -Force -ErrorAction SilentlyContinue
    foreach ($service in $services) {
        aws ecs update-service --cluster $runtime.ClusterName --service $service --desired-count 1 --profile $Profile --region $Region --query service.serviceName --output text | Out-Null
    }
}
aws ecs wait services-stable --cluster $runtime.ClusterName --services $services --profile $Profile --region $Region
$healthy = $false
for ($attempt = 0; $attempt -lt 48; $attempt++) {
    try {
        $response = Invoke-WebRequest "$($runtime.ApiBaseUrl)/api/health/ready" -TimeoutSec 10
        if ($response.StatusCode -eq 200) { $healthy = $true; break }
    } catch { Start-Sleep -Seconds 5 }
}
if (-not $healthy) { throw "Database reset succeeded, but API readiness has not recovered." }
Write-Host "Demo restored: CS-DEMO-001 is new and unassigned, with no analysis, review or action history."
