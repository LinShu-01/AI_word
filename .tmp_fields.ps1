$game = "E:\SteamLibrary\steamapps\common\鬼谷八荒"
[System.Reflection.Assembly]::LoadFrom("$game\MelonLoader\Dependencies\Il2CppAssemblyGenerator\Il2CppAssemblyUnhollower\Mono.Cecil.dll") | Out-Null
$asm = [Mono.Cecil.AssemblyDefinition]::ReadAssembly("$game\MelonLoader\Managed\Assembly-CSharp.dll")
Write-Host "=== 类型名含 ActionMgr / ActionManager ==="
$asm.MainModule.Types | Where-Object { $_.Name -match "ActionMgr|ActionManager" } | ForEach-Object { Write-Host "  $($_.Name)" }
Write-Host "=== WorldUnitBase 全部实例字段（剥前缀，只列前 40）==="
$t = $asm.MainModule.Types | Where-Object { $_.Name -eq "WorldUnitBase" } | Select-Object -First 1
$t.Fields | Where-Object { $_.Name -like "NativeFieldInfoPtr_*" } | Select-Object -First 40 | ForEach-Object { Write-Host "  $($_.Name -replace '^NativeFieldInfoPtr_','')" }
