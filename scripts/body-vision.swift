// 一次处理一批本机画面。只交回姿态线索，不保存原始关节、面部轮廓或身份信息。
import Foundation
import ImageIO
import Vision

struct Observation: Encodable {
    let people: Int
    var center: CGFloat?
    var raised: Bool?
    var together: Bool?
    var head: CGFloat?
    var yaw: Double?
    var pitch: Double?
    var mouth: CGFloat?
}

func measure(_ image: CGImage) throws -> Observation {
    let pose = VNDetectHumanBodyPoseRequest()
    let landmarks = VNDetectFaceLandmarksRequest()
    try VNImageRequestHandler(cgImage: image, options: [:]).perform([pose, landmarks])
    let bodies = pose.results ?? []
    let faces = landmarks.results ?? []
    var row = Observation(people: max(bodies.count, faces.count))
    guard row.people == 1 else { return row }

    if let body = bodies.first {
        let joints = try body.recognizedPoints(.all)
        func point(_ key: VNHumanBodyPoseObservation.JointName) -> CGPoint? {
            guard let value = joints[key], value.confidence >= 0.45 else { return nil }
            // 用像素距离比较纵横向位移，避免竖屏和横屏得到不同的肩宽比。
            return VNImagePointForNormalizedPoint(value.location, image.width, image.height)
        }
        if let a = point(.leftShoulder), let b = point(.rightShoulder) {
            let span = hypot(a.x - b.x, a.y - b.y)
            let x = (a.x + b.x) / 2, y = (a.y + b.y) / 2
            if span >= 32 && abs(a.y - b.y) < span * 0.45 {
                row.center = x / CGFloat(image.width)
                if let nose = point(.nose) {
                    row.head = (nose.y - y) / span
                }
                let left = point(.leftWrist), right = point(.rightWrist)
                let hands = [left, right].compactMap { $0 }
                if !hands.isEmpty {
                    row.raised = hands.contains { $0.y > max(a.y, b.y) + span * 0.10 }
                }
                if let l = left, let r = right {
                    // 双腕在胸前靠拢只支持展示候选，无法判断手中物品。
                    row.together = hands.allSatisfy {
                        abs($0.x - x) < span * 0.58 && $0.y > y - span * 0.8 && $0.y < y + span * 0.2
                    } && hypot(l.x - r.x, l.y - r.y) < span * 0.75
                }
            }
        }
    }

    if let face = faces.first, face.confidence >= 0.6 {
        let box = face.boundingBox
        if let center = row.center, abs(center - box.midX) > max(0.18, box.width) {
            // 身体和脸可能来自不同的人。
            return Observation(people: row.people)
        }
        row.center = box.midX
        row.yaw = face.yaw?.doubleValue
        row.pitch = face.pitch?.doubleValue
        if let yaw = row.yaw, abs(yaw) < 0.3,
           let roll = face.roll?.doubleValue, abs(roll) < 0.2,
           let marks = face.landmarks, marks.confidence >= 0.5,
           let lips = marks.innerLips, box.height * CGFloat(image.height) >= 56 {
            let ys = lips.normalizedPoints.map { $0.y }
            if let high = ys.max(), let low = ys.min() {
                row.mouth = high - low
            }
        }
    }
    return row
}

do {
    var rows = [Observation]()
    for path in CommandLine.arguments.dropFirst() {
        let row = try autoreleasepool { () throws -> Observation in
            let url = URL(fileURLWithPath: path)
            guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
                  let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
                throw CocoaError(.fileReadCorruptFile)
            }
            return try measure(image)
        }
        rows.append(row)
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(rows))
} catch {
    exit(1)
}
