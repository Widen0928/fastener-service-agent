import Foundation
import Vision
import AppKit
let args=CommandLine.arguments
let dir=URL(fileURLWithPath:args[1])
let out=URL(fileURLWithPath:args[2])
let files=try FileManager.default.contentsOfDirectory(at:dir,includingPropertiesForKeys:nil).filter{$0.pathExtension=="png"}.sorted{$0.lastPathComponent<$1.lastPathComponent}
var pages:[[String:Any]]=[]
for (idx,url) in files.enumerated(){
 let req=VNRecognizeTextRequest()
 req.recognitionLevel = .accurate
 req.recognitionLanguages=["zh-Hans","en-US"]
 req.usesLanguageCorrection=false
 let handler=VNImageRequestHandler(url:url,options:[:])
 do {
  try handler.perform([req])
  let obs=(req.results ?? []).sorted{a,b in
   if abs(a.boundingBox.midY-b.boundingBox.midY)>0.012 { return a.boundingBox.midY>b.boundingBox.midY }
   return a.boundingBox.minX<b.boundingBox.minX
  }
  let lines:[[String:Any]]=obs.compactMap{o in
   guard let candidate=o.topCandidates(1).first else{return nil}
   return ["text":candidate.string,"confidence":candidate.confidence,"bbox":[o.boundingBox.minX,o.boundingBox.minY,o.boundingBox.width,o.boundingBox.height]]
  }
  let text=lines.compactMap{$0["text"] as? String}.joined(separator:"\n")
  pages.append(["page":idx+1,"text":text,"lines":lines,"status":text.isEmpty ? "empty" : "ocr_unverified"])
  print("page \(idx+1): \(text.count) chars")
 }catch{pages.append(["page":idx+1,"text":"","status":"error","error":String(describing:error)])}
}
let data=try JSONSerialization.data(withJSONObject:pages,options:[.prettyPrinted,.sortedKeys,.withoutEscapingSlashes])
try data.write(to:out)
