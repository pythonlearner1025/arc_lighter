// connect to the already paired "Arc Lighter" (no address needed or printed)
import IOBluetooth
import Foundation
let devs = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
guard let d = devs.first(where: { $0.name == "Arc Lighter" }) else { print("not paired"); exit(2) }
if d.isConnected() { print("already connected"); exit(0) }
let r = d.openConnection(); RunLoop.current.run(until: Date().addingTimeInterval(1.5))
print("open", r, "connected", d.isConnected())
