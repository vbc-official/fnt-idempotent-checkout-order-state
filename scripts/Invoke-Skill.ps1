<#
.SYNOPSIS
PowerShell runner for standalone skill repository fnt-idempotent-checkout-order-state.
#>
[CmdletBinding()]
param(
    [ValidateSet('Info', 'Checklist', 'Template', 'Validate', 'InstallLocal')]
    [string]$Mode = 'Info',
    [string]$Path = '',
    [string]$TargetDir = '.agents/skills/fnt-idempotent-checkout-order-state'
)

$ErrorActionPreference = 'Stop'
$SkillId = '416'
$SkillSlug = 'fnt-idempotent-checkout-order-state'
$RepoUrl = 'https://github.com/vbc-official/fnt-idempotent-checkout-order-state.git'

$RequiredInputs = @(
    @{ Field = 'Sơ đồ trạng thái đơn hàng (Order States)'; Detail = 'Danh sách đầy đủ trạng thái: DRAFT, PENDING_PAYMENT, PAID, CONFIRMED, PACKING, SHIPPING, DELIVERED, COMPLETED, CANCELLED, REFUNDED.' },
    @{ Field = 'Ma trận chuyển đổi hợp lệ'; Detail = 'Quy định rõ từ trạng thái A được phép chuyển sang các trạng thái B nào và bởi tác nhân nào (User, Admin, Webhook, Cron).' },
    @{ Field = 'Cơ chế lưu Idempotency Key'; Detail = 'Redis hoặc bảng `idempotency_keys` lưu key, request_hash, trạng thái đang xử lý (LOCKED) và response đã lưu.' },
    @{ Field = 'Chính sách hoàn trả tài nguyên khi hủy'; Detail = 'Quy tắc nhả tồn kho (release stock), hoàn voucher và hoàn tiền ví khi đơn chuyển sang CANCELLED.' }
)
$Checklist = @(
    'Tài liệu và code OrderStateMachine với đầy đủ ma trận chuyển đổi hợp lệ.',
    'Idempotency Middleware (Redis/Postgres) kiểm tra key, request hash và cache response.',
    'Cập nhật DB theo cơ chế Optimistic Lock (`version`) + bảng `order_state_logs`.',
    'Integration test mô phỏng 2 luồng xung đột: khách bấm hủy đơn đồng thời với admin xác nhận đơn.'
)

switch ($Mode) {
    'Info' {
        [PSCustomObject]@{
            Id = $SkillId
            Slug = $SkillSlug
            Title = 'Thiết kế máy trạng thái đơn hàng và chống tạo đơn trùng (Idempotency Key)'
            Category = 'Tích hợp Web/App & Fintech Việt Nam'
            RequiredInputs = $RequiredInputs.Count
            ChecklistItems = $Checklist.Count
            CloneCommand = "git clone $RepoUrl $TargetDir"
        } | Format-List
    }
    'Checklist' {
        for ($i = 0; $i -lt $Checklist.Count; $i++) {
            Write-Output ("{0}. [ ] {1}" -f ($i + 1), $Checklist[$i])
        }
    }
    'Template' {
        $outPath = if ($Path) { $Path } else { "$SkillSlug-input.json" }
        $tpl = [ordered]@{}
        foreach ($item in $RequiredInputs) { $tpl[$item.Field] = '' }
        $tpl | ConvertTo-Json -Depth 4 | Set-Content -Path $outPath -Encoding UTF8
        Write-Output "Created template at $outPath"
    }
    'Validate' {
        if (-not $Path -or -not (Test-Path $Path)) { throw "Provide an existing JSON file via -Path." }
        $payload = Get-Content -Path $Path -Raw -Encoding UTF8 | ConvertFrom-Json
        $missing = @()
        $present = @()
        foreach ($item in $RequiredInputs) {
            $f = $item.Field
            $val = $payload.$f
            if ($null -eq $val -or [string]::IsNullOrWhiteSpace([string]$val)) { $missing += $f } else { $present += $f }
        }
        [PSCustomObject]@{ Skill = $SkillSlug; Ready = ($missing.Count -eq 0); Present = $present; Missing = $missing } | ConvertTo-Json -Depth 4
        if ($missing.Count -gt 0) { exit 2 }
    }
    'InstallLocal' {
        git clone $RepoUrl $TargetDir
    }
}
