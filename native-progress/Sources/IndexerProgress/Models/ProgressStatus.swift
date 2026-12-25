import Foundation
struct ProgressStatus: Decodable {
    let protocolVersion: Int?
    let stage: String?
    let current: String?
    let total: Int?
    let completed: Int?
    let failed: Int?
    let elapsed: Double?
    let startedAt: Double?
    let updatedAt: Double?
    let libraryTotal: Int?
    let libraryReady: Int?
    let libraryFailed: Int?
    let bytesRead: Int64?
    let bytesTotal: Int64?
    let bytesPerSecond: Int64?
    let etaSeconds: Int?
    let pending: Int?
    let phase: String?
    let lastError: String?
    let databaseAction: String?
    let needsVerification: [String]?
    var cardAction: String? {
        guard let cards = needsVerification, let first = cards.first else { return nil }
        let extra = cards.count > 1 ? " and \(cards.count - 1) more" : ""
        return "Check \(first)\(extra) in OffShoot."
    }
    enum CodingKeys: String, CodingKey {
        case protocolVersion = "protocol_version", stage, current, total, completed, failed, elapsed
        case libraryTotal = "library_total", libraryReady = "library_ready", libraryFailed = "library_failed"
        case bytesRead = "bytes_read", bytesTotal = "bytes_total", bytesPerSecond = "bytes_per_second"
        case needsVerification = "needs_verification"
        case etaSeconds = "eta_seconds", pending
        case startedAt = "started_at", updatedAt = "updated_at", phase, lastError = "last_error", databaseAction = "database_action"
    }
    var remaining: Int? {
        guard let total, let completed, let failed else { return nil }
        return max(0, total - completed - failed)
    }
    var code: String { phase == "waiting_for_database" ? "waiting_for_database" : phase == "error" ? "error" : stage ?? phase ?? "waiting" }
    var label: String {
        if cardAction != nil && ["complete","idle","ready"].contains(code) { return "Check the transfer" }
        switch code {
        case "waiting_for_database": return "Waiting for Library access"
        case "waiting_for_drive": return "Waiting for the ingest drive"
        case "waiting_for_project": return "Waiting for project"
        case "warming": return "Preparing models"
        case "faces": return "Finding faces"
        case "analysis": return "Analyzing audio and images"
        case "asr_vlm": return "Transcribing audio and describing images"
        case "asr_and_extraction": return "Transcribing audio and extracting images"
        case "vlm_and_extraction": return "Describing images and extracting audio"
        case "asr": return "Transcribing audio"
        case "vlm": return "Describing images"
        case "publication": return "Saving notes"
        case "hashing": return "Checking for duplicate media"
        case "inventory": return "Files available in Library"
        case "file_complete": return "File saved"
        case "reconciling": return "Checking saved analysis"
        case "scanning", "discovery": return "Finding files"
        case "extraction": return "Extracting audio and images"
        case "indexing": return "Updating search"
        case "complete": return "Complete"
        case "idle", "ready": return "Ready"
        case "failed", "error": return "Needs attention"
        case "processing": return "Processing"
        default: return "Waiting"
        }
    }
}
