Option Explicit

Dim fso, shell, wmi, processes, process, here, serverPath, requirementsPath
Dim appUrl, installCmd, serverCmd, browserCmd, commandLine
Dim ready, attempt, request, rc

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
serverPath = fso.BuildPath(here, "server.py")
requirementsPath = fso.BuildPath(here, "requirements.txt")
appUrl = "https://message-studio-one.vercel.app/"
shell.CurrentDirectory = here

If Not fso.FileExists(serverPath) Or Not fso.FileExists(requirementsPath) Then
  MsgBox "The Message Studio companion files are incomplete." & vbCrLf & _
         "Expected server.py and requirements.txt in:" & vbCrLf & here, _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

' Stop older hidden copies of this exact companion before replacing them.
' Without this, the old pythonw.exe keeps port 8765 open and the new server
' silently fails to start, making edits to server.py appear to have no effect.
On Error Resume Next
Set wmi = GetObject("winmgmts:{impersonationLevel=impersonate}!\\.\root\cimv2")
If Err.Number = 0 Then
  Set processes = wmi.ExecQuery("SELECT ProcessId, Name, CommandLine FROM Win32_Process " & _
    "WHERE Name='python.exe' OR Name='pythonw.exe' OR Name='py.exe' OR Name='pyw.exe'")
  If Err.Number = 0 Then
    For Each process In processes
      commandLine = ""
      If Not IsNull(process.CommandLine) Then commandLine = CStr(process.CommandLine)
      If InStr(1, commandLine, serverPath, vbTextCompare) > 0 Then
        process.Terminate 0
      End If
    Next
  End If
End If
Err.Clear
On Error GoTo 0
WScript.Sleep 900

' Install/refresh the small set of dependencies quietly.
installCmd = "cmd /c py -3 -m pip install --disable-pip-version-check --quiet -r " & _
             Chr(34) & requirementsPath & Chr(34)
rc = shell.Run(installCmd, 0, True)
If rc <> 0 Then
  MsgBox "Message Studio couldn't install its Windows companion packages." & vbCrLf & _
         "Install Python 3 for Windows and try again." & vbCrLf & _
         "Details are in the Python/pip installation output.", vbExclamation, "Message Studio"
  WScript.Quit 1
End If

' Launch the companion without a console window.
serverCmd = "cmd /c start """" /b pyw -3 " & Chr(34) & serverPath & Chr(34)
shell.Run serverCmd, 0, False

' Confirm that the new version actually owns port 8765 before opening the UI.
ready = False
For attempt = 1 To 24
  On Error Resume Next
  Set request = CreateObject("MSXML2.ServerXMLHTTP.6.0")
  request.setTimeouts 300, 300, 300, 300
  request.Open "GET", "http://127.0.0.1:8765/status", False
  request.Send
  If Err.Number = 0 Then
    If request.Status = 200 Then
      If InStr(1, request.ResponseText, "2026.12.12.3", vbTextCompare) > 0 Then ready = True
    End If
  End If
  Err.Clear
  On Error GoTo 0
  If ready Then Exit For
  WScript.Sleep 250
Next

If Not ready Then
  MsgBox "The updated Message Studio companion did not start." & vbCrLf & _
         "Open companion.log in this folder for details. If another copy is still running, " & _
         "close it from Task Manager and run this launcher again.", _
         vbCritical, "Message Studio"
  WScript.Quit 1
End If

' Open the web app in an app-style browser window when supported.
browserCmd = "cmd /c start """" msedge --app=" & appUrl & _
             " || start """" chrome --app=" & appUrl & _
             " || start """" " & appUrl
shell.Run browserCmd, 0, False
