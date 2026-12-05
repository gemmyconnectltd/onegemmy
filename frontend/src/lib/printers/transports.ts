// How the browser reaches a receipt printer. Each connection kind is an adapter with the same small interface, so the
// POS prints the same way whatever the cable. Browser limits are real and are reported, never hidden:
//  - "bluetooth": Web Bluetooth speaks Bluetooth Low Energy only (Chrome/Edge on Android, Windows, macOS, ChromeOS).
//    Many P58E units are dual-mode and also offer BLE; those that only offer Bluetooth Classic don't appear here.
//  - "serial": Web Serial (Chrome/Edge on a computer). Reaches a printer paired with the computer over Bluetooth
//    Classic (it shows as a serial port, "SPP") and USB printers that present a serial port.
//  - "usb": WebUSB (Chrome/Edge). Reaches a USB printer the operating system hasn't claimed. Windows usually claims it
//    with its own printer driver, so there the system print dialog is the way.
//  - "system": the browser's print dialog with the printer installed in the operating system. Always available.

export type ConnectionKind = "bluetooth" | "serial" | "usb" | "system";

export interface Transport {
  /** Resolves when the bytes left the computer. With Bluetooth LE writes "with response" it also means the printer took them. */
  write(data: Uint8Array): Promise<void>;
  close(): Promise<void>;
  /** What the printer acknowledged: "printer" when it confirmed each part, "sent" when the link gives no confirmation. */
  readonly confirms: "printer" | "sent";
  onDisconnect(listener: () => void): void;
}

export interface Picked { transport: Transport; deviceName: string; deviceKey: string }

/* ---------- minimal typings for the Web Bluetooth / Serial / USB APIs (not in TypeScript's DOM library) ---------- */
interface BtCharacteristic {
  properties: { write: boolean; writeWithoutResponse: boolean };
  writeValueWithResponse?(v: BufferSource): Promise<void>;
  writeValueWithoutResponse?(v: BufferSource): Promise<void>;
  writeValue(v: BufferSource): Promise<void>;
}
interface BtService { uuid: string; getCharacteristics(): Promise<BtCharacteristic[]> }
interface BtServer { connected: boolean; connect(): Promise<BtServer>; disconnect(): void; getPrimaryServices(): Promise<BtService[]>; getPrimaryService(uuid: string): Promise<BtService> }
interface BtDevice extends EventTarget { id: string; name?: string; gatt?: BtServer }
interface Bluetooth {
  getAvailability?(): Promise<boolean>;
  requestDevice(o: unknown): Promise<BtDevice>;
  getDevices?(): Promise<BtDevice[]>;
}
interface SerialPortInfo { usbVendorId?: number; usbProductId?: number; bluetoothServiceClassId?: string | number }
interface SerialPort extends EventTarget {
  getInfo(): SerialPortInfo; open(o: { baudRate: number }): Promise<void>; close(): Promise<void>;
  writable: WritableStream<Uint8Array> | null;
}
interface Serial { requestPort(o?: unknown): Promise<SerialPort>; getPorts(): Promise<SerialPort[]> }
interface UsbEndpoint { endpointNumber: number; direction: "in" | "out"; type: string }
interface UsbInterface { interfaceNumber: number; alternate: { interfaceClass: number; endpoints: UsbEndpoint[] } }
interface UsbDevice {
  productName?: string; manufacturerName?: string; vendorId: number; productId: number; serialNumber?: string; opened: boolean;
  configuration: { interfaces: UsbInterface[] } | null;
  open(): Promise<void>; close(): Promise<void>; selectConfiguration(n: number): Promise<void>;
  claimInterface(n: number): Promise<void>; releaseInterface(n: number): Promise<void>;
  transferOut(ep: number, data: BufferSource): Promise<{ status: string }>;
}
interface Usb extends EventTarget { requestDevice(o: unknown): Promise<UsbDevice>; getDevices(): Promise<UsbDevice[]> }
const nav = () => (typeof navigator === "undefined" ? {} : navigator) as { bluetooth?: Bluetooth; serial?: Serial; usb?: Usb; userAgent?: string };

/* ---------- what this browser can do ---------- */
export interface Support { available: boolean; reason?: string }

export function isSecure(): boolean { return typeof window !== "undefined" && window.isSecureContext; }

export function support(kind: ConnectionKind): Support {
  if (kind === "system") return { available: true };
  const ua = nav().userAgent ?? "";
  const ios = /iPad|iPhone|iPod/.test(ua) || (typeof navigator !== "undefined" && navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (ios) return { available: false, reason: "iPhone and iPad browsers can't connect to printers directly. Use the Pesaa mobile app, or print through the system dialog (AirPrint printers only)." };
  if (!isSecure()) return { available: false, reason: "Direct printing needs a secure (https) connection." };
  if (kind === "bluetooth") return nav().bluetooth ? { available: true } : { available: false, reason: "This browser has no Bluetooth access. Use Chrome or Edge on a computer or Android phone." };
  if (kind === "serial") {
    if (!nav().serial) return { available: false, reason: /Android/.test(ua) ? "Android browsers can't open serial ports. Use Bluetooth instead." : "This browser can't open serial ports. Use Chrome or Edge on a computer." };
    return { available: true };
  }
  return nav().usb ? { available: true } : { available: false, reason: "This browser has no USB access. Use Chrome or Edge." };
}

/* ---------- Bluetooth Low Energy ---------- */
// Write services used by common 58 mm / 80 mm ESC/POS printers, P58E clones included.
const BLE_SERVICES = [
  "000018f0-0000-1000-8000-00805f9b34fb",
  "e7810a71-73ae-499d-8c15-faa9aef0c3f2",
  "49535343-fe7d-4ae5-8fa9-9fafd205e455",
  "0000ff00-0000-1000-8000-00805f9b34fb",
  "0000ffe0-0000-1000-8000-00805f9b34fb",
  "0000fee7-0000-1000-8000-00805f9b34fb",
  "0000ae30-0000-1000-8000-00805f9b34fb",
];
const BLE_NAME_PREFIXES = ["P58", "MTP", "MPT", "PT-", "PT2", "RPP", "BlueTooth Printer", "Bluetooth Printer", "Printer", "POS", "Inner", "MP58", "GP-", "XP-", "BT-"];

async function bleTransport(device: BtDevice): Promise<Transport> {
  const server = device.gatt?.connected ? device.gatt : await device.gatt?.connect();
  if (!server) throw new PrinterError("This Bluetooth device can't be opened.");
  let target: BtCharacteristic | undefined;
  const services = await server.getPrimaryServices().catch(() => [] as BtService[]);
  const ordered = [...services].sort((a, b) => Number(!BLE_SERVICES.includes(a.uuid)) - Number(!BLE_SERVICES.includes(b.uuid)));
  for (const s of ordered) {
    const chars = await s.getCharacteristics().catch(() => [] as BtCharacteristic[]);
    target = chars.find((c) => c.properties.write) ?? chars.find((c) => c.properties.writeWithoutResponse);
    if (target) break;
  }
  if (!target) { server.disconnect(); throw new PrinterError("This Bluetooth device doesn't accept print data. It may not be a receipt printer, or it only supports Bluetooth Classic: pair it with the computer and choose \"Paired Bluetooth / USB (serial)\"."); }
  const ch = target;
  const withResponse = ch.properties.write;
  const chunk = withResponse ? 180 : 20;
  const listeners: (() => void)[] = [];
  device.addEventListener("gattserverdisconnected", () => listeners.forEach((l) => l()));
  return {
    confirms: withResponse ? "printer" : "sent",
    async write(data) {
      if (!device.gatt?.connected) await device.gatt?.connect();
      for (let i = 0; i < data.length; i += chunk) {
        const part = data.slice(i, i + chunk);
        if (withResponse) await (ch.writeValueWithResponse ? ch.writeValueWithResponse(part) : ch.writeValue(part));
        else { await (ch.writeValueWithoutResponse ? ch.writeValueWithoutResponse(part) : ch.writeValue(part)); await pause(8); }  // no flow control: let the printer keep up
      }
    },
    async close() { device.gatt?.disconnect(); },
    onDisconnect(l) { listeners.push(l); },
  };
}

/* ---------- Serial (Bluetooth Classic SPP or USB serial) ---------- */
const SPP = "00001101-0000-1000-8000-00805f9b34fb";
const serialKey = (info: SerialPortInfo) => info.usbVendorId != null ? `usb:${info.usbVendorId}:${info.usbProductId}` : info.bluetoothServiceClassId != null ? "bt-spp" : "serial";
const serialName = (info: SerialPortInfo) => info.usbVendorId != null ? `USB serial printer (${hex(info.usbVendorId)}:${hex(info.usbProductId ?? 0)})` : info.bluetoothServiceClassId != null ? "Bluetooth printer (paired)" : "Serial printer";

async function serialTransport(port: SerialPort): Promise<Transport> {
  if (!port.writable) {
    try { await port.open({ baudRate: 9600 }); }
    catch (e) { throw new PrinterError(`The printer's port couldn't be opened. Turn the printer on, make sure no other app is using it, then try again. (${(e as Error).message})`); }
  }
  const listeners: (() => void)[] = [];
  port.addEventListener("disconnect", () => listeners.forEach((l) => l()));
  return {
    confirms: "sent",
    async write(data) {
      if (!port.writable) throw new PrinterError("The printer's port is closed.");
      const writer = port.writable.getWriter();
      try { for (let i = 0; i < data.length; i += 512) await writer.write(data.slice(i, i + 512)); await writer.ready; }
      finally { writer.releaseLock(); }
    },
    async close() { await port.close().catch(() => undefined); },
    onDisconnect(l) { listeners.push(l); },
  };
}

/* ---------- WebUSB (USB printer class) ---------- */
const usbKey = (d: UsbDevice) => `${d.vendorId}:${d.productId}:${d.serialNumber ?? ""}`;

async function usbTransport(device: UsbDevice): Promise<Transport> {
  try {
    if (!device.opened) await device.open();
    if (!device.configuration) await device.selectConfiguration(1);
  } catch (e) { throw new PrinterError(`The USB printer couldn't be opened (${(e as Error).message}).`); }
  const ifaces = device.configuration?.interfaces ?? [];
  const iface = ifaces.find((i) => i.alternate.interfaceClass === 7) ?? ifaces.find((i) => i.alternate.endpoints.some((e) => e.direction === "out" && e.type === "bulk"));
  const out = iface?.alternate.endpoints.find((e) => e.direction === "out" && e.type === "bulk");
  if (!iface || !out) throw new PrinterError("This USB device has no print connection.");
  try { await device.claimInterface(iface.interfaceNumber); }
  catch {
    throw new PrinterError("The computer's own printer driver is using this printer, so the browser can't reach it. Print through the system dialog instead (install the printer in the computer's settings), or connect it over Bluetooth.");
  }
  const listeners: (() => void)[] = [];
  nav().usb?.addEventListener("disconnect", (e) => { if ((e as unknown as { device: UsbDevice }).device === device) listeners.forEach((l) => l()); });
  return {
    confirms: "printer",  // a bulk transfer completes only when the printer took the data
    async write(data) {
      for (let i = 0; i < data.length; i += 4096) {
        const r = await device.transferOut(out.endpointNumber, data.slice(i, i + 4096));
        if (r.status !== "ok") throw new PrinterError(`The printer refused the data (${r.status}).`);
      }
    },
    async close() { await device.releaseInterface(iface.interfaceNumber).catch(() => undefined); await device.close().catch(() => undefined); },
    onDisconnect(l) { listeners.push(l); },
  };
}

/* ---------- choosing and reconnecting ---------- */
export class PrinterError extends Error {}

/** Opens the browser's device chooser. Must run straight from a click. Returns null when the person closed the chooser. */
export async function pick(kind: Exclude<ConnectionKind, "system">): Promise<Picked | null> {
  try {
    if (kind === "bluetooth") {
      const device = await nav().bluetooth!.requestDevice({
        filters: [...BLE_SERVICES.map((s) => ({ services: [s] })), ...BLE_NAME_PREFIXES.map((namePrefix) => ({ namePrefix }))],
        optionalServices: BLE_SERVICES,
      });
      return { transport: await bleTransport(device), deviceName: device.name || "Bluetooth printer", deviceKey: device.id };
    }
    if (kind === "serial") {
      const port = await nav().serial!.requestPort({ allowedBluetoothServiceClassIds: [SPP] });
      const info = port.getInfo();
      return { transport: await serialTransport(port), deviceName: serialName(info), deviceKey: serialKey(info) };
    }
    const device = await nav().usb!.requestDevice({ filters: [] });  // every USB device: clones report printer, serial or vendor classes
    return { transport: await usbTransport(device), deviceName: [device.manufacturerName, device.productName].filter(Boolean).join(" ") || "USB printer", deviceKey: usbKey(device) };
  } catch (e) {
    const name = (e as { name?: string }).name;
    if (name === "NotFoundError" || name === "AbortError") return null;  // chooser closed, or nothing chosen
    if (name === "SecurityError") throw new PrinterError("The browser blocked the device chooser. Click the button again.");
    throw e instanceof PrinterError ? e : new PrinterError((e as Error).message || "The printer couldn't be connected.");
  }
}

/** Reopens a printer chosen before, without a chooser, when the browser still has permission. Null when it can't. */
export async function reopen(kind: Exclude<ConnectionKind, "system">, deviceKey: string): Promise<Transport | null> {
  if (!support(kind).available) return null;
  if (kind === "bluetooth") {
    const devices = await nav().bluetooth!.getDevices?.().catch(() => []) ?? [];
    const device = devices.find((d) => d.id === deviceKey);
    return device ? bleTransport(device) : null;
  }
  if (kind === "serial") {
    const port = (await nav().serial!.getPorts()).find((p) => serialKey(p.getInfo()) === deviceKey);
    return port ? serialTransport(port) : null;
  }
  const device = (await nav().usb!.getDevices()).find((d) => usbKey(d) === deviceKey);
  return device ? usbTransport(device) : null;
}

const hex = (n: number) => n.toString(16).padStart(4, "0");
export const pause = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Rejects when `work` takes longer than `ms`. */
export function withTimeout<T>(work: Promise<T>, ms: number, message: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new PrinterError(message)), ms);
    work.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
  });
}
