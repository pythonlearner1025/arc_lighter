// Set the output volume of the CoreAudio device "Arc Lighter" and read it back.
// usage: arc_volume 1.0      prints "SET <element> <value> <status>"; exit 2 = device missing, 3 = no volume control
import CoreAudio
import Foundation
func addr(_ s: AudioObjectPropertySelector,_ sc: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal,_ e: UInt32 = 0)->AudioObjectPropertyAddress { AudioObjectPropertyAddress(mSelector:s,mScope:sc,mElement:e) }
var a = addr(kAudioHardwarePropertyDevices); var sz: UInt32 = 0
AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&sz)
var ids=[AudioDeviceID](repeating:0,count:Int(sz)/4); AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&sz,&ids)
var found=false, any=false
let target: Float32 = CommandLine.arguments.count>1 ? (Float32(CommandLine.arguments[1]) ?? 1.0) : 1.0
for id in ids { var n = addr(kAudioObjectPropertyName); var name: Unmanaged<CFString>?; var s=UInt32(MemoryLayout<CFString?>.size)
  AudioObjectGetPropertyData(id,&n,0,nil,&s,&name); let nm=(name?.takeRetainedValue() as String?) ?? ""
  if nm=="Arc Lighter" { found=true
    for e: UInt32 in [0,1,2] { var v=addr(kAudioDevicePropertyVolumeScalar,kAudioDevicePropertyScopeOutput,e)
      if AudioObjectHasProperty(id,&v) { any=true; var x=target; let r=AudioObjectSetPropertyData(id,&v,0,nil,4,&x); usleep(300000)
        var f: Float32=0; var fs: UInt32=4; AudioObjectGetPropertyData(id,&v,0,nil,&fs,&f); print("SET \(e) \(f) \(r)") } } } }
if !found { print("NOTFOUND"); exit(2) }
if !any { print("NOVOLUME"); exit(3) }
