import ctypes
import glob
import sys
import numpy as np
import win32com.client


_PROGID_PROCESS_NAMES = {
    'Datamine.StudioRM.Application': ('studiorm.exe',),
    'Datamine.Studio.Application': ('studio3.exe',),
    'Datamine.StudioEM.Application': ('studioem.exe',),
}
_ALL_STUDIO_PROCESSES = ('studiorm.exe', 'studio3.exe', 'studioem.exe')


def _find_running_studio(dm_object):
    '''Return ``(is_running, pids)`` for active Studio processes matching ``dm_object``.'''
    target_names = _PROGID_PROCESS_NAMES.get(dm_object, _ALL_STUDIO_PROCESSES)
    running = False
    pids = set()
    try:
        import psutil
        for proc in psutil.process_iter(['name']):
            name = (proc.info.get('name') or '').lower()
            if name in target_names:
                running = True
                pid = getattr(proc, 'pid', None)
                if isinstance(pid, int) and not isinstance(pid, bool):
                    pids.add(pid)
    except Exception:
        pass
    return running, pids


def _extract_dm_app_from_ie_hwnd(hwnd, wm_html_getobject, pythoncom):
    '''Query an ``Internet Explorer_Server`` HWND for ``parentWindow.external`` ``IDmApplication``.'''
    lres = ctypes.c_ssize_t()
    ok = ctypes.windll.user32.SendMessageTimeoutW(
        hwnd, wm_html_getobject, 0, 0, 0x0002, 2000, ctypes.byref(lres)
    )
    if not ok or not lres.value:
        return None
    disp = pythoncom.ObjectFromLresult(lres.value, pythoncom.IID_IDispatch, 0)
    doc = win32com.client.Dispatch(disp)
    parent_win = getattr(doc, 'parentWindow', None)
    ext = getattr(parent_win, 'external', None)
    if ext is None:
        return None
    if getattr(ext, 'IsDmApplication', False):
        return ext
    if getattr(ext, 'IsActivityRuntime', False):
        dm_app = getattr(ext, 'DmApplication', None)
        if getattr(dm_app, 'IsDmApplication', False):
            return dm_app
    return None


def _attach_via_window(pids):
    '''
    Attach to an interactive Studio RM GUI session via its embedded
    ``Internet Explorer_Server`` control (``WM_HTML_GETOBJECT`` -> ``parentWindow.external``).

    Datamine Studio RM 3.x never calls ``RegisterActiveObject``, so Windows ROT
    ``GetActiveObject()`` always fails against GUI-launched Studio RM instances.
    '''
    if not pids:
        return None
    try:
        import pythoncom
        import win32gui
        import win32process
    except Exception:
        return None

    try:
        pythoncom.CoInitialize()
    except Exception:
        pass

    wm_html_getobject = ctypes.windll.user32.RegisterWindowMessageW('WM_HTML_GETOBJECT')
    if not wm_html_getobject:
        return None

    ie_hwnds = []

    def _collect_top(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            return True
        if pid not in pids:
            return True
        try:
            if win32gui.GetClassName(hwnd) == 'Internet Explorer_Server':
                ie_hwnds.append(hwnd)
        except Exception:
            pass

        def _collect_child(chwnd, __):
            try:
                if win32gui.GetClassName(chwnd) == 'Internet Explorer_Server':
                    ie_hwnds.append(chwnd)
            except Exception:
                pass
            return True

        try:
            win32gui.EnumChildWindows(hwnd, _collect_child, None)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_collect_top, None)
    except Exception:
        return None

    fallback = None
    for hwnd in ie_hwnds:
        try:
            app = _extract_dm_app_from_ie_hwnd(hwnd, wm_html_getobject, pythoncom)
        except Exception:
            continue
        if app is None:
            continue
        if getattr(app, 'ActiveProject', None) is not None:
            return app
        if fallback is None:
            fallback = app
    return fallback


def _scriptinit(dm_object, attach_only=True):
    '''
    _scriptinit
    -----------

    Initialize the Studio COM object. Internal function.

    Parameters:
    -----------

    dm_object: str
        Datamine studio COM object to initialize

    attach_only: bool
        If True (default), attaches to an existing running Studio instance via COM
        Running Object Table (ROT) or its embedded GUI window COM bridge. Never
        calls Dispatch() to launch a new headless process.
        If False, attempts existing-instance attachment first and falls back to
        Dispatch() if attachment fails.

    Returns:
    --------

    ActiveX connection
    '''
    try:
        return win32com.client.GetActiveObject(dm_object)
    except Exception as e:
        running, pids = _find_running_studio(dm_object)
        if pids:
            win_app = _attach_via_window(pids)
            if win_app is not None:
                return win_app

        if attach_only:
            if running:
                raise RuntimeError(
                    f"attach_only=True: Datamine Studio RM is not registered in ROT or not running. "
                    f"Datamine Studio process is running, but failed to attach via COM Running Object Table (ROT) "
                    f"or embedded Studio window. Ensure Studio RM is running in the same user session and "
                    f"elevation level as Python with a project/customization pane loaded. ({e})"
                ) from e
            raise RuntimeError(
                f"attach_only=True: Datamine Studio RM is not registered in ROT or not running. "
                f"Datamine Studio process is not running. Please start Studio interactively. ({e})"
            ) from e

    return win32com.client.Dispatch(dm_object)

def studio(version=None, make_dmdir=False, attach_only=True):
    '''
    studio
    ------

    Datamine Studio Initialization.

    Supports: 'Studio3', 'StudioRM', 'StudioRM3.1', 'StudioRM3.2', 'StudioRM3.3',
    and any future 'StudioRM3.x' string, plus 'StudioEM'.

    Parameters:
    -----------

    version: str
        Datamine studio version. Supported values:
          - 'Studio3'       : Datamine Studio version 3
          - 'StudioRM'      : Datamine Studio RM (latest registered)
          - 'StudioRM3.x'   : Datamine Studio RM 3.1, 3.2, 3.3 and any future 3.x release
          - 'StudioEM'      : Datamine Studio EM
          - None            : Auto-detect (tries StudioRM, then Studio3, then StudioEM)

    Notes:
    ------
    Studio RM 3.1+ introduces safer scripting practices. Python win32com.client.Dispatch()
    is unaffected by Studio RM 3.1+ "safer scripting" restrictions and remains the standard
    COM initialization method for all Python automation.

    All StudioRM3.x variants (3.1, 3.2, 3.3, ...) share the same COM ProgID:
    Datamine.StudioRM.Application. The version string is used for documentation and
    logging only, not for COM dispatch selection.
    '''

    oScript = None

    if make_dmdir:
        _make_dmdir()

    if version == 'StudioRM' or (isinstance(version, str) and version.startswith('StudioRM3.')):
        oScript = _scriptinit("Datamine.StudioRM.Application", attach_only=attach_only)
    elif version == 'Studio3':
        oScript = _scriptinit("Datamine.Studio.Application", attach_only=attach_only)
    elif version == 'StudioEM':
        oScript = _scriptinit("Datamine.StudioEM.Application", attach_only=attach_only)
    else:
        # no version given, will try to find a valid version
        last_err = None
        for prog_id in ("Datamine.StudioRM.Application", "Datamine.Studio.Application", "Datamine.StudioEM.Application"):
            try:
                oScript = _scriptinit(prog_id, attach_only=attach_only)
                if oScript is not None:
                    break
            except Exception as e:
                last_err = e
        if oScript is None:
            if last_err and ("running, but failed to attach" in str(last_err) or "attach_only=True" in str(last_err)):
                raise last_err
            raise RuntimeError("No valid Studio version is active")

    return StudioCOMWrapper(oScript) if oScript is not None else None

class StudioCOMWrapper(object):
    """
    Transparent wrapper for Studio RM COM object to map Parsecommand (lowercase)
    to ParseCommand (uppercase) depending on OLE dispatch availability.
    """
    def __init__(self, obj):
        super().__setattr__('_obj', obj)

    def __getattr__(self, name):
        if name == 'Parsecommand':
            return getattr(self._obj, 'ParseCommand', None) or getattr(self._obj, 'Parsecommand')
        return getattr(self._obj, name)

    def __setattr__(self, name, value):
        setattr(self._obj, name, value)


def _make_dmdir():
    
    '''
    _make_dmdir
    -----------
    
    Internal function which creates a local ``_init_.py`` and python file ``dmdir.py`` which contains a list of dm files in the local 
    Datamine project directory passed to variables with name of file without dm file extension and leading and trailing underscores. 
    
    The purpose of the local python file is to facilitate importing the filenames as variables which can be referenced directly in the
    scripts. 
    
    Usage:
    ------
    
    >>>import dmdir as f
    >>>print f._someDmFile_
    someDmFile
    
    The imported variables can be used as inputs in scripts:
    
    >>>from dmstudio import dmcommands
    >>> dmc = dmcommands.init()
    >>> dmc.copy(in_i=f._someDmFile_, out_o='someDmFile2')
    
    '''

    dmdir_init = open('__init__.py', 'w')
    dmdir_init.write("'''\n")
    dmdir_init.write("Initialization file to enable importing of dmdir.py\n")
    dmdir_init.write("'''\n")
    dmdir_init.close()

    dmdir_f = open('dmdir.py', 'w')
    dmdir_f.write("'''\n")
    dmdir_f.write("List of datamine files in active datamine project directory\n")
    dmdir_f.write("\n")
    dmdir_f.write("This file will populate after initializing the script for the first time and will update after each command.\n")
    dmdir_f.write("\n")
    dmdir_f.write("Usage:\n")
    dmdir_f.write("------\n")
    dmdir_f.write("\n")
    dmdir_f.write(">>import dmdir as f\n")
    dmdir_f.write(">>print f._someDmFile_\n")
    dmdir_f.write("someDmFile\n")
    dmdir_f.write("\n")
    dmdir_f.write("'''\n")
    dmdir_f.write("\n")

    filenames = set()
    for ext in ("*.dm", "*.dmx"):
        for infile in glob.glob(ext):
            outname = infile.rsplit('.', 1)[0]
            filenames.add(outname)

    for outname in sorted(filenames):
        dmdir_f.write('_'+ outname + "_='" + outname + "'\n")

    dmdir_f.close()
