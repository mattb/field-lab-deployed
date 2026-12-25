import XCTest
@testable import IndexerProgress
final class ProgressTests: XCTestCase {
 func testWaitingForLibraryEvenAfterEarlierCompletion() throws {
  let data = Data(#"{"phase":"waiting_for_database","stage":"complete","pending":null,"database_action":"Choose Export diagnostics."}"#.utf8)
  let value = try JSONDecoder().decode(ProgressStatus.self,from:data)
  XCTAssertEqual(value.label,"Waiting for Library access")
  XCTAssertEqual(value.databaseAction,"Choose Export diagnostics.")
 }
 func testIncompleteTransferDuringAndAfterIndexing() throws {
  for stage in ["idle", "complete", "asr"] {
   let json = #"{"stage":"\#(stage)","needs_verification":["20261211/A001"]}"#
   let status = try JSONDecoder().decode(ProgressStatus.self,from:Data(json.utf8))
   XCTAssertEqual(status.label, stage == "asr" ? "Transcribing audio" : "Check the transfer")
   XCTAssertEqual(status.cardAction,"Check 20261211/A001 in OffShoot.")
  }
 }
 func testHonestCounts() throws {
  let data = Data(#"{"protocol_version":1,"stage":"asr_vlm","current":"A001.mp4","total":5,"completed":2,"failed":1,"started_at":100,"updated_at":110}"#.utf8)
  let value = try JSONDecoder().decode(ProgressStatus.self,from:data)
  XCTAssertEqual(value.remaining,2);XCTAssertEqual(value.label,"Transcribing audio and describing images")
 }
 func testLegacyHasNoInferredCounts() throws {
  let value = try JSONDecoder().decode(ProgressStatus.self,from:Data(#"{"phase":"processing","active":"previous.mp4"}"#.utf8))
  XCTAssertNil(value.current);XCTAssertNil(value.remaining)
 }
}
