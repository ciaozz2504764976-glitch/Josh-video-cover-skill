// 抠人像：macOS 自带 Vision 的主体分割，不用装任何东西（需要 macOS 14 及以上）。
// 用法：swift scripts/cutout.swift <照片> <输出.png>（输出带透明通道，原尺寸）
// 注意：本脚本不读 EXIF 方向；手机竖拍的照片请先转正再抠（code_cover.py 会自动转正后再调用）。
import Foundation
import Vision
import CoreImage
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
guard args.count == 3 else { print("用法：swift scripts/cutout.swift <照片> <输出.png>"); exit(2) }
let url = URL(fileURLWithPath: args[1])
guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let cg = CGImageSourceCreateImageAtIndex(src, 0, nil) else { print("读不到图：\(args[1])"); exit(1) }
let req = VNGenerateForegroundInstanceMaskRequest()
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
try handler.perform([req])
guard let obs = req.results?.first else { print("没找到主体"); exit(1) }
let buf = try obs.generateMaskedImage(ofInstances: obs.allInstances, from: handler, croppedToInstancesExtent: false)
let ci = CIImage(cvPixelBuffer: buf)
let ctx = CIContext()
let out = URL(fileURLWithPath: args[2])
try ctx.writePNGRepresentation(of: ci, to: out, format: .RGBA8, colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!)
print("✓", args[2], Int(ci.extent.width), "x", Int(ci.extent.height))
