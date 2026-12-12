Option Explicit

Dim fso, shell, here, serverPath, requirementsPath, cleanupPath
Dim appUrl, installCmd, serverCmd, browserCmd, logPath, installLog, cleanupCmd
Dim ready, attempt, request, rc, commandLine, lastError, lastResponse, lastStatus

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
serverPath = fso.BuildPath(here, "server.py")
requirementsPath = fso.BuildPath(here, "requirements.txt")
cleanupPath = fso.BuildPath(here, "stop_existing_companion.ps1")
logPath = fso.BuildPath(here, "launcher.log")
installLog = fso.BuildPath(here, "install.log")
appUrl = "https://message-studio-one.vercel.app/"
shell.CurrentDirectory = here

Sub LogLine(message)
  On Error Resume Next
  Dim file
  Set file = fso.OpenTextFile(logPath, 8, True)
  file.WriteLine Now & " " & message
  file.Close
  On Error GoTo 0
End Sub

LogLine "Launcher started from " & here

If Not fso.FileExists(serverPath) Or Not fso.FileExists(requirementsPath) Or Not fso.FileExists(cleanupPath) Then
  LogLine "Missing server.py or requirements.txt"
  MsgBox "The Message Studio companion files are incomplete." & vbCrLf & _
         "Expected server.py, requirements.txt, and stop_existing_companion.ps1 in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

' Stop whichever Message Studio companion owns port 8765, even if it was
' launched from a previous extracted folder. The helper refuses to stop any
' process that is not a Python companion/server.py process.
cleanupCmd = "powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File " & _
             Chr(34) & cleanupPath & Chr(34)
LogLine "Checking and clearing any stale Message Studio listener on port 8765"
rc = shell.Run(cleanupCmd, 0, True)
If rc <> 0 Then
  LogLine "Stale companion cleanup failed with exit code " & rc
  MsgBox "Message Studio couldn't safely clear the old companion on port 8765." & vbCrLf & vbCrLf & _
         "See launcher.log in this folder. No unrelated process was stopped.", _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If
WScript.Sleep 500

' Install only the dependencies the current companion actually imports.
installCmd = "cmd /c py -3 -m pip install --disable-pip-version-check --quiet -r " & _
             Chr(34) & requirementsPath & Chr(34) & " > " & Chr(34) & installLog & Chr(34) & " 2>&1"
LogLine "Installing companion dependencies"
rc = shell.Run(installCmd, 0, True)
If rc <> 0 Then
  LogLine "Dependency installation failed with exit code " & rc
  MsgBox "Message Studio couldn't install its Windows companion packages." & vbCrLf & _
         "Check install.log in this folder for details.", vbExclamation, "Message Studio"
  WScript.Quit 1
End If

' This is the same hidden pyw launch style from the ZIP the user confirmed worked.
serverCmd = "cmd /c start """" /b pyw -3 " & Chr(34) & serverPath & Chr(34)
LogLine "Launching companion with the known-good pyw command"
shell.Run serverCmd, 0, False

' Poll for up to 30 seconds. The earlier launcher only waited about six seconds,
' which can be too short on a cold Python start or a slower PC.
ready = False
lastError = "No response from local companion yet."
lastResponse = ""
lastStatus = ""
For attempt = 1 To 60
  On Error Resume Next
  Set request = CreateObject("WinHttp.WinHttpRequest.5.1")
  request.SetTimeouts 300, 300, 500, 500
  request.Open "GET", "http://127.0.0.1:8765/status", False
  request.Send
  If Err.Number = 0 Then
    lastStatus = CStr(request.Status)
    lastResponse = CStr(request.ResponseText)
    If request.Status = 200 And InStr(1, lastResponse, "2026.12.12.4", vbTextCompare) > 0 Then
      ready = True
    ElseIf request.Status = 200 Then
      lastError = "A different companion version is answering on port 8765."
    Else
      If lastStatus = "404" Then
        lastError = "An older companion still owns port 8765 and does not provide /status."
      Else
        lastError = "HTTP " & lastStatus & " from local companion."
      End If
    End If
  Else
    lastError = Err.Description
  End If
  Err.Clear
  On Error GoTo 0
  If ready Then Exit For
  WScript.Sleep 500
Next

If Not ready Then
  LogLine "Startup verification failed. status=" & lastStatus & " error=" & lastError & " body=" & lastResponse
  MsgBox "Message Studio couldn't confirm that the updated companion started." & vbCrLf & vbCrLf & _
         "Last check: " & lastError & vbCrLf & _
         "See companion.log, launcher.log, and install.log in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

LogLine "Companion ready after " & attempt & " checks. Opening Message Studio."

browserCmd = "cmd /c start """" msedge --app=" & appUrl & _
             " || start """" chrome --app=" & appUrl & _
             " || start """" " & appUrl
shell.Run browserCmd, 0, False
LogLine "Launcher completed"
