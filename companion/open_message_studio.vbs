Option Explicit
Dim fso, shell, here, companionDir, pythonCheck, installCmd, serverCmd, appUrl, browserCmd, rc
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
companionDir = here
appUrl = "https://message-studio-one.vercel.app/"
shell.CurrentDirectory = companionDir

' Install companion dependencies quietly. Requires Python 3 and the Python launcher.
installCmd = "cmd /c py -3 -m pip install --disable-pip-version-check --quiet -r """ & companionDir & "\requirements.txt"""
rc = shell.Run(installCmd, 0, True)
If rc <> 0 Then
  MsgBox "Message Studio needs Python 3 to run its Windows companion." & vbCrLf & _
         "Install Python from https://www.python.org/downloads/windows/ and try again.", _
         vbExclamation, "Message Studio"
  WScript.Quit 1
End If

' Start the local bridge with pythonw so no console window appears.
serverCmd = "cmd /c start """" /b pyw -3 """ & companionDir & "\server.py"""
shell.Run serverCmd, 0, False

' Open Message Studio in an app-style browser window where supported.
browserCmd = "cmd /c start """" msedge --app=" & appUrl & " || start """" chrome --app=" & appUrl & " || start """" " & appUrl
shell.Run browserCmd, 0, False
