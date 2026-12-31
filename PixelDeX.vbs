' Pixel DeX launcher - silent (no console window).
Option Explicit
Dim shell, fso, base, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = base
cmd = "pythonw """ & base & "\pc\pixel_dex.py"""
shell.Run cmd, 0, False
