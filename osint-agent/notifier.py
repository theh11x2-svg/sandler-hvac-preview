"""Local alert delivery: terminal output, terminal bell, and native OS
desktop notifications. No network, no tokens.
"""

import platform
import shutil
import subprocess
import sys

_RESET = "\033[0m"
_COLOR = {
    "CRITICAL": "\033[1;37;41m",
    "HIGH": "\033[1;31m",
    "MEDIUM": "\033[1;33m",
    "INFO": "\033[1;36m",
}


def console_alert(alert):
    use_color = sys.stdout.isatty()
    color = _COLOR.get(alert["severity"], "") if use_color else ""
    reset = _RESET if use_color else ""
    head = "%s[%s] %s%s" % (color, alert["severity"], alert["category"], reset)

    print()
    print(head + "  " + alert["title"])
    meta = "  source: %s" % alert["source"]
    if alert.get("direction") == "escalation":
        meta += "  |  TENSIONS RISING"
    elif alert.get("direction") == "de-escalation":
        meta += "  |  TENSIONS EASING"
    if alert.get("published"):
        meta += "  |  %s" % alert["published"]
    print(meta)
    print("  " + alert["url"])
    sys.stdout.flush()


def terminal_bell():
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except Exception:
        pass


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _windows_toast(title, message):
    script = (
        '$ErrorActionPreference = "Stop"; '
        "$title = %s; $body = %s; "
        "try { "
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null; "
        "$tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
        '$t = $tpl.GetElementsByTagName("text"); '
        "$t.Item(0).AppendChild($tpl.CreateTextNode($title)) | Out-Null; "
        "$t.Item(1).AppendChild($tpl.CreateTextNode($body)) | Out-Null; "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($tpl); "
        '[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("OSINT Agent").Show($toast); '
        "} catch { "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Warning; $n.Visible = $true; "
        "$n.ShowBalloonTip(10000, $title, $body, [System.Windows.Forms.ToolTipIcon]::Warning); "
        "Start-Sleep -Seconds 6; $n.Dispose(); }"
    ) % (_ps_quote(title), _ps_quote(message))
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        check=False, capture_output=True, timeout=25,
    )


def desktop_notify(title, message):
    """Best-effort native desktop notification. Silently degrades if the OS
    has no notification facility available."""
    system = platform.system()
    try:
        if system == "Darwin":
            body = message.replace('"', "'")
            head = title.replace('"', "'")
            subprocess.run(
                ["osascript", "-e",
                 'display notification "%s" with title "%s"' % (body, head)],
                check=False, capture_output=True, timeout=10,
            )
        elif system == "Linux":
            if shutil.which("notify-send"):
                subprocess.run(
                    ["notify-send", "-u", "critical", title, message],
                    check=False, capture_output=True, timeout=10,
                )
        elif system == "Windows":
            _windows_toast(title, message)
    except Exception:
        pass
