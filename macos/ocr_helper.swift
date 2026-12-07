import Cocoa
import Foundation
import ImageIO
import PDFKit
import Vision

// DingWatch Native macOS Vision OCR & PDFKit Text Helper (100% offline, zero network calls)
// Usage: dingwatch-ocr [--fast | --accurate] <image_or_pdf_path>

enum OCRMode {
    case auto
    case fast
    case accurate
}

var mode: OCRMode = .auto
var positional: [String] = []
for arg in CommandLine.arguments.dropFirst() {
    if arg == "--fast" {
        mode = .fast
    } else if arg == "--accurate" {
        mode = .accurate
    } else {
        positional.append(arg)
    }
}

guard let path = positional.first else {
    fputs("Usage: dingwatch-ocr [--fast | --accurate] <image_or_pdf_path>\n", stderr)
    exit(2)
}

func runSelfAccurate(for filePath: String, timeoutSeconds: TimeInterval) -> String? {
    let selfExec = CommandLine.arguments[0]
    let proc = Process()
    proc.executableURL = URL(fileURLWithPath: selfExec)
    proc.arguments = ["--accurate", filePath]
    let outPipe = Pipe()
    proc.standardOutput = outPipe
    proc.standardError = FileHandle.nullDevice
    do {
        try proc.run()
    } catch {
        return nil
    }
    let deadline = Date().addingTimeInterval(timeoutSeconds)
    while proc.isRunning && Date() < deadline {
        Thread.sleep(forTimeInterval: 0.05)
    }
    if proc.isRunning {
        proc.terminate()
        let killDeadline = Date().addingTimeInterval(0.3)
        while proc.isRunning && Date() < killDeadline {
            Thread.sleep(forTimeInterval: 0.02)
        }
        if proc.isRunning {
            kill(proc.processIdentifier, SIGKILL)
        }
        return nil
    }
    guard proc.terminationStatus == 0 else { return nil }
    let data = outPipe.fileHandleForReading.readDataToEndOfFile()
    return String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
}

// In default auto mode, isolate .accurate in a short-lived child process so a stalled
// macOS Vision ANE/XPC pipeline never deadlocks Vision's in-process fast fallback.
if mode == .auto {
    if let accurateOut = runSelfAccurate(for: path, timeoutSeconds: 5.0) {
        print(accurateOut)
        exit(0)
    }
    mode = .fast
}

let url = URL(fileURLWithPath: path)

func isPDFFile(_ fileURL: URL) -> Bool {
    if fileURL.pathExtension.lowercased() == "pdf" { return true }
    guard let fh = try? FileHandle(forReadingFrom: fileURL) else { return false }
    defer { try? fh.close() }
    let head = fh.readData(ofLength: 5)
    return head == Data("%PDF-".utf8)
}

func ocrCGImage(_ cgImage: CGImage, accurate: Bool) -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = accurate ? .accurate : .fast
    request.usesLanguageCorrection = true
    if accurate {
        if #available(macOS 13.0, *) {
            request.automaticallyDetectsLanguage = true
        }
        request.recognitionLanguages = ["en-US", "zh-Hans", "zh-Hant", "vi-VN", "ja-JP", "ko-KR"]
    }
    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([request])
        let observations = request.results ?? []
        return observations.compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
    } catch {
        return ""
    }
}

let useAccurate = (mode == .accurate)

if isPDFFile(url) {
    guard let doc = PDFDocument(url: url) else {
        fputs("Failed to open PDF document\n", stderr)
        exit(1)
    }
    let pageLimit = min(doc.pageCount, 50)
    var chunks: [String] = []
    var ocrPages = 0
    for idx in 0..<pageLimit {
        guard let page = doc.page(at: idx) else { continue }
        let embedded = (page.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if embedded.count >= 12 {
            chunks.append(embedded)
        } else if ocrPages < 5 {
            ocrPages += 1
            let thumb = page.thumbnail(of: NSSize(width: 1600, height: 2200), for: .mediaBox)
            var rect = NSRect(origin: .zero, size: thumb.size)
            if let cg = thumb.cgImage(forProposedRect: &rect, context: nil, hints: nil) {
                let recognized = ocrCGImage(cg, accurate: useAccurate).trimmingCharacters(in: .whitespacesAndNewlines)
                if !recognized.isEmpty {
                    chunks.append(recognized)
                }
            }
        }
        if chunks.reduce(0, { $0 + $1.count }) > 80000 {
            break
        }
    }
    print(chunks.joined(separator: "\n\n"))
    exit(0)
}

guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let cgImage = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    fputs("Failed to decode image\n", stderr)
    exit(1)
}

print(ocrCGImage(cgImage, accurate: useAccurate))
