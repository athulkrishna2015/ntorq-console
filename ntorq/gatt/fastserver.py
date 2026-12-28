"""dbus-fast GATT server for the simulator (local test harness copy).

Mirrors the interface the old lost fastserver exposed:
FastGattServer(cluster, on_connect, on_disconnect), await start(),
notify(raw) -> bool, await stop(). Uses the modern BlueZ application
registration (RegisterApplication + GetManagedObjects + advertisement),
which is what current BlueZ accepts; upstream's RegisterService-based
server.py is rejected by this host's BlueZ.
"""
from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method

BASE_PATH = "/ntorq"
SERVICE_PATH = f"{BASE_PATH}/service0"
WRITE_PATH = f"{SERVICE_PATH}/char0"
READ_PATH = f"{SERVICE_PATH}/char1"
CCCD_PATH = f"{READ_PATH}/desc0"
ADV_PATH = f"{BASE_PATH}/advertisement0"
SERVICE_UUID = "5456534D-5647-5341-5342-454E544F5251"
WRITE_UUID = "00005352-0000-1000-8000-00805f9b34fb"
READ_UUID = "00005354-0000-1000-8000-00805f9b34fb"
CCCD_UUID = "00002902-0000-1000-8000-00805f9b34fb"
SVC_IFACE = "org.bluez.GattService1"
CHAR_IFACE = "org.bluez.GattCharacteristic1"
DESC_IFACE = "org.bluez.GattDescriptor1"
APP_IFACE = "org.bluez.GattApplication1"
ADV_IFACE = "org.bluez.LEAdvertisement1"


class _Service(ServiceInterface):
    def __init__(self, uuid):
        super().__init__(SVC_IFACE)
        self._uuid = uuid

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return self._uuid

    @dbus_property(access=PropertyAccess.READ)
    def Primary(self) -> "b":
        return True


class _WriteChar(ServiceInterface):
    def __init__(self, server):
        super().__init__(CHAR_IFACE)
        self._server = server

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return WRITE_UUID

    @dbus_property(access=PropertyAccess.READ)
    def Service(self) -> "o":
        return SERVICE_PATH

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> "as":
        # Both flavours: some senders (the official TVS app) write WITH
        # response and BlueZ rejects those writes on a
        # write-without-response-only characteristic ("writeCharacteristic
        # failed" every keepalive cycle, observed 2026-12-16).
        return ["write", "write-without-response"]

    @method()
    def WriteValue(self, value: "ay", options: "a{sv}") -> None:
        self._server._on_write(bytes(value))


class _ReadChar(ServiceInterface):
    def __init__(self, server):
        super().__init__(CHAR_IFACE)
        self._server = server
        self._value: list[int] = []

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return READ_UUID

    @dbus_property(access=PropertyAccess.READ)
    def Service(self) -> "o":
        return SERVICE_PATH

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> "as":
        return ["read", "notify"]

    @dbus_property()
    def Value(self) -> "ay":
        return bytes(self._value)

    @Value.setter
    def Value(self, val: "ay") -> None:
        self._value = list(val)

    @method()
    def ReadValue(self, options: "a{sv}") -> "ay":
        return bytes(self._value)

    @method()
    def StartNotify(self) -> None:
        self._server._notifying = True
        self._server._on_subscribe()

    @method()
    def StopNotify(self) -> None:
        self._server._notifying = False
        self._server._on_unsubscribe()


class _Cccd(ServiceInterface):
    def __init__(self):
        super().__init__(DESC_IFACE)
        self._value: list[int] = [0, 0]

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return CCCD_UUID

    @dbus_property(access=PropertyAccess.READ)
    def Characteristic(self) -> "o":
        return READ_PATH

    @dbus_property(access=PropertyAccess.READ)
    def Flags(self) -> "as":
        return ["read", "write"]

    @dbus_property()
    def Value(self) -> "ay":
        return bytes(self._value)

    @Value.setter
    def Value(self, val: "ay") -> None:
        self._value = list(val)

    @method()
    def ReadValue(self, options: "a{sv}") -> "ay":
        return bytes(self._value)

    @method()
    def WriteValue(self, value: "ay", options: "a{sv}") -> None:
        self._value = list(value)


class _Application(ServiceInterface):
    def __init__(self, server):
        super().__init__(APP_IFACE)
        self._server = server

    @method()
    def GetManagedObjects(self) -> "a{oa{sa{sv}}}":
        return {
            SERVICE_PATH: {
                SVC_IFACE: {
                    "UUID": Variant("s", SERVICE_UUID),
                    "Primary": Variant("b", True),
                }
            },
            WRITE_PATH: {
                CHAR_IFACE: {
                    "UUID": Variant("s", WRITE_UUID),
                    "Service": Variant("o", SERVICE_PATH),
                    "Flags": Variant("as", ["write", "write-without-response"]),
                }
            },
            READ_PATH: {
                CHAR_IFACE: {
                    "UUID": Variant("s", READ_UUID),
                    "Service": Variant("o", SERVICE_PATH),
                    "Flags": Variant("as", ["read", "notify"]),
                }
            },
            CCCD_PATH: {
                DESC_IFACE: {
                    "UUID": Variant("s", CCCD_UUID),
                    "Characteristic": Variant("o", READ_PATH),
                    "Flags": Variant("as", ["read", "write"]),
                }
            },
        }


class _Advertisement(ServiceInterface):
    def __init__(self, name):
        super().__init__(ADV_IFACE)
        self._name = name

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> "s":
        return "peripheral"

    @dbus_property(access=PropertyAccess.READ)
    def LocalName(self) -> "s":
        return self._name

    @dbus_property(access=PropertyAccess.READ)
    def ServiceUUIDs(self) -> "as":
        return []

    @method()
    def Release(self) -> None:
        pass


class FastGattServer:
    def __init__(self, cluster, on_connect=None, on_disconnect=None, name="TVSBT800450"):
        self.cluster = cluster
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self._name = name
        self._bus = None
        self._adapter_path = "/org/bluez/hci0"
        self._connected = False
        self._notifying = False
        self._read_char = _ReadChar(self)
        self._write_char = _WriteChar(self)
        self._objs = []

    # callbacks from characteristics -------------------------------------
    def _on_write(self, raw: bytes) -> None:
        self.cluster.on_phone_frame(raw)

    def _on_subscribe(self) -> None:
        if not self._connected:
            self._connected = True
            self.cluster.connect()
            if self.on_connect:
                self.on_connect()

    def _on_unsubscribe(self) -> None:
        if self._connected:
            self._connected = False
            self.cluster.disconnect()
            if self.on_disconnect:
                self.on_disconnect()

    # outbound ------------------------------------------------------------
    def notify(self, raw: bytes) -> bool:
        if not self._notifying:
            return False
        self._read_char._value = list(raw)
        try:
            # dbus-fast wraps raw values itself; passing a Variant here
            # double-wraps and raises SignatureBodyMismatchError.
            self._read_char.emit_properties_changed({"Value": bytes(raw)})
        except Exception as exc:  # one bad frame must not kill the sim
            print(f"notify failed: {exc}", flush=True)
            return False
        return True

    async def _find_adapter(self) -> str:
        msg = Message(
            destination="org.bluez",
            path="/",
            interface="org.freedesktop.DBus.ObjectManager",
            member="GetManagedObjects",
        )
        reply = await self._bus.call(msg)
        if reply is None or reply.message_type == MessageType.ERROR:
            return "/org/bluez/hci0"
        managed = reply.body[0]
        for path, ifaces in managed.items():
            if "org.bluez.Adapter1" in ifaces:
                return path
        return "/org/bluez/hci0"

    async def _call_adapter(self, interface, member, signature, body) -> None:
        msg = Message(
            destination="org.bluez",
            path=self._adapter_path,
            interface=interface,
            member=member,
            signature=signature,
            body=body,
        )
        reply = await self._bus.call(msg)
        if reply is None or reply.message_type == MessageType.ERROR:
            text = reply.body if reply else "no reply"
            raise RuntimeError(f"{member} failed: {text}")

    async def start(self) -> None:
        self._bus = MessageBus(bus_type=BusType.SYSTEM)
        await self._bus.connect()
        self._adapter_path = await self._find_adapter()
        app = _Application(self)
        svc = _Service(SERVICE_UUID)
        adv = _Advertisement(self._name)
        cccd = _Cccd()
        for path, obj in [
            (BASE_PATH, app),
            (SERVICE_PATH, svc),
            (WRITE_PATH, self._write_char),
            (READ_PATH, self._read_char),
            (CCCD_PATH, cccd),
            (ADV_PATH, adv),
        ]:
            self._bus.export(path, obj)
            self._objs.append((path, obj))
        # Adapter must be connectable for a phone to connect at all.
        set_msg = Message(
            destination="org.bluez",
            path=self._adapter_path,
            interface="org.freedesktop.DBus.Properties",
            member="Set",
            signature="ssv",
            body=["org.bluez.Adapter1", "Connectable", Variant("b", True)],
        )
        await self._bus.call(set_msg)
        await self._call_adapter("org.bluez.GattManager1", "RegisterApplication", "oa{sv}", [BASE_PATH, {}])
        await self._call_adapter("org.bluez.LEAdvertisingManager1", "RegisterAdvertisement", "oa{sv}", [ADV_PATH, {}])

    async def stop(self) -> None:
        try:
            await self._call_adapter("org.bluez.LEAdvertisingManager1", "UnregisterAdvertisement", "o", [ADV_PATH])
        except Exception:
            pass
        try:
            await self._call_adapter("org.bluez.GattManager1", "UnregisterApplication", "o", [BASE_PATH])
        except Exception:
            pass
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
