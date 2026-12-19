# 抓一张全屏到 PNG。真机验证时"我看到的就是你看到的"，比互相描述靠谱。
# 跑法： powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev/shot.ps1 [-Out 路径]
param([string]$Out = "$env:TEMP\aiword_shot.png")
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
# Without this, PowerShell is a DPI-unaware process: VirtualScreen reports the
# scaled 1707x960 and the capture only covers the top-left of a 2560x1440 screen.
Add-Type @"
using System;using System.Runtime.InteropServices;
public class Dpi{[DllImport("user32.dll")]public static extern bool SetProcessDPIAware();}
"@
[Dpi]::SetProcessDPIAware() | Out-Null
$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.X, $bounds.Y, 0, 0, $bmp.Size)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "saved $Out $($bounds.Width)x$($bounds.Height)"
