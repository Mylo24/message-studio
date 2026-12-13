Option Explicit

Dim fso, shell, here, serverPath, requirementsPath, cleanupPath
Dim appUrl, installCmd, serverCmd, browserCmd, logPath, installLog, cleanupCmd
Dim ready, attempt, request, rc, lastError, lastResponse, lastStatus, existingMode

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

Function TryGet(url, ByRef httpStatus, ByRef responseBody)
  On Error Resume Next
  Err.Clear
  Set request = CreateObject("WinHttp.WinHttpRequest.5.1")
  request.SetTimeouts 500, 500, 1000, 1000
  request.Open "GET", url, False
  request.Send
  If Err.Number = 0 Then
    httpStatus = CLng(request.Status)
    responseBody = CStr(request.ResponseText)
    TryGet = True
  Else
    httpStatus = 0
    responseBody = Err.Description
    TryGet = False
  End If
  Err.Clear
  On Error GoTo 0
End Function

Function ExistingCompanionMode()
  Dim statusCode, body, ok
  ExistingCompanionMode = ""

  ok = TryGet("http://127.0.0.1:8765/status", statusCode, body)
  If ok And statusCode = 200 Then
    If InStr(1, body, "message-studio-companion", vbTextCompare) > 0 Then
      ExistingCompanionMode = "current"
      Exit Function
    End If
  End If

  ' Legacy hotkey build: /events + /health.
  ok = TryGet("http://127.0.0.1:8765/events", statusCode, body)
  If ok And statusCode = 200 Then
    If InStr(1, body, """ok""", vbTextCompare) > 0 And _
       InStr(1, body, """events""", vbTextCompare) > 0 Then
      ExistingCompanionMode = "legacy-events"
      Exit Function
    End If
  End If

  ' Earlier working desktop-sender build: /health + /send only.
  ' /health intentionally returns HTTP 503 when Discord is not open; that
  ' still proves this is our companion and it must be reused, not killed.
  ok = TryGet("http://127.0.0.1:8765/health", statusCode, body)
  If ok And (statusCode = 200 Or statusCode = 503) Then
    If InStr(1, body, """ok""", vbTextCompare) > 0 And _
       (InStr(1, body, """discord""", vbTextCompare) > 0 Or _
        InStr(1, body, """sent""", vbTextCompare) > 0 Or _
        InStr(1, body, "Discord desktop was not found", vbTextCompare) > 0) Then
      ExistingCompanionMode = "legacy-health"
      Exit Function
    End If
  End If
End Function

Sub OpenMessageStudio()
  browserCmd = "cmd /c start """" msedge --app=" & appUrl & _
               " || start """" chrome --app=" & appUrl & _
               " || start """" " & appUrl
  shell.Run browserCmd, 0, False
  LogLine "Opened Message Studio in browser app window."
End Sub

LogLine "Launcher started from " & here

If Not fso.FileExists(serverPath) Or Not fso.FileExists(requirementsPath) Then
  LogLine "Missing server.py or requirements.txt"
  MsgBox "The Message Studio companion files are incomplete." & vbCrLf & _
         "Expected server.py and requirements.txt in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

' Reuse a known Message Studio listener before attempting cleanup. This avoids
' killing a companion that is already valid but was extracted in another folder.
existingMode = ExistingCompanionMode()
If existingMode <> "" Then
  LogLine "Reusing existing " & existingMode & " Message Studio companion on port 8765."
  OpenMessageStudio
  WScript.Quit 0
End If

If Not fso.FileExists(cleanupPath) Then
  LogLine "No recognized companion on port 8765 and cleanup helper is missing."
  MsgBox "Message Studio cannot identify the program using port 8765." & vbCrLf & _
         "Restore stop_existing_companion.ps1 to this companion folder, then try again.", _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

cleanupCmd = "powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File " & _
             Chr(34) & cleanupPath & Chr(34)
LogLine "No compatible companion found; running safe stale-process cleanup."
rc = shell.Run(cleanupCmd, 0, True)
If rc <> 0 Then
  LogLine "Stale companion cleanup failed with exit code " & rc
  MsgBox "Message Studio found an unknown process using port 8765 and refused to stop it." & vbCrLf & vbCrLf & _
         "No unrelated process was terminated. See launcher.log for details in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

' Install dependencies only when a new companion process is required.
installCmd = "cmd /c py -3 -m pip install --disable-pip-version-check --quiet -r " & _
             Chr(34) & requirementsPath & Chr(34) & " > " & Chr(34) & installLog & Chr(34) & " 2>&1"
LogLine "Installing companion dependencies."
rc = shell.Run(installCmd, 0, True)
If rc <> 0 Then
  LogLine "Dependency installation failed with exit code " & rc
  MsgBox "Message Studio couldn't install its Windows companion packages." & vbCrLf & _
         "Check install.log in this folder for details.", vbExclamation, "Message Studio"
  WScript.Quit 1
End If

serverCmd = "cmd /c start """" /b pyw -3 " & Chr(34) & serverPath & Chr(34)
LogLine "Launching companion with pyw."
shell.Run serverCmd, 0, False

ready = False
lastError = "No response from local companion yet."
lastResponse = ""
lastStatus = ""
For attempt = 1 To 60
  If TryGet("http://127.0.0.1:8765/status", lastStatus, lastResponse) Then
    If lastStatus = 200 And InStr(1, lastResponse, "message-studio-companion", vbTextCompare) > 0 Then
      ready = True
      Exit For
    Else
      lastError = "HTTP " & lastStatus & " from local companion. " & lastResponse
    End If
  Else
    lastError = lastResponse
  End If
  WScript.Sleep 500
Next

If Not ready Then
  LogLine "Startup verification failed. status=" & lastStatus & " error=" & lastError
  MsgBox "Message Studio couldn't confirm that its companion started." & vbCrLf & vbCrLf & _
         "Last check: " & lastError & vbCrLf & _
         "See companion.log, launcher.log and install.log in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

LogLine "New companion ready after " & attempt & " checks."
OpenMessageStudio
WScript.Quit 0
