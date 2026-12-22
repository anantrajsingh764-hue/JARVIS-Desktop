using System;
using System.IO;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Runtime.InteropServices.WindowsRuntime;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Globalization;

static class MusicOcr {
 // Private pipe. Receives raw BGRA crops, returns word locations. No screen data on disk.
 public static int Run() {
  try {
   var engine=OcrEngine.TryCreateFromLanguage(new Language("en-US"))??OcrEngine.TryCreateFromUserProfileLanguages();
   if(engine==null) return 2;
   using(var input=new BinaryReader(Console.OpenStandardInput())){
    var output=new StreamWriter(Console.OpenStandardOutput(),new System.Text.UTF8Encoding(false)){AutoFlush=true};
    var js=new JavaScriptSerializer();
    while(true){
     int w=input.ReadInt32(),h=input.ReadInt32();
     if(w<1||h<1||w>OcrEngine.MaxImageDimension||h>OcrEngine.MaxImageDimension||w*h>12000000)return 3;
     byte[] data=input.ReadBytes(4*w*h);
     if(data.Length!=4*w*h)return 4;
     using(var writer=new Windows.Storage.Streams.DataWriter()){writer.WriteBytes(data);using(var image=SoftwareBitmap.CreateCopyFromBuffer(writer.DetachBuffer(),BitmapPixelFormat.Bgra8,w,h,BitmapAlphaMode.Ignore)){
      var op=engine.RecognizeAsync(image);while(op.Status==Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(10);var result=op.GetResults();
      var words=new List<object>();int i=0;
      foreach(var line in result.Lines){
       foreach(var word in line.Words){
        var b=word.BoundingRect;
        words.Add(new object[]{i,word.Text,b.X,b.Y,b.Width,b.Height});
       }
       i++;
      }
      output.WriteLine(js.Serialize(words));}
     }
    }
   }
  } catch(EndOfStreamException){return 0;} catch(Exception e){Console.Error.WriteLine(e.GetType().Name+" "+e.Message);return 1;}
 }
#if OCR_TEST
 static int Main(){return Run();}
#endif
}


