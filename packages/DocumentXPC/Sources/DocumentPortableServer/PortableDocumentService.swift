import DocumentImportCore
import DocumentMessages
import DocumentXPC
import Foundation
import PlatformServices

public enum PortableDocumentService {
    private static let importer = DocumentImporter { $0 }

    public static func answer(_ request: IsolatedHelperRequest, isCancelled: () -> Bool) -> Result<Data, IsolatedFailureCode> {
        guard let document = DocumentRequest(request.message, as: request.operation), let data = document.copyData() else { return .failure(.malformedInput) }
        switch document.kind {
        case .warmUp: return .success(Data())
        case let .text(format, lockdown) where format.isInlineMarkdown || format.sourceFormat == .html: return parse(.text(data, format, lockdown))
        case .native(.contact): return parse(.contact(data))
        case .recognize(.qr, _):
            guard !isCancelled() else { return .failure(.cancelled) }
            guard let surface = document.surface, let image = DocumentLimits.image(surface) else { return .failure(.malformedInput) }
            let codes = Platform.current.qrCodes.codes(in: image).map(recognition)
            guard !isCancelled() else { return .failure(.cancelled) }
            guard let reply = DocumentRecordWire.encodeRecognitions(codes) else { return .failure(.malformedInput) }
            return .success(reply)
        case .text, .native, .receivedPDF, .naturalPDF, .recognize, .liftSubject: return .failure(.unsupportedInput)
        }
    }

    private static func recognition(_ code: PlatformQRCode) -> DocumentRecognition {
        let left = min(code.topLeft.x, code.topRight.x, code.bottomLeft.x, code.bottomRight.x)
        let right = max(code.topLeft.x, code.topRight.x, code.bottomLeft.x, code.bottomRight.x)
        let bottom = min(code.topLeft.y, code.topRight.y, code.bottomLeft.y, code.bottomRight.y)
        let top = max(code.topLeft.y, code.topRight.y, code.bottomLeft.y, code.bottomRight.y)
        let bounds = CGRect(x: left, y: bottom, width: right - left, height: top - bottom)
        return DocumentRecognition(kind: .qr, text: code.text, topLeft: code.topLeft, topRight: code.topRight,
                                   bottomLeft: code.bottomLeft, bottomRight: code.bottomRight, boundingBox: bounds)
    }

    private static func parse(_ request: DocumentImportRequest) -> Result<Data, IsolatedFailureCode> {
        let reply = importer.reply(to: request)
        if case .rejected = reply { return .failure(.malformedInput) }
        return .success(reply.encode())
    }
}
