"""Fail closed for unexpected external IO in regression children."""
import sys
import socket
def audit(name,args):
    if name=="socket.connect" and args[1][0] not in ("127.0.0.1","::1","localhost"):
        raise PermissionError("External connection blocked in regression.")
sys.addaudithook(audit)
from jarvis import winapi
from jarvis.tools import screens
def blocked(*args,**kwargs):
    raise AssertionError("Unmocked desktop access")
for attr in ("_send","set_cursor","click","focus_window","type_text","press_keys"):
    setattr(winapi,attr,blocked)
winapi.foreground_window=lambda:None
winapi.list_windows=lambda:[]
# Server validation exercises relative pointer deltas against this fake cursor.
winapi.move_cursor_by=lambda dx,dy:(int(dx),int(dy))
screens.grab=blocked
screens._sct=blocked
import PIL.ImageGrab
PIL.ImageGrab.grab=blocked


