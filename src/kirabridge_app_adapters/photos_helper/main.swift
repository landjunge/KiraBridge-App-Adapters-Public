// PhotoKit helper of the macos.photos adapter. One request per start:
//   helper <folder>   reads <folder>/request.json, writes <folder>/response.json
// It only touches albums and assets the request names by identifier.
import AppKit
import CryptoKit
import Photos
import UniformTypeIdentifiers

let folder = URL(fileURLWithPath: CommandLine.arguments.dropFirst().first ?? "/nonexistent")
var changing = false  // once true, an error no longer proves that nothing happened

struct Stop: Error {
    let code: String
    let detail: String
}

func reply(_ body: [String: Any]) -> Never {
    let data = try! JSONSerialization.data(withJSONObject: body)
    try? data.write(to: folder.appendingPathComponent("response.json"), options: .atomic)
    exit(0)
}

func refuse(_ error: Error) -> Never {
    var code = "photos_error", detail = ""
    if let stop = error as? Stop {
        (code, detail) = (stop.code, stop.detail)
    } else {
        let e = error as NSError
        if e.domain == PHPhotosErrorDomain && e.code == PHPhotosError.userCancelled.rawValue {
            code = "declined_by_user"
        }
        detail = "\(e.domain) \(e.code) \(e.localizedDescription)"
    }
    reply(["ok": false, "nothing_done": !changing, "code": code, "detail": detail])
}

func authorization() -> String {
    ["notDetermined", "restricted", "denied", "authorized", "limited"][
        PHPhotoLibrary.authorizationStatus(for: .readWrite).rawValue]
}

func change(_ body: @escaping () -> Void) throws {
    changing = true
    try PHPhotoLibrary.shared().performChangesAndWait(body)
}

func verify(_ holds: Bool, _ what: String) throws {
    if !holds { throw Stop(code: "not_verified", detail: what) }
}

func find(_ id: String) -> PHAsset? {
    PHAsset.fetchAssets(withLocalIdentifiers: [id], options: nil).firstObject
}

func image(_ id: String) throws -> PHAsset {
    guard let asset = find(id) else { throw Stop(code: "target_missing", detail: "asset \(id)") }
    if asset.mediaType != .image {
        throw Stop(code: "invalid_parameter", detail: "only pictures are supported")
    }
    return asset
}

func album(_ id: String) throws -> PHAssetCollection {
    let result = PHAssetCollection.fetchAssetCollections(withLocalIdentifiers: [id], options: nil)
    guard let album = result.firstObject, album.assetCollectionType == .album else {
        throw Stop(code: "target_missing", detail: "album \(id)")
    }
    return album
}

// Changes go to the user's own albums only, never to shared or synced ones.
func ownAlbum(_ id: String) throws -> PHAssetCollection {
    let found = try album(id)
    if found.assetCollectionSubtype != .albumRegular {
        throw Stop(code: "invalid_parameter", detail: "not an own album")
    }
    return found
}

// Refuse before the change what PhotoKit would refuse during it.
func allowed(_ asset: PHAsset, _ operation: PHAssetEditOperation) throws -> PHAsset {
    if !asset.canPerform(operation) {
        throw Stop(code: "invalid_parameter", detail: "Photos does not allow this for the asset")
    }
    return asset
}

// NSImage also opens PDF files; only real picture types are imported.
func isPicture(_ url: URL) -> Bool {
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let type = CGImageSourceGetType(source) as String?
    else { return false }
    return UTType(type)?.conforms(to: .image) == true
}

func resources(_ asset: PHAsset) -> [PHAssetResource] { PHAssetResource.assetResources(for: asset) }

func edited(_ asset: PHAsset) -> Bool { resources(asset).contains { $0.type == .adjustmentData } }

func describe(_ asset: PHAsset) -> [String: Any] {
    var out: [String: Any] = [
        "id": asset.localIdentifier, "width": asset.pixelWidth, "height": asset.pixelHeight,
        "favorite": asset.isFavorite, "edited": edited(asset),
        "media_type": asset.mediaType == .image ? "image" : "other",
        "filename": resources(asset).first?.originalFilename ?? "",
    ]
    if let date = asset.creationDate { out["created"] = ISO8601DateFormatter().string(from: date) }
    return out
}

// The picture as imported, or as it looks now (the edited rendering if there is one).
func picture(_ asset: PHAsset, current: Bool) throws -> PHAssetResource {
    let all = resources(asset)
    let wanted: PHAssetResourceType =
        current && all.contains { $0.type == .fullSizePhoto } ? .fullSizePhoto : .photo
    guard let resource = all.first(where: { $0.type == wanted }) else {
        throw Stop(code: "invalid_parameter", detail: "no such picture resource")
    }
    return resource
}

func hash(_ resource: PHAssetResource) throws -> String {
    var digest = SHA256()
    var failure: Error?
    let done = DispatchSemaphore(value: 0)
    PHAssetResourceManager.default().requestData(
        for: resource, options: nil, dataReceivedHandler: { digest.update(data: $0) }
    ) {
        failure = $0
        done.signal()
    }
    done.wait()
    if let failure { throw failure }
    return digest.finalize().map { String(format: "%02x", $0) }.joined()
}

func export(_ asset: PHAsset, current: Bool, to url: URL) throws {
    let resource = try picture(asset, current: current)
    let done = DispatchSemaphore(value: 0)
    var failure: Error?
    changing = true  // a file may be written from here on
    PHAssetResourceManager.default().writeData(for: resource, toFile: url, options: nil) {
        failure = $0
        done.signal()
    }
    done.wait()
    if let failure { throw failure }
}

func edit(_ asset: PHAsset, with url: URL) throws {
    if edited(asset) {
        throw Stop(code: "invalid_parameter", detail: "already edited; revert it first")
    }
    // Upright pixels, as the asset's width and height are.
    guard let picture = CIImage(contentsOf: url, options: [.applyOrientationProperty: true]),
          Int(picture.extent.width) == asset.pixelWidth,
          Int(picture.extent.height) == asset.pixelHeight
    else {
        throw Stop(code: "invalid_parameter", detail: "needs a picture of the same pixel size")
    }
    let done = DispatchSemaphore(value: 0)
    var input: PHContentEditingInput?
    asset.requestContentEditingInput(with: nil) { value, _ in
        input = value
        done.signal()
    }
    done.wait()
    guard let input else { throw Stop(code: "photos_error", detail: "no editing input") }
    let output = PHContentEditingOutput(contentEditingInput: input)
    output.adjustmentData = PHAdjustmentData(formatIdentifier: "de.netzwerkpunkt.kbaa",
                                             formatVersion: "1", data: Data("replace".utf8))
    try CIContext().writeJPEGRepresentation(
        of: picture, to: output.renderedContentURL, colorSpace: CGColorSpaceCreateDeviceRGB())
    try change { PHAssetChangeRequest(for: asset).contentEditingOutput = output }
}

func run(_ op: String, _ params: [String: Any]) throws -> [String: Any] {
    func text(_ key: String) -> String { params[key] as? String ?? "" }
    func list(_ key: String) -> [String] { params[key] as? [String] ?? [] }

    if op == "status" { return ["authorization": authorization()] }
    if authorization() != "authorized" {
        throw Stop(code: "permission_missing", detail: authorization())
    }
    switch op {
    case "album_assets":
        let items = PHAsset.fetchAssets(in: try album(text("album")), options: nil)
        let limit = params["limit"] as? Int ?? 100
        var out: [[String: Any]] = []
        items.enumerateObjects { item, index, stop in
            if index >= limit { stop.pointee = true; return }
            out.append(describe(item))
        }
        return ["total": items.count, "assets": out]
    case "asset":
        guard let asset = find(text("id")) else {
            throw Stop(code: "target_missing", detail: "asset \(text("id"))")
        }
        var out = describe(asset)
        if params["hashes"] as? Bool == true && asset.mediaType == .image {
            out["sha256_original"] = try hash(picture(asset, current: false))
            out["sha256_current"] = try hash(picture(asset, current: true))
        }
        return out
    case "export":
        let url = URL(fileURLWithPath: text("path"))
        if FileManager.default.fileExists(atPath: url.path) {
            throw Stop(code: "invalid_parameter", detail: "target exists")
        }
        try export(try image(text("id")), current: text("version") == "current", to: url)
        let size = try FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int ?? 0
        try verify(size > 0, "empty file")
        return ["path": url.path, "bytes": size]
    case "album_create":
        var id = ""
        try change {
            id = PHAssetCollectionChangeRequest
                .creationRequestForAssetCollection(withTitle: text("name"))
                .placeholderForCreatedAssetCollection.localIdentifier
        }
        try verify((try? album(id)) != nil, "album not found afterwards")
        return ["album": id]
    case "album_add":
        let target = try ownAlbum(text("album"))
        let ids = list("ids")
        for id in ids { _ = try image(id) }
        try change {
            PHAssetCollectionChangeRequest(for: target)?
                .addAssets(PHAsset.fetchAssets(withLocalIdentifiers: ids, options: nil))
        }
        var present = Set<String>()
        PHAsset.fetchAssets(in: target, options: nil)
            .enumerateObjects { item, _, _ in present.insert(item.localIdentifier) }
        try verify(Set(ids).isSubset(of: present), "not all in the album")
        return ["added": ids.count]
    case "import":
        let files = list("files").map { URL(fileURLWithPath: $0) }
        for file in files where !isPicture(file) {
            throw Stop(code: "invalid_parameter", detail: "not a picture: \(file.lastPathComponent)")
        }
        let target = text("album").isEmpty ? nil : try ownAlbum(text("album"))
        var ids: [String] = []
        try change {
            var placeholders: [PHObjectPlaceholder] = []
            for file in files {
                let request = PHAssetCreationRequest.forAsset()
                request.addResource(with: .photo, fileURL: file, options: nil)
                placeholders.append(request.placeholderForCreatedAsset!)
                ids.append(request.placeholderForCreatedAsset!.localIdentifier)
            }
            if let target {
                PHAssetCollectionChangeRequest(for: target)?.addAssets(placeholders as NSArray)
            }
        }
        try verify(ids.allSatisfy { find($0) != nil }, "not all imported")
        return ["ids": ids]
    case "set_favorite":
        let asset = try allowed(try image(text("id")), .properties)
        let value = params["favorite"] as? Bool ?? false
        try change { PHAssetChangeRequest(for: asset).isFavorite = value }
        try verify(find(asset.localIdentifier)?.isFavorite == value, "favorite not set")
        return ["favorite": value]
    case "edit":
        let asset = try allowed(try image(text("id")), .content)
        try edit(asset, with: URL(fileURLWithPath: text("image")))
        try verify(find(asset.localIdentifier).map(edited) == true, "no edit recorded")
        return ["edited": true]
    case "revert":
        let asset = try allowed(try image(text("id")), .content)
        if !edited(asset) { throw Stop(code: "invalid_parameter", detail: "not edited") }
        try change { PHAssetChangeRequest(for: asset).revertAssetContentToOriginal() }
        try verify(find(asset.localIdentifier).map(edited) == false, "edit still there")
        return ["edited": false]
    case "delete_assets":
        let ids = list("ids")
        for id in ids { _ = try allowed(try image(id), .delete) }
        try change {
            PHAssetChangeRequest.deleteAssets(
                PHAsset.fetchAssets(withLocalIdentifiers: ids, options: nil))
        }
        try verify(ids.allSatisfy { find($0) == nil }, "still there")
        return ["deleted": ids.count]
    case "delete_album":
        let target = try ownAlbum(text("album"))
        try change {
            PHAssetCollectionChangeRequest.deleteAssetCollections([target] as NSArray)
        }
        try verify((try? album(target.localIdentifier)) == nil, "still there")
        return ["deleted": true]
    default:
        throw Stop(code: "invalid_parameter", detail: "unknown operation")
    }
}

final class Helper: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent("request.json")),
              let request = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let op = request["op"] as? String
        else { refuse(Stop(code: "invalid_parameter", detail: "no request")) }
        let params = request["params"] as? [String: Any] ?? [:]
        if op == "request_access" {
            NSApp.activate(ignoringOtherApps: true)
            PHPhotoLibrary.requestAuthorization(for: .readWrite) { _ in
                reply(["ok": true, "data": ["authorization": authorization()]])
            }
            return
        }
        DispatchQueue.global().async {
            do { reply(["ok": true, "data": try run(op, params)]) } catch { refuse(error) }
        }
    }
}

let app = NSApplication.shared
let delegate = Helper()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
