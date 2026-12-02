Option Explicit

If WScript.Arguments.Count <> 1 Then WScript.Quit 2

Dim phase, shell, files, runner, powershell, command
phase = WScript.Arguments(0)
Select Case phase
    Case "premarket", "preclose", "postclose"
    Case Else
        WScript.Quit 2
End Select

Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
runner = files.BuildPath(files.GetParentFolderName(WScript.ScriptFullName), "daily_auto.ps1")
powershell = shell.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\WindowsPowerShell\v1.0\powershell.exe"
command = """" & powershell & """ -NoProfile -NonInteractive -WindowStyle Hidden -File """ & runner & """ -Phase " & phase
WScript.Quit shell.Run(command, 0, True)
