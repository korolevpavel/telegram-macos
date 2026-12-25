import Foundation

let manager = FileManager.default
let root = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString)
let photos = root.appendingPathComponent("photos")
let picked = root.appendingPathComponent("picked")
for folder in [photos, picked] { try manager.createDirectory(at: folder, withIntermediateDirectories: true) }
defer { try? manager.removeItem(at: root) }
try Data("photo".utf8).write(to: photos.appendingPathComponent("1.jpg"))
let links = [("folder", "../photos"), ("file", "../photos/1.jpg"), ("absolute", photos.path), ("broken", "../" + root.lastPathComponent)]
print("temp", NSTemporaryDirectory(), manager.temporaryDirectory.path)
for (name, target) in links {
    let path = picked.appendingPathComponent(name)
    do {
        try manager.createSymbolicLink(atPath: path.path, withDestinationPath: target)
        var folder: ObjCBool = false
        let exists = manager.fileExists(atPath: path.path, isDirectory: &folder)
        print(name, "present:", exists, "directory:", folder.boolValue, "resolved:", path.resolvingSymlinksInPath().path)
        let file = (name == "folder" || name == "absolute") ? path.appendingPathComponent("1.jpg") : path
        print(name, "read:", try Data(contentsOf: file) == Data("photo".utf8))
    } catch { print(name, error) }
}
let long = root.appendingPathComponent("1. " + String(repeating: "a", count: 252))
do { try Data([1]).write(to: long); print("255-byte name:", try Data(contentsOf: long).count) } catch { print("255-byte name:", error) }
