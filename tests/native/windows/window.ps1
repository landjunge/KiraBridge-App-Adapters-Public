# A window whose button writes a file: the independent witness for UI Automation.
param([string]$Witness)
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object System.Windows.Forms.Form
$form.Text = 'kbaa-window'
$button = New-Object System.Windows.Forms.Button
$button.Name = 'go'
$button.Text = 'Go'
$button.Add_Click({ Set-Content -Path $Witness -Value 'clicked' })
$form.Controls.Add($button)
[System.Windows.Forms.Application]::Run($form)
