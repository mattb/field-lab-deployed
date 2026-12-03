import SwiftUI
import AppKit
struct ContentView: View {
    let client: ProgressClient
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if let error = client.error {
                Text("AI Indexer is unavailable").font(.headline)
                Text(error)
            } else if let status = client.status, status.code == "waiting_for_drive" {
                Text(status.label).font(.headline)
                Text(status.lastError ?? "Connect the ingest drive to resume indexing.")
                Text("Keep this window open. Field Lab checks again automatically.").foregroundStyle(.secondary)
            } else if let status = client.status, ["failed", "error"].contains(status.code) {
                Text(status.label).font(.headline)
                Text("Open the Library to check today's ingest. To retry indexing, use Field Lab Stop AI, then open Field Lab AI Progress.")
            } else {
                Text(client.status?.label ?? "Waiting for AI Indexer").font(.headline)
                if let current = client.status?.current, !current.isEmpty { Text(current).lineLimit(3).textSelection(.enabled) }
                if let total = client.status?.total, let done = client.status?.completed, let failed = client.status?.failed {
                    ProgressView(value: Double(min(total,done+failed)), total: Double(max(1,total)))
                    Text("\(done) completed · \(max(0,total-done-failed)) remaining · \(failed) failed").foregroundStyle(.secondary)
                } else if !["idle","ready","complete","failed","error"].contains(client.status?.code ?? "") { ProgressView().controlSize(.small) }
                TimelineView(.periodic(from: .now, by: 1)) { timeline in
                    if let start = client.status?.startedAt {
                        let elapsed = ["idle","complete","failed"].contains(client.status?.code ?? "") ? client.status?.elapsed ?? 0 : max(0,timeline.date.timeIntervalSince1970-start)
                        Text("Elapsed \(Int(elapsed)/60)m \(Int(elapsed)%60)s").monospacedDigit().foregroundStyle(.secondary)
                    }
                }
                if client.status?.lastError != nil {
                    Text("Check OffShoot for any unfinished or unverified transfers. If all transfers are verified, restart the AI Indexer using Field Lab Stop AI, then Field Lab AI Progress.").foregroundStyle(.secondary)
                }
            }
            HStack {
                Button("Open Library") { NSWorkspace.shared.open(client.libraryURL) }
                Button("Reveal Ingests") { NSWorkspace.shared.open(client.ingestsURL) }
            }
        }.padding(24).frame(width:440).fixedSize(horizontal:false,vertical:true).task { await client.poll() }
    }
}
