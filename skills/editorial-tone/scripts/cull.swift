// 사진 1차 컬링용 맥 내장 Vision 측정기 (editorial-tone)
// 사용: swift cull.swift <이미지 폴더> > out.jsonl
// 컷마다 1줄 JSON: 미적 점수(aesthetic, -1~1), 실용 사진 여부(utility: 스크린샷·문서·영수증류),
// 앞 컷과의 거리(simPrev, 연사 묶음용), 얼굴 수, 가장 큰 얼굴의 크기 비율·촬영 품질(faceQ 0~1)·눈 뜸 비율(eyeL/eyeR: 눈 높이/폭).
import Foundation
import Vision
import AppKit

func eyeRatio(_ r: VNFaceLandmarkRegion2D?) -> Double? {
    guard let r = r, r.pointCount >= 4 else { return nil }
    let p = r.normalizedPoints
    let xs = p.map { Double($0.x) }, ys = p.map { Double($0.y) }
    let w = (xs.max()! - xs.min()!), h = (ys.max()! - ys.min()!)
    return w > 0 ? h / w : nil
}

let dir = CommandLine.arguments[1]
let files = try! FileManager.default.contentsOfDirectory(atPath: dir).filter { $0.lowercased().hasSuffix(".jpg") }.sorted()
var prevFP: VNFeaturePrintObservation? = nil
var prevName = ""
for f in files {
    let url = URL(fileURLWithPath: dir).appendingPathComponent(f)
    var row: [String: Any] = ["file": f]
    let h = VNImageRequestHandler(url: url, options: [:])
    let aes = VNCalculateImageAestheticsScoresRequest()
    let lm = VNDetectFaceLandmarksRequest()
    let fq = VNDetectFaceCaptureQualityRequest()
    let fp = VNGenerateImageFeaturePrintRequest()
    do {
        try h.perform([aes, lm, fq, fp])
        if let cur = fp.results?.first {
            if let p = prevFP {
                var d: Float = 0
                try p.computeDistance(&d, to: cur)
                row["simPrev"] = Double(d)   // 앞 컷(파일명 순)과의 거리. 작을수록 같은 장면(연사)
                row["prev"] = prevName
            }
            prevFP = cur; prevName = f
        }
        if let a = aes.results?.first {
            row["aesthetic"] = Double(a.overallScore)
            row["utility"] = a.isUtility
        }
        let faces = lm.results ?? []
        row["faces"] = faces.count
        if let big = faces.max(by: { $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height }) {
            row["faceW"] = Double(big.boundingBox.width)
            row["eyeL"] = eyeRatio(big.landmarks?.leftEye) ?? -1
            row["eyeR"] = eyeRatio(big.landmarks?.rightEye) ?? -1
            // 같은 얼굴의 촬영 품질
            let qs = (fq.results ?? []).map { (abs($0.boundingBox.midX - big.boundingBox.midX) + abs($0.boundingBox.midY - big.boundingBox.midY), Double($0.faceCaptureQuality ?? -1)) }
            if let q = qs.min(by: { $0.0 < $1.0 }) { row["faceQ"] = q.1 }
        }
    } catch { row["error"] = "\(error)" }
    let d = try! JSONSerialization.data(withJSONObject: row)
    print(String(data: d, encoding: .utf8)!)
    fflush(stdout)
}
