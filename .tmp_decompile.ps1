$ErrorActionPreference = "Stop"
$game = "E:\SteamLibrary\steamapps\common\鬼谷八荒"
[System.Reflection.Assembly]::LoadFrom("$game\MelonLoader\Dependencies\Il2CppAssemblyGenerator\Il2CppAssemblyUnhollower\Mono.Cecil.dll") | Out-Null
$asm = [Mono.Cecil.AssemblyDefinition]::ReadAssembly("$game\MelonLoader\Managed\Assembly-CSharp.dll")
function Dump($n) {
    $t = $asm.MainModule.Types | Where-Object { $_.Name -eq $n } | Select-Object -First 1
    if ($null -eq $t) { Write-Host "=== $n NOT FOUND ==="; return }
    Write-Host "=== $n ==="
    $all = @()
    foreach ($m in ($t.Methods | Where-Object { $_.HasBody })) {
        $c = @()
        foreach ($i in $m.Body.Instructions) {
            $op = $i.Operand
            if ($op -is [Mono.Cecil.MethodReference]) { $c += "$($op.DeclaringType.Name).$($op.Name)" }
            elseif ($op -is [Mono.Cecil.FieldReference]) { $c += "$($op.DeclaringType.Name).$($op.Name)" }
        }
        if ($c.Count -gt 0) { Write-Host "  [$($m.Name)]"; $c | Sort-Object -Unique | Select-Object -First 25 | ForEach-Object { Write-Host "     $_" } }
    }
}
Dump "UnitActionRoleTrains"
Dump "UnitActionRoleDiscovery"
