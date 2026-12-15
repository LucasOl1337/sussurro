"""StatusNotifierItem do Sussurro para a sessao Omarchy."""

from pathlib import Path
import sys

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sussurro_ipc import ipc_send


WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
OBJECT = "/StatusNotifierItem"
INTROSPECTION = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Category" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <method name="Activate">
      <arg type="i" direction="in"/>
      <arg type="i" direction="in"/>
    </method>
  </interface>
</node>
"""

PROPERTIES = {
    "Id": GLib.Variant("s", "sussurro"),
    "Title": GLib.Variant("s", "Sussurro"),
    "Category": GLib.Variant("s", "ApplicationStatus"),
    "Status": GLib.Variant("s", "Active"),
    "IconName": GLib.Variant("s", "sussurro"),
    "ItemIsMenu": GLib.Variant("b", False),
}


def get_property(_connection, _sender, _object, _interface, name):
    return PROPERTIES[name]


def activate(_connection, _sender, _object, _interface, _method, _params, reply):
    try:
        ipc_send("show")
    except OSError:
        reply.return_dbus_error("org.sussurro.Unavailable", "Sussurro indisponível.")
        return
    reply.return_value(None)


def register(connection, future):
    try:
        connection.call_finish(future)
    except GLib.Error as error:
        print(f"Sussurro tray registration failed: {error.message}", file=sys.stderr)


def watcher_appeared(connection, name, _owner):
    connection.call(
        name, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
        GLib.Variant("(s)", (OBJECT,)), None, Gio.DBusCallFlags.NONE, 5000,
        None, register,
    )


def main():
    interface = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION).lookup_interface(ITEM)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.register_object(OBJECT, interface, activate, get_property, None)
    Gio.bus_watch_name_on_connection(
        bus, WATCHER, Gio.BusNameWatcherFlags.NONE, watcher_appeared, None,
    )
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
